//! A disk's session that has ended while the disk still has one of its
//! requests, and the next session of the same vmm.
use super::*;

const APART: u64 = 0x40000;

/// A machine with two rings and its vmm, which keeps the rings' counters from
/// one session to the next.
struct Machine {
    memory: GuestMemoryMmap,
    file: File,
    kicks: [EventFd; 2],
    call: EventFd,
    landing: Arc<super::super::Landing>,
}

struct Session {
    frontend: Frontend,
    serving: std::thread::JoinHandle<std::io::Result<()>>,
}

impl Machine {
    fn new() -> Self {
        let file = memfd();
        let region =
            MmapRegion::from_file(FileOffset::new(file.try_clone().unwrap(), 0), MEMORY).unwrap();
        let region = GuestRegionMmap::new(region, GuestAddress(0)).unwrap();
        Self {
            memory: GuestMemoryMmap::from_regions(vec![region]).unwrap(),
            file,
            kicks: [EventFd::new(0).unwrap(), EventFd::new(0).unwrap()],
            call: EventFd::new(0).unwrap(),
            landing: Arc::default(),
        }
    }

    fn at(ring: u64, offset: u64) -> GuestAddress {
        GuestAddress(ring * APART + offset)
    }

    /// Serves the disk to the vmm, with ring 0 from `base` on.
    fn joins(&self, block: Arc<Gated>, base: u16) -> Session {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let mapped = Arc::new(super::super::Mapped::of_volume(self.landing.clone()));
        let serving = std::thread::spawn(move || {
            let around = super::super::Around {
                channel: &super::super::Channel::default(),
                watcher: &watcher(),
                volume: "former",
                mapped: &mapped,
            };
            serve(theirs, block, id("former"), 2, around)
        });
        let mut frontend = Frontend::from_stream(ours, 2);
        frontend.set_owner().unwrap();
        frontend.get_features().unwrap();
        let protocol = vhost::vhost_user::VhostUserVirtioFeatures::PROTOCOL_FEATURES.bits();
        frontend.set_features(VERSION_1 | protocol).unwrap();
        frontend.get_protocol_features().unwrap();
        frontend
            .set_protocol_features(
                VhostUserProtocolFeatures::CONFIG | VhostUserProtocolFeatures::MQ,
            )
            .unwrap();
        // The device's addresses are the machine's own here.
        frontend
            .set_mem_table(&[VhostUserMemoryRegionInfo {
                guest_phys_addr: 0,
                memory_size: MEMORY as u64,
                userspace_addr: 0,
                mmap_offset: 0,
                mmap_handle: self.file.as_raw_fd(),
            }])
            .unwrap();
        for (ring, base) in [(0, base), (1, 0)] {
            let at = ring as u64 * APART;
            let addresses = VringConfigData {
                queue_max_size: SIZE,
                queue_size: SIZE,
                flags: 0,
                desc_table_addr: at + TABLE,
                used_ring_addr: at + USED,
                avail_ring_addr: at + AVAILABLE,
                log_addr: None,
            };
            frontend.set_vring_num(ring, SIZE).unwrap();
            frontend.set_vring_addr(ring, &addresses).unwrap();
            frontend.set_vring_base(ring, base).unwrap();
            frontend.set_vring_call(ring, &self.call).unwrap();
            frontend.set_vring_kick(ring, &self.kicks[ring]).unwrap();
            frontend.set_vring_enable(ring, true).unwrap();
        }
        Session { frontend, serving }
    }

    /// Hands over request `turn` of `ring`, of one block of data or of none.
    fn hands(&self, ring: u64, turn: u16, kind: u32) {
        let memory = &self.memory;
        let header = Self::at(ring, BUFFERS);
        memory.write_obj(kind, header).unwrap();
        memory.write_obj(0u64, GuestAddress(header.0 + 8)).unwrap();
        let next = if kind == FLUSH { 2 } else { 1 };
        for (index, addr, len, flags, next) in [
            (0u64, header.0, 16u32, NEXT, next),
            (1, header.0 + 0x1000, 4096, NEXT | WRITE, 2),
            (2, header.0 + 0x2000, 1, WRITE, 0u16),
        ] {
            memory.write_obj(addr, Self::at(ring, index * 16)).unwrap();
            memory
                .write_obj(len, Self::at(ring, index * 16 + 8))
                .unwrap();
            memory
                .write_obj(flags, Self::at(ring, index * 16 + 12))
                .unwrap();
            memory
                .write_obj(next, Self::at(ring, index * 16 + 14))
                .unwrap();
        }
        let place = AVAILABLE + 4 + 2 * u64::from(turn % SIZE);
        memory.write_obj(0u16, Self::at(ring, place)).unwrap();
        memory
            .write_obj(turn + 1, Self::at(ring, AVAILABLE + 2))
            .unwrap();
        self.kicks[ring as usize].write(1).unwrap();
    }

    fn answered(&self, ring: u64) -> u16 {
        self.memory.read_obj(Self::at(ring, USED + 2)).unwrap()
    }
}

fn started(block: &Gated) {
    let began = std::time::Instant::now();
    while block.started.load(Ordering::SeqCst) == 0 {
        assert!(began.elapsed() < Duration::from_secs(5));
        std::thread::sleep(Duration::from_millis(1));
    }
}

/// The disk holds a read of ring 0 as the vmm's link breaks, and the vmm joins
/// again: every kick it gives ring 1 is the new session's.
#[test]
fn a_kick_for_a_new_session_is_not_taken_by_the_one_before_it() {
    let (machine, block) = (Machine::new(), Arc::new(Gated::default()));
    let first = machine.joins(block.clone(), 0);
    machine.hands(0, 0, 0);
    started(&block);
    drop(first.frontend);
    let second = machine.joins(block.clone(), 1);
    for turn in 0..200 {
        machine.hands(1, turn, FLUSH);
        let began = std::time::Instant::now();
        while machine.answered(1) <= turn {
            assert!(
                began.elapsed() < Duration::from_secs(5),
                "request {turn} of ring 1 is not answered"
            );
            std::thread::yield_now();
        }
    }
    block.open();
    drop(second.frontend);
    first.serving.join().unwrap().unwrap();
    second.serving.join().unwrap().unwrap();
}

/// A session whose link holds still reads its kicks: another one begins after
/// it, not beside it.
#[test]
fn a_new_session_begins_when_the_one_before_reads_no_kick_any_more() {
    let (machine, block) = (Machine::new(), Arc::new(Gated::default()));
    let first = machine.joins(block.clone(), 0);
    // Answered once the rings run.
    first.frontend.get_features().unwrap();
    let (began, begins) = channel();
    std::thread::scope(|scope| {
        let second = scope.spawn(|| {
            let second = machine.joins(block.clone(), 0);
            second.frontend.get_features().unwrap();
            began.send(()).unwrap();
            second
        });
        let beside = begins.recv_timeout(Duration::from_millis(500)).is_ok();
        drop(first.frontend);
        let second = second.join().unwrap();
        assert!(!beside, "both sessions read the kicks");
        drop(second.frontend);
        second.serving.join().unwrap().unwrap();
    });
    first.serving.join().unwrap().unwrap();
}
