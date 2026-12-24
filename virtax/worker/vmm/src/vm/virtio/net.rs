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
    Activated, Activation, Active, Backend, Ending, Position, Positions, RING_EVENT_IDX,
    RING_INDIRECT_DESC, VERSION_1,
};
use crate::hold::{Gate, Kept, Stood, ToTap};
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
    gate: Option<(String, Arc<Gate>)>,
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
        for pair in 0..self.pairs() {
            gate.lane(name, pair)?;
        }
        self.gate = Some((name.to_owned(), gate));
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
        let features = activation.features;
        // Only a queue that comes from a state has frames to copy as it starts: the machine stands then,
        // and the state is their instant. After a pause the copies of the stop are kept, and a ring that
        // the machine's own driver starts holds nothing yet.
        let from_state = matches!(activation.activated, Activated::FromState);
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
        let mut started = Vec::with_capacity(pairs);
        for pair in 0..pairs {
            let (Some(Some(receive)), Some(Some(transmit))) = (queues.next(), queues.next()) else {
                continue;
            };
            let rings = [receive, transmit];
            let vhost = self.start_pair(&memory, features, pair, &rings)?;
            let [_, transmit] = rings;
            let held = match &self.gate {
                Some((name, gate)) => Some(held::start(
                    memory.clone(),
                    transmit,
                    gate.lane(name, u16::try_from(pair)?)?,
                    Arc::new(ToTap(self.taps.0[pair].try_clone()?)),
                    self.sent.clone(),
                    from_state.then(|| gate.instant()),
                )?),
                None => None,
            };
            started.push(Pair {
                first: pair * 2,
                vhost,
                held,
            });
        }
        self.pairs = started;
        if let Some(Some(control)) = queues.next() {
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
        Ok(())
    }

    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        let mut positions = vec![None; usize::from(self.queues())];
        for mut pair in std::mem::take(&mut self.pairs) {
            let held = pair.held.take();
            let stopped = (0..2).try_for_each(|index| -> anyhow::Result<()> {
                if index == 1 && held.is_some() {
                    return Ok(());
                }
                pair.vhost.set_backend(index, None)?;
                let next = u16::try_from(pair.vhost.get_vring_base(index)?)?;
                if let Some(position) = positions.get_mut(pair.first + index) {
                    *position = Some(Position::settled(next));
                }
                Ok(())
            });
            self.idle.push(pair.vhost);
            // The transmit thread is stopped whatever became of the receive ring: nothing of this pair
            // sends after this, also when the pair cannot be made quiet.
            let queue = held.map(Held::end);
            stopped?;
            if let Some(queue) = queue {
                let queue = queue
                    .ok_or_else(|| anyhow::anyhow!("the net's held transmit thread panicked"))?;
                if let Some(position) = positions.get_mut(pair.first + 1) {
                    *position = Some(Position::of(&queue));
                }
            }
        }
        if let Some(control) = self.control.take() {
            control.stop.set();
            let queue = control
                .thread
                .join()
                .map_err(|_| anyhow::anyhow!("the net's control thread panicked"))?;
            if let Some(position) = positions.get_mut(control.index) {
                *position = Some(Position::of(&queue));
            }
        }
        Ok(positions)
    }

    fn save_more(&self, device: &mut saved::Device) {
        if let Some((name, gate)) = &self.gate {
            let kept = gate.kept(name);
            device.held = Some(saved::Held {
                owner: kept.owner,
                before: kept.before,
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
            (Some((name, gate)), Some(held)) => {
                let kept = Kept {
                    owner: held.owner,
                    before: held.before,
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
                if let Some((name, gate)) = &self.gate
                    && let Ok(lane) = gate.lane(name, u16::try_from(pair.first / 2).unwrap_or(0))
                {
                    let sent = self.sent.clone();
                    ending.then(move || held::ring_gone(&lane, sent.as_ref()));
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
    use super::*;

    #[test]
    fn the_hardware_address_is_made_from_the_address() {
        assert_eq!(
            mac(Ipv4Addr::new(10, 1, 2, 3)),
            [0x02, 0x00, 0x0a, 0x01, 0x02, 0x03]
        );
    }
}
