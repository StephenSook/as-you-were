use std::os::fd::AsRawFd;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::thread::JoinHandle;

use virtio_queue::{Queue, QueueT};
use vm_memory::{GuestAddress, GuestMemoryBackend, GuestMemoryMmap, GuestMemoryRegion};

use crate::vm::memory::Giver;

use super::ring::{self, Stop};
use super::{Activation, Active, Backend, Ending, Position, Positions, RING_EVENT_IDX, VERSION_1};

const QUEUE_SIZE: u16 = 128;
const REPORTING: u64 = 1 << 5;
const INFLATE: usize = 0;
const DEFLATE: usize = 1;
const REPORT: usize = 2;
const QUEUES: u16 = 3;
const CONFIG: usize = 8;

#[derive(Default)]
pub struct Given(AtomicU64);

impl Given {
    pub fn bytes(&self) -> u64 {
        self.0.load(Ordering::Relaxed)
    }
}

struct Worker {
    stop: Stop,
    thread: JoinHandle<Vec<Option<Queue>>>,
}

pub struct Balloon {
    given: Arc<Given>,
    giver: Arc<Giver>,
    worker: Option<Worker>,
}

impl Balloon {
    pub fn new(given: Arc<Given>, giver: Arc<Giver>) -> Self {
        Self {
            given,
            giver,
            worker: None,
        }
    }
}

impl Backend for Balloon {
    fn id(&self) -> u16 {
        5
    }

    fn class(&self) -> u32 {
        0x05_00_00
    }

    fn features(&self) -> u64 {
        VERSION_1 | RING_EVENT_IDX | REPORTING
    }

    fn queues(&self) -> u16 {
        QUEUES
    }

    fn queue_size(&self) -> u16 {
        QUEUE_SIZE
    }

    fn read_config(&self, _offset: u64, data: &mut [u8]) {
        let config = [0u8; CONFIG];
        for (byte, value) in data
            .iter_mut()
            .zip(config.iter().chain(std::iter::repeat(&0)))
        {
            *byte = *value;
        }
    }

    fn activate(&mut self, activation: Activation) -> anyhow::Result<()> {
        self.reset().end();
        let stop = Stop::new()?;
        let serving = Serving {
            memory: activation.memory,
            given: self.given.clone(),
            giver: self.giver.clone(),
            stop: stop.clone(),
            queues: activation.queues,
        };
        let thread = std::thread::Builder::new()
            .name("virtax-balloon".into())
            .spawn(move || serving.run())?;
        self.worker = Some(Worker { stop, thread });
        Ok(())
    }

    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        let Some(worker) = self.worker.take() else {
            return Ok(vec![None; usize::from(QUEUES)]);
        };
        worker.stop.set();
        let queues = worker
            .thread
            .join()
            .map_err(|_| anyhow::anyhow!("the balloon's queue thread panicked"))?;
        Ok(queues
            .iter()
            .map(|queue| queue.as_ref().map(Position::of))
            .collect())
    }

    fn reset(&mut self) -> Ending {
        let mut ending = Ending::default();
        if let Some(worker) = self.worker.take() {
            worker.stop.set();
            ending.join(worker.thread);
        }
        ending
    }
}

impl Drop for Balloon {
    fn drop(&mut self) {
        self.reset().end();
    }
}

struct Serving {
    memory: GuestMemoryMmap,
    given: Arc<Given>,
    giver: Arc<Giver>,
    stop: Stop,
    queues: Vec<Option<Active>>,
}

impl Serving {
    fn run(mut self) -> Vec<Option<Queue>> {
        let mut again = [false; QUEUES as usize];
        for index in [INFLATE, DEFLATE, REPORT] {
            again[index] = self.serve(index);
        }
        loop {
            if again.contains(&true) {
                for index in [INFLATE, DEFLATE, REPORT] {
                    if again[index] {
                        again[index] = self.serve(index);
                    }
                }
                continue;
            }
            let mut polled: Vec<libc::pollfd> = self
                .queues
                .iter()
                .map(|active| libc::pollfd {
                    fd: active.as_ref().map_or(-1, |active| active.kick.as_raw_fd()),
                    events: libc::POLLIN,
                    revents: 0,
                })
                .collect();
            polled.push(libc::pollfd {
                fd: self.stop.fd(),
                events: libc::POLLIN,
                revents: 0,
            });
            let count = libc::nfds_t::try_from(polled.len()).unwrap_or(0);
            // SAFETY: polled is a valid array of pollfd of that length that outlives the call.
            let ready = unsafe { libc::poll(polled.as_mut_ptr(), count, -1) };
            if ready < 0 {
                if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {
                    continue;
                }
                break;
            }
            if polled.last().is_some_and(|stop| stop.revents != 0) {
                break;
            }
            for index in 0..self.queues.len() {
                if polled[index].revents != 0 {
                    if let Some(active) = &self.queues[index] {
                        let _ = active.kick.read();
                    }
                    again[index] = self.serve(index);
                }
            }
        }
        self.queues
            .into_iter()
            .map(|active| active.map(|active| active.queue))
            .collect()
    }

    /// Serves queue `index` for one pass: whether the pass spent its budget.
    fn serve(&mut self, index: usize) -> bool {
        let memory = &self.memory;
        let stop = &self.stop;
        let given = &self.given;
        let giver = &self.giver;
        let Some(Some(active)) = self.queues.get_mut(index) else {
            return false;
        };
        let served = (|| -> Result<bool, virtio_queue::Error> {
            let queue: &mut Queue = &mut active.queue;
            let mut pass = ring::Pass::budgeted(stop, queue);
            loop {
                queue.disable_notification(memory)?;
                if !ring::reachable(queue, memory) {
                    return Ok(false);
                }
                while let Some(chain) = pass.next(queue, memory) {
                    let head = chain.head_index();
                    if index == REPORT {
                        // The host is asked once for each run of places
                        // that follow one another, not once for each part.
                        let size = usize::from(queue.size());
                        let mut run: Option<(GuestAddress, u64)> = None;
                        let mut over = false;
                        for (part, descriptor) in chain.take(size + 1).enumerate() {
                            if part == size {
                                over = true;
                                break;
                            }
                            let (at, length) = (descriptor.addr(), u64::from(descriptor.len()));
                            run = match run {
                                Some((start, so_far))
                                    if start.0.checked_add(so_far) == Some(at.0) =>
                                {
                                    Some((start, so_far + length))
                                }
                                Some((start, so_far)) => {
                                    let bytes = give_back(memory, giver, start, so_far);
                                    given.0.fetch_add(bytes, Ordering::Relaxed);
                                    Some((at, length))
                                }
                                None => Some((at, length)),
                            };
                        }
                        if over {
                            ring::wrong(
                                queue,
                                "a request links more parts than the queue has places",
                            );
                            return Ok(false);
                        }
                        if let Some((start, length)) = run {
                            let bytes = give_back(memory, giver, start, length);
                            given.0.fetch_add(bytes, Ordering::Relaxed);
                        }
                    }
                    queue.add_used(memory, head, 0)?;
                }
                // Spent, it goes around again at once: what it used is told
                // when a pass finds the ring empty, as before.
                if pass.spent() {
                    return Ok(true);
                }
                if stop.is_set() {
                    break;
                }
                if !queue.enable_notification(memory)? {
                    break;
                }
            }
            if queue.needs_notification(memory)? {
                active.interrupt.trigger();
            }
            Ok(pass.spent())
        })();
        match served {
            Ok(spent) => spent,
            Err(error) => {
                tracing::warn!(%error, queue = index, "the balloon's queue failed");
                false
            }
        }
    }
}

/// Gives the host back the machine's memory from `at` on for `length`
/// bytes, region by region: what was given back.
fn give_back(memory: &GuestMemoryMmap, giver: &Giver, at: GuestAddress, length: u64) -> u64 {
    let (mut at, mut left, mut given) = (at, length, 0);
    while left > 0 {
        let Some(region) = memory.find_region(at) else {
            break;
        };
        let Some(file) = region.file_offset() else {
            break;
        };
        let within = at.0 - region.start_addr().0;
        let length = left.min(region.len() - within);
        given += giver.give_back(file.start() + within, length);
        left -= length;
        at = GuestAddress(at.0 + length);
    }
    given
}

#[cfg(test)]
mod tests {
    use std::time::{Duration, Instant};

    use vm_memory::Bytes;

    use super::super::{Label, Transport, Windows};
    use super::*;
    use crate::proto::saved;
    use crate::vm::memory::{Backing, Made, make};
    use crate::vm::pci::{self, Function};

    const TABLE: u64 = 0x1000;
    const AVAILABLE: u64 = 0x2000;
    const USED: u64 = 0x3000;
    /// Where the parts are that the machine gives, one for each request.
    const PARTS: u64 = 0x10_0000;
    const PART: usize = 0x1_0000;
    const MEMORY: u64 = 0x80_0000;
    const BASE: u64 = 0xe000_0000;

    /// What the machine has in part `at`: the same byte everywhere.
    fn holds(made: &Made, at: u64) -> u8 {
        let mut bytes = vec![0; PART];
        let place = GuestAddress(PARTS + at * PART as u64);
        made.guest.read_slice(&mut bytes, place).unwrap();
        assert!(bytes.iter().all(|byte| *byte == bytes[0]));
        bytes[0]
    }

    fn write(made: &Made, at: u64, byte: u8) {
        let place = GuestAddress(PARTS + at * PART as u64);
        made.guest.write_slice(&[byte; PART], place).unwrap();
    }

    /// The machine has given parts up to `count`, and waits.
    fn offer(made: &Made, count: u16) {
        let place = GuestAddress(AVAILABLE + 2);
        made.guest.write_obj(count, place).unwrap();
    }

    fn told(made: &Made, count: u16) {
        let place = GuestAddress(USED + 2);
        let since = Instant::now();
        while made.guest.read_obj::<u16>(place).unwrap() != count {
            assert!(since.elapsed() < Duration::from_secs(5), "never {count}");
            std::thread::sleep(Duration::from_millis(1));
        }
    }

    /// A vmm that ends when it has given memory back and not yet said so
    /// leaves the request open: the next one gives the same memory back once
    /// more, while the machine waits and does not use it. What the machine
    /// was told of is not given back again, or it would lose what it wrote.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn memory_is_given_back_twice_only_while_the_machine_still_waits() {
        let vm = Arc::new(crate::vm::arch::machine_for_tests());
        let made = make(&Backing::Plain, MEMORY, 0).unwrap();
        let device = || {
            let routes = crate::vm::interrupts::Routes::new(vm.clone(), Default::default());
            let label = Label {
                kind: saved::Kind::Balloon,
                name: String::from("balloon"),
            };
            let given = Arc::new(Given::default());
            let balloon = Box::new(Balloon::new(given.clone(), made.giver.clone()));
            let windows = Arc::new(Windows(vec![(BASE, 0x1000_0000)]));
            let guest = made.guest.clone();
            let routes = Arc::new(routes.unwrap());
            let transport = Transport::new(label, balloon, routes, windows, guest, BASE, 0);
            (transport.expect("a transport"), given)
        };
        for at in 0..4 {
            write(&made, at, 0x5a);
            let place = TABLE + at * 16;
            let part = PARTS + at * PART as u64;
            made.guest.write_obj(part, GuestAddress(place)).unwrap();
            let length = GuestAddress(place + 8);
            made.guest.write_obj(PART as u32, length).unwrap();
            made.guest
                .write_obj(2u16, GuestAddress(place + 12))
                .unwrap();
            let slot = GuestAddress(AVAILABLE + 4 + 2 * at);
            made.guest.write_obj(at as u16, slot).unwrap();
        }
        offer(&made, 1);
        let (mut first, _) = device();
        first.config_write(pci::COMMAND, &pci::COMMAND_MEMORY.to_le_bytes());
        first.bar_write(0x14, &[1 | 2]);
        first.bar_write(0x14, &[1 | 2 | 8]);
        first.bar_write(0x16, &(REPORT as u16).to_le_bytes());
        first.bar_write(0x18, &16u16.to_le_bytes());
        for (register, address) in [(0x20, TABLE), (0x28, AVAILABLE), (0x30, USED)] {
            first.bar_write(register, &(address as u32).to_le_bytes());
        }
        first.bar_write(0x1c, &1u16.to_le_bytes());
        first.bar_write(0x14, &[1 | 2 | 8 | 4]);
        told(&made, 1);
        assert_eq!([0, 1].map(|at| holds(&made, at)), [0, 0x5a]);
        let kept = first.describe().unwrap();
        drop(first);
        let come_back = |count| {
            let (mut next, given) = device();
            next.restore(&kept).unwrap();
            told(&made, count);
            // What it gave back is there before it is said.
            (next, given.bytes() / PART as u64)
        };

        // As the memory is between the two: given back, and not said.
        made.guest.write_obj(0u16, GuestAddress(USED + 2)).unwrap();
        offer(&made, 2);
        assert_eq!(come_back(2).1, 2, "the first once more, and the second");
        assert_eq!([0, 1, 2].map(|at| holds(&made, at)), [0, 0, 0x5a]);

        // The machine was told, and uses it again.
        write(&made, 0, 0x77);
        write(&made, 1, 0x77);
        offer(&made, 3);
        assert_eq!(come_back(3).1, 1);
        assert_eq!([0, 1, 2].map(|at| holds(&made, at)), [0x77, 0x77, 0]);

        // Told of one less than it was: what it wrote is gone.
        write(&made, 2, 0x77);
        made.guest.write_obj(2u16, GuestAddress(USED + 2)).unwrap();
        assert_eq!(come_back(3).1, 1);
        assert_eq!(holds(&made, 2), 0);
    }
}
