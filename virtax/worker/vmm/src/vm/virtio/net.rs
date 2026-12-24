use std::net::Ipv4Addr;
use std::os::fd::AsRawFd;
use std::sync::Arc;
use std::thread::JoinHandle;

use vhost::net::VhostNet;
use vhost::vhost_kern::net::Net as Vhost;
use vhost::{VhostBackend, VhostUserMemoryRegionInfo, VringConfigData};
use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestMemoryBackend, GuestMemoryMmap, GuestMemoryRegion};

use super::held::{self, Held};
use super::ring::{self, Stop};
use super::tap::{self, Queues};
use super::{
    Activation, Active, Backend, Ending, Position, Positions, RING_EVENT_IDX, RING_INDIRECT_DESC,
    VERSION_1,
};
use crate::hold::{Gate, Kept, Lane, Registered, Stood, ToTap};
use crate::keep::sent::Sent;
use crate::proto::saved;

const QUEUE_SIZE: u16 = 256;
const CSUM: u64 = 1 << 0;
const GUEST_CSUM: u64 = 1 << 1;
const MTU: u64 = 1 << 3;
const MAC: u64 = 1 << 5;
const GUEST_TSO4: u64 = 1 << 7;
const GUEST_TSO6: u64 = 1 << 8;
const GUEST_ECN: u64 = 1 << 9;
const HOST_TSO4: u64 = 1 << 11;
const HOST_TSO6: u64 = 1 << 12;
const HOST_ECN: u64 = 1 << 13;
const MRG_RXBUF: u64 = 1 << 15;
const CTRL_VQ: u64 = 1 << 17;
const MQ: u64 = 1 << 22;
const VRINGS: u64 = VERSION_1 | RING_EVENT_IDX | RING_INDIRECT_DESC | MRG_RXBUF;

pub type Mac = [u8; 6];

pub fn mac(address: Ipv4Addr) -> Mac {
    let [a, b, c, d] = address.octets();
    [0x02, 0x00, a, b, c, d]
}

struct Control {
    index: usize,
    stop: Stop,
    thread: JoinHandle<Queue>,
}

struct Pair {
    first: usize,
    vhost: Device,
    /// The transmit queue, when the monitor serves it itself: a strict machine's.
    held: Option<Held>,
}

type Device = Vhost<Arc<GuestMemoryMmap>>;

/// A strict net at its machine's gate: the number that it was registered
/// under, and the lane of each of its transmit queues. The net keeps them
/// and asks for none by its name: a net that comes later under the same name
/// has others.
struct AtGate {
    name: String,
    gate: Arc<Gate>,
    instance: u64,
    lanes: Vec<Arc<Lane>>,
}

impl AtGate {
    fn lane(&self, pair: usize) -> anyhow::Result<Arc<Lane>> {
        self.lanes.get(pair).cloned().ok_or_else(|| {
            anyhow::anyhow!(
                "the net {} has no transmit queue {pair} at its gate",
                self.name
            )
        })
    }
}

pub struct Net {
    mac: Mac,
    largest: u16,
    tap: String,
    taps: Queues,
    pairs: Vec<Pair>,
    idle: Vec<Device>,
    control: Option<Control>,
    /// The gate of a strict machine, and this net's name there. With it no
    /// transmit queue goes to vhost: see `crate::hold`.
    gate: Option<AtGate>,
    /// Where a kept machine's transmit queues write down how far they sent.
    sent: Option<Sent>,
}

impl Net {
    pub fn new(mac: Mac, largest: u16, tap: &str, pairs: usize) -> std::io::Result<Self> {
        Ok(Self {
            mac,
            largest,
            tap: tap.to_owned(),
            taps: Queues::open(tap, pairs.max(1))?,
            pairs: Vec::new(),
            idle: Vec::new(),
            control: None,
            gate: None,
            sent: None,
        })
    }

    /// The net of a strict machine: what it sends waits in its own transmit
    /// rings until `gate` lets it leave. The gate knows each of the net's
    /// transmit queues from here on, so that every state says how each stood.
    ///
    /// `sent` is where a machine that is kept writes down how far each queue
    /// has sent, before each frame leaves (`crate::keep::sent`).
    pub fn held(
        mut self,
        name: &str,
        gate: Arc<Gate>,
        sent: Option<Sent>,
    ) -> std::io::Result<Self> {
        let Registered { instance, lanes } = gate.register(name, self.pairs())?;
        self.gate = Some(AtGate {
            name: name.to_owned(),
            gate,
            instance,
            lanes,
        });
        self.sent = sent;
        Ok(self)
    }

    /// How many transmit queues the net has: one for each pair of rings.
    pub fn pairs(&self) -> u16 {
        u16::try_from(self.taps.0.len()).unwrap_or(1)
    }

    fn start_pair(
        &mut self,
        memory: &Arc<GuestMemoryMmap>,
        features: u64,
        pair: usize,
        rings: &[Active; 2],
    ) -> anyhow::Result<Device> {
        let vhost = match self.idle.pop() {
            Some(vhost) => vhost,
            None => {
                let vhost = Vhost::new(memory.clone())?;
                vhost.set_owner()?;
                vhost
            }
        };
        vhost.set_features(features & VRINGS)?;
        let regions: Vec<_> = memory
            .iter()
            .map(|region| VhostUserMemoryRegionInfo {
                guest_phys_addr: region.start_addr().0,
                memory_size: region.len(),
                userspace_addr: region.as_ptr().addr() as u64,
                mmap_offset: 0,
                mmap_handle: -1,
            })
            .collect();
        vhost.set_mem_table(&regions)?;
        for (index, active) in rings.iter().enumerate() {
            if index == 1 && self.gate.is_some() {
                continue;
            }
            let queue = &active.queue;
            vhost.set_vring_num(index, queue.size())?;
            vhost.set_vring_addr(
                index,
                &VringConfigData {
                    queue_max_size: queue.max_size(),
                    queue_size: queue.size(),
                    flags: 0,
                    desc_table_addr: queue.desc_table(),
                    used_ring_addr: queue.used_ring(),
                    avail_ring_addr: queue.avail_ring(),
                    log_addr: None,
                },
            )?;
            vhost.set_vring_base(index, queue.next_avail())?;
            if let Some(event) = active.interrupt.event() {
                vhost.set_vring_call(index, event)?;
            }
            vhost.set_vring_kick(index, &active.kick)?;
            vhost.set_backend(index, Some(&self.taps.0[pair]))?;
            active.kick.write(1)?;
        }
        Ok(vhost)
    }
}

impl Net {
    /// Starts each pair of queues and the control queue. Each pair is this
    /// net's from the moment its queues are given to what serves them, so
    /// that whoever ends the net after a failure here ends that pair too.
    fn start(&mut self, activation: Activation) -> anyhow::Result<()> {
        let features = activation.features;
        let mut offload = 0;
        for (feature, flag) in [
            (GUEST_CSUM, tap::OFFLOAD_CSUM),
            (GUEST_TSO4, tap::OFFLOAD_TSO4),
            (GUEST_TSO6, tap::OFFLOAD_TSO6),
            (GUEST_ECN, tap::OFFLOAD_TSO_ECN),
        ] {
            if features & feature != 0 {
                offload |= flag;
            }
        }
        if offload & tap::OFFLOAD_CSUM == 0 {
            offload = 0;
        }
        self.taps.offload(offload)?;
        let memory = Arc::new(activation.memory);
        let pairs = usize::from(self.pairs());
        let mut queues = activation.queues.into_iter();
        for pair in 0..pairs {
            let (Some(Some(receive)), Some(Some(transmit))) = (queues.next(), queues.next()) else {
                continue;
            };
            let rings = [receive, transmit];
            let vhost = self.start_pair(&memory, features, pair, &rings)?;
            let [_, transmit] = rings;
            let held = match &self.gate {
                Some(at) => Some(held::start(
                    memory.clone(),
                    transmit,
                    at.lane(pair)?,
                    Arc::new(ToTap(self.taps.0[pair].try_clone()?)),
                    self.sent.clone(),
                )?),
                None => None,
            };
            self.pairs.push(Pair {
                first: pair * 2,
                vhost,
                held,
            });
        }
        if let Some(Some(control)) = queues.next() {
            #[cfg(test)]
            if tests::CONTROL_FAILS.load(std::sync::atomic::Ordering::Acquire) {
                // Long enough for a transmit thread that does not wait to take what waits in its ring.
                std::thread::sleep(std::time::Duration::from_millis(300));
                anyhow::bail!("a test has the control queue's start fail");
            }
            let stop = Stop::new()?;
            let watching = stop.clone();
            let thread = std::thread::Builder::new()
                .name("virtax-net-control".into())
                .spawn(move || serve_control(&memory, control, &watching))?;
            self.control = Some(Control {
                index: pairs * 2,
                stop,
                thread,
            });
        }
        // The whole card stands: only now do the transmit threads take frames. A start that failed
        // above has taken none, so no copy is left behind without a thread to send it.
        for pair in &self.pairs {
            if let Some(held) = &pair.held {
                held.go();
            }
        }
        Ok(())
    }
}

impl Backend for Net {
    fn id(&self) -> u16 {
        1
    }

    fn class(&self) -> u32 {
        0x02_00_00
    }

    fn features(&self) -> u64 {
        let multi = if self.pairs() > 1 { MQ } else { 0 };
        VRINGS
            | CSUM
            | GUEST_CSUM
            | MAC
            | MTU
            | GUEST_TSO4
            | GUEST_TSO6
            | GUEST_ECN
            | HOST_TSO4
            | HOST_TSO6
            | HOST_ECN
            | CTRL_VQ
            | multi
    }

    fn queues(&self) -> u16 {
        self.pairs() * 2 + 1
    }

    fn queue_size(&self) -> u16 {
        QUEUE_SIZE
    }

    fn read_config(&self, offset: u64, data: &mut [u8]) {
        let mut config = [0u8; 12];
        config[0..6].copy_from_slice(&self.mac);
        config[8..10].copy_from_slice(&self.pairs().to_le_bytes());
        config[10..12].copy_from_slice(&self.largest.to_le_bytes());
        for (index, byte) in data.iter_mut().enumerate() {
            *byte = usize::try_from(offset)
                .ok()
                .and_then(|offset| config.get(offset + index))
                .copied()
                .unwrap_or(0);
        }
    }

    fn adopt(&mut self, saved: &[u8]) -> bool {
        match saved.get(..6).and_then(|bytes| Mac::try_from(bytes).ok()) {
            Some(was) if was != self.mac => {
                self.mac = was;
                true
            }
            _ => false,
        }
    }

    fn activate(&mut self, activation: Activation) -> anyhow::Result<()> {
        self.reset().end();
        let started = self.start(activation);
        if started.is_err() {
            // Nothing that was started outlives a start that failed. The transport does not make such a
            // device quiet for a state, because its driver's status says that it does not run: a
            // transmit thread left alive here would take frames with nothing to stop it.
            self.reset().end();
        }
        started
    }

    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        let mut positions = vec![None; usize::from(self.queues())];
        // Every part is stopped, whatever becomes of another: the kernel's rings, each transmit thread,
        // the control thread. What went wrong first is said after all of them stand, so that an error in
        // one part leaves no other part running.
        let mut wrong: Option<anyhow::Error> = None;
        for mut pair in std::mem::take(&mut self.pairs) {
            let held = pair.held.take();
            for index in 0..2 {
                if index == 1 && held.is_some() {
                    continue;
                }
                let stopped = (|| -> anyhow::Result<u16> {
                    #[cfg(test)]
                    anyhow::ensure!(
                        !tests::RECEIVE_FAILS.load(std::sync::atomic::Ordering::Acquire),
                        "a test has the receive ring's stop fail"
                    );
                    pair.vhost.set_backend(index, None)?;
                    Ok(u16::try_from(pair.vhost.get_vring_base(index)?)?)
                })();
                match (stopped, positions.get_mut(pair.first + index)) {
                    (Ok(next), Some(position)) => *position = Some(Position::settled(next)),
                    (Ok(_), None) => {}
                    (Err(error), _) => {
                        // Taken from the kernel whether it said where it stood or not.
                        let _ = pair.vhost.set_backend(index, None);
                        wrong.get_or_insert(error);
                    }
                }
            }
            self.idle.push(pair.vhost);
            // The transmit thread is stopped whatever became of the receive ring: nothing of this pair
            // sends after this, also when the pair cannot be made quiet.
            match held.map(Held::end) {
                Some(Some(queue)) => {
                    if let Some(position) = positions.get_mut(pair.first + 1) {
                        *position = Some(Position::of(&queue));
                    }
                }
                Some(None) => {
                    wrong.get_or_insert(anyhow::anyhow!("the net's held transmit thread panicked"));
                }
                None => {}
            }
        }
        if let Some(control) = self.control.take() {
            control.stop.set();
            match control.thread.join() {
                Ok(queue) => {
                    if let Some(position) = positions.get_mut(control.index) {
                        *position = Some(Position::of(&queue));
                    }
                }
                Err(_) => {
                    wrong.get_or_insert(anyhow::anyhow!("the net's control thread panicked"));
                }
            }
        }
        wrong.map_or(Ok(positions), Err)
    }

    fn save_more(&self, device: &mut saved::Device) {
        if let Some(AtGate { name, gate, .. }) = &self.gate {
            let kept = gate.kept(name);
            device.held = Some(saved::Held {
                owner: kept.owner,
                before: kept.before,
                instant: kept.instant,
                queues: kept
                    .queues
                    .iter()
                    .map(|queue| saved::HeldQueue {
                        queue: u32::from(queue.queue),
                        next: queue.next,
                        skip: queue.skip,
                        began: queue.began,
                        end: queue.end,
                    })
                    .collect(),
            });
        }
    }

    fn restore_more(&mut self, device: &saved::Device) -> anyhow::Result<()> {
        match (&self.gate, &device.held) {
            (None, None) => Ok(()),
            (None, Some(_)) => anyhow::bail!(
                "its state is a strict machine's and this monitor has no gate for it: what waits in its transmit ring would leave unheld"
            ),
            (Some(_), None) => anyhow::bail!(
                "its state says nothing of a gate and the machine is strict: under which owner the frames that wait were made is not known"
            ),
            (Some(AtGate { name, gate, .. }), Some(held)) => {
                let kept = Kept {
                    owner: held.owner,
                    before: held.before,
                    instant: held.instant,
                    queues: held
                        .queues
                        .iter()
                        .map(|queue| {
                            Ok(Stood {
                                queue: u16::try_from(queue.queue)?,
                                next: queue.next,
                                skip: queue.skip,
                                began: queue.began,
                                end: queue.end,
                            })
                        })
                        .collect::<anyhow::Result<_>>()?,
                };
                Ok(gate.go_on_from(name, self.pairs(), kept)?)
            }
        }
    }

    fn reset(&mut self) -> Ending {
        let mut ending = Ending::default();
        for pair in std::mem::take(&mut self.pairs) {
            for index in 0..2 {
                let _ = pair.vhost.set_backend(index, None);
            }
            self.idle.push(pair.vhost);
            if let Some(thread) = pair.held.and_then(Held::ending) {
                ending.join(thread);
                // The ring goes: what waited in it is gone with it, and so is what was opened of it. Said
                // once the thread has ended, after its last look.
                if let Some(at) = &self.gate
                    && let Ok(lane) = at.lane(pair.first / 2)
                {
                    ending.then(move || held::ring_gone(&lane));
                }
            }
        }
        if let Some(control) = self.control.take() {
            control.stop.set();
            ending.join(control.thread);
        }
        ending
    }
}

impl Drop for Net {
    fn drop(&mut self) {
        self.reset().end();
        // The net is gone, unplugged or with its machine: so are its queues at the gate, and the copies
        // that they held. Its own, by the number that it was registered under: a net of the same name
        // that came in the meantime is another one, and keeps its queues.
        if let Some(at) = &self.gate {
            at.gate.retire(at.instance);
        }
        let unread = self.taps.unread();
        let dropped =
            std::fs::read_to_string(format!("/sys/class/net/{}/statistics/tx_dropped", self.tap))
                .ok()
                .and_then(|text| text.trim().parse::<u64>().ok());
        tracing::info!(tap = %self.tap, unread, ?dropped, "the frames left unread on the tap as the vmm lets it go, and those it dropped");
    }
}

fn serve_control(memory: &GuestMemoryMmap, mut active: Active, stop: &Stop) -> Queue {
    let _ = active.kick.write(1);
    loop {
        let mut polled = [
            libc::pollfd {
                fd: active.kick.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
            libc::pollfd {
                fd: stop.fd(),
                events: libc::POLLIN,
                revents: 0,
            },
        ];
        // SAFETY: polled is a valid array of two pollfd that outlives the call.
        if unsafe { libc::poll(polled.as_mut_ptr(), 2, -1) } < 0 {
            continue;
        }
        if polled[1].revents != 0 {
            return active.queue;
        }
        let _ = active.kick.read();
        let queue = &mut active.queue;
        let mut answered = false;
        if !ring::reachable(queue, memory) {
            continue;
        }
        let mut pass = ring::Pass::new(stop);
        while let Some(chain) = pass.next(queue, memory) {
            let head = chain.head_index();
            let Some(descriptors) = ring::parts(chain, queue.size()) else {
                ring::wrong(
                    queue,
                    "a request links more parts than the queue has places",
                );
                break;
            };
            let Some(ack) = descriptors
                .iter()
                .rev()
                .find(|descriptor| descriptor.is_write_only())
            else {
                continue;
            };
            let _ = memory.write_obj(0u8, ack.addr());
            if queue.add_used(memory, head, 1).is_err() {
                return active.queue;
            }
            answered = true;
        }
        if answered && queue.needs_notification(memory).unwrap_or(true) {
            active.interrupt.trigger();
        }
    }
}

#[cfg(test)]
mod tests {
    use virtio_queue::desc::RawDescriptor;
    use virtio_queue::desc::split::Descriptor as Split;
    use virtio_queue::mock::MockSplitQueue;
    use vm_memory::GuestAddress;
    use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

    use super::*;
    use crate::vm::virtio::{Activated, Interrupt, VERSION_1};

    /// For a test: the start of the control queue fails, after every pair
    /// of queues is started.
    pub(super) static CONTROL_FAILS: std::sync::atomic::AtomicBool =
        std::sync::atomic::AtomicBool::new(false);

    /// For a test: the kernel's receive ring cannot be stopped.
    pub(super) static RECEIVE_FAILS: std::sync::atomic::AtomicBool =
        std::sync::atomic::AtomicBool::new(false);

    /// A net with one pair of queues and a control queue, whose start is a
    /// real one: a tap, the kernel's vhost for the receive ring, and a thread
    /// of the monitor for the transmit ring. When the control queue's start
    /// fails, the driver's status says that the device does not run, and
    /// nothing makes such a device quiet for a state. So no thread of it may
    /// be left: it would take frames and mark them used while a state is
    /// read. Nor has such a thread taken a frame that waited in its ring
    /// already: its copy would have no thread to send it. The same net
    /// started whole is the control: there the queue is served, and the
    /// frame is taken. And when one part of it cannot be made quiet, every
    /// other part is stopped all the same before the error is said.
    #[test]
    #[ignore = "makes a tap and uses /dev/vhost-net and /dev/kvm: needs root"]
    fn a_net_whose_start_fails_leaves_no_thread_that_serves_a_queue() {
        // A network of this thread's own: its tap is no device of the computer that runs the test, and it is
        // gone with the thread, also when the test fails.
        // SAFETY: changes only which network this thread sees.
        let own = unsafe { libc::unshare(libc::CLONE_NEWNET) };
        assert_eq!(own, 0, "{}", std::io::Error::last_os_error());
        let tap = "strict0";
        let ip = |arguments: &str| {
            let done = std::process::Command::new("ip")
                .args(arguments.split(' '))
                .status()
                .expect("ip runs");
            assert!(done.success(), "ip {arguments}");
        };
        ip(&format!(
            "tuntap add dev {tap} mode tap multi_queue vnet_hdr"
        ));
        ip(&format!("link set {tap} up"));
        let vm = crate::vm::arch::machine_for_tests();
        let routes = Arc::new(
            crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default()).expect("routes"),
        );
        let msix = Arc::new(crate::vm::interrupts::Msix::new(routes, 4, 0).expect("MSI-X"));
        let memory =
            GuestMemoryMmap::<()>::from_ranges(&[(GuestAddress(0), 0x80_0000)]).expect("memory");
        let rings: Vec<MockSplitQueue<'_, GuestMemoryMmap>> = (0..3u64)
            .map(|ring| MockSplitQueue::create(&memory, GuestAddress(ring * 0x10_0000), 256))
            .collect();
        let kicks: Vec<EventFd> = (0..3)
            .map(|_| EventFd::new(EFD_NONBLOCK).expect("a kick"))
            .collect();
        let activation = || Activation {
            activated: Activated::ByDriver,
            memory: memory.clone(),
            features: VERSION_1,
            queues: rings
                .iter()
                .zip(&kicks)
                .map(|(ring, kick)| {
                    Some(Active {
                        queue: ring.create_queue::<Queue>().expect("a queue"),
                        kick: kick.try_clone().expect("a kick"),
                        interrupt: Interrupt {
                            msix: msix.clone(),
                            vector: 0,
                        },
                    })
                })
                .collect(),
        };
        let gate = Gate::alive(1);
        let mut net = Net::new([2, 0, 0, 0, 0, 1], 1500, tap, 1)
            .expect("the tap")
            .held("eth0", gate.clone(), None)
            .expect("a gate");
        let lane = gate.lane("eth0", 0).expect("a lane");
        let used = || rings[1].used().idx().load();
        // One frame for each of the two starts.
        memory
            .write_slice(&[0u8; 12 + 60], GuestAddress(0x40_0000))
            .expect("room");
        let frame = |place: u16| {
            let frame = RawDescriptor::from(Split::new(0x40_0000, 12 + 60, 0, 0));
            rings[1].add_desc_chains(&[frame], place).expect("a frame");
            kicks[1].write(1).expect("a kick");
            std::thread::sleep(std::time::Duration::from_millis(300));
        };

        // A frame waits in the ring before the card is started.
        frame(0);
        CONTROL_FAILS.store(true, std::sync::atomic::Ordering::Release);
        let failed = net.activate(activation());
        CONTROL_FAILS.store(false, std::sync::atomic::Ordering::Release);
        let why = format!("{:#}", failed.expect_err("the start fails"));
        assert!(why.contains("control queue's start fail"), "{why}");
        assert_eq!(gate.served(), Vec::<(String, u16)>::new());
        assert_eq!(
            (used(), lane.taken_to(), lane.buffered_bytes()),
            (0, 0, 0),
            "a start that failed took no frame: no copy is left without a thread to send it"
        );
        kicks[1].write(1).expect("a kick");
        std::thread::sleep(std::time::Duration::from_millis(300));
        assert_eq!(
            (used(), lane.taken_to()),
            (0, 0),
            "nothing takes a frame of a net whose start failed"
        );

        // The control: started whole, its transmit queue is served, and the frame that waits is taken.
        net.activate(activation()).expect("the net starts");
        assert_eq!(gate.served(), [("eth0".to_owned(), 0)]);
        std::thread::sleep(std::time::Duration::from_millis(300));
        assert_eq!((used(), lane.taken_to()), (1, 1));

        // One part cannot be made quiet: the others are stopped all the same, and then the error is said.
        RECEIVE_FAILS.store(true, std::sync::atomic::Ordering::Release);
        let failed = net.quiesce();
        RECEIVE_FAILS.store(false, std::sync::atomic::Ordering::Release);
        let why = format!("{:#}", failed.expect_err("the receive ring's stop fails"));
        assert!(why.contains("receive ring's stop fail"), "{why}");
        assert!(
            net.pairs.is_empty() && net.control.is_none(),
            "no part of the net runs on after an error in another"
        );
        assert!(gate.served().is_empty());
        net.reset().end();
        assert!(gate.served().is_empty());
        assert_eq!(gate.lanes().len(), 1, "a net that is reset keeps its queue");
        drop(net);
        assert!(
            gate.lanes().is_empty(),
            "and a net that is gone takes it along"
        );
    }

    #[test]
    fn the_hardware_address_is_made_from_the_address() {
        assert_eq!(
            mac(Ipv4Addr::new(10, 1, 2, 3)),
            [0x02, 0x00, 0x0a, 0x01, 0x02, 0x03]
        );
    }
}
