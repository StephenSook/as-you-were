//! Stop A after it reaches the disk but before it reaches the used ring.
use super::*;

#[derive(Default)]
struct Paused {
    byte: AtomicUsize,
    paused: Gated,
}

impl Block for Paused {
    type Error = std::io::Error;
    fn size(&self) -> u64 {
        1 << 20
    }
    fn read(&self, _: u64, data: &mut [u8]) -> std::io::Result<()> {
        data.fill(self.byte.load(Ordering::SeqCst) as u8);
        Ok(())
    }
    fn write(&self, _: u64, data: &[u8]) -> std::io::Result<()> {
        self.byte.store(data[0] as usize, Ordering::SeqCst);
        if data[0] == b'A' {
            self.paused.wait();
        }
        Ok(())
    }
    fn write_zeroes(&self, at: u64, len: u64) -> std::io::Result<()> {
        self.discard(at, len)
    }
    fn discard(&self, _: u64, _: u64) -> std::io::Result<()> {
        self.byte.store(0, Ordering::SeqCst);
        Ok(())
    }
    fn flush(&self) -> std::io::Result<()> {
        Ok(())
    }
}

fn cut(kind: u32) {
    let disk = Arc::new(Paused::default());
    let ring = ring(disk.clone(), watcher());
    let mem = &ring.memory;
    let put = |i, value| {
        mem.write_obj(value, GuestAddress(ring.header(i) + 4096))
            .unwrap()
    };
    ring.change(0, OUT, 8);
    put(0, b'A');
    ring.submit(1);
    let start = std::time::Instant::now();
    while disk.paused.started.load(Ordering::SeqCst) == 0 {
        assert!(start.elapsed() < Duration::from_secs(3));
        std::thread::yield_now();
    }
    read_request(mem, 1, 8);
    ring.submit(2);
    // A disjoint read proves the other worker can make progress.
    read_request(mem, 2, 40);
    ring.submit(3);
    ring.until_answered(1, Duration::from_secs(3));
    ring.change(3, kind, 8);
    if kind == OUT {
        put(3, b'B');
    } else if kind == 11 {
        let at = ring.header(3) + 4096;
        mem.write_obj(8u64, GuestAddress(at)).unwrap();
        mem.write_obj(8u32, GuestAddress(at + 8)).unwrap();
        descriptor(mem, 9, ring.header(3), 16, NEXT, 10);
        descriptor(mem, 10, at, 16, NEXT, 11);
        descriptor(mem, 11, ring.header(3) + 0x1fff, 1, WRITE, 0);
    }
    ring.submit(4);
    std::thread::sleep(Duration::from_millis(100));
    let early = (ring.status(1), ring.status(2), ring.status(3));
    let confirmed = disk.byte.load(Ordering::SeqCst);
    // At this cut only A is open on a broken implementation. A replay
    // replaces an already confirmed B (or brings discarded bytes back).
    if early.2 == 0 {
        disk.paused.open();
        disk.write(4096, b"A").unwrap();
    }
    let replay = disk.byte.load(Ordering::SeqCst);
    disk.paused.open();
    ring.until_answered(4, Duration::from_secs(3));
    assert_eq!(replay, confirmed, "A replayed over an answered change");
    assert_eq!(early, (0xff, 0, 0xff), "only the disjoint read may pass A");
    assert_eq!(
        mem.read_obj::<u8>(GuestAddress(ring.header(1) + 4096))
            .unwrap(),
        b'A'
    );
    assert_eq!(ring.status(3), 0);
    let expected = match kind {
        OUT => b'B',
        11 => 0,
        _ => b'A',
    };
    assert_eq!(disk.byte.load(Ordering::SeqCst), expected as usize);
    drop(ring.frontend);
    ring.serving.join().unwrap().unwrap();
}

#[test]
fn replay_cannot_overwrite_an_answered_b() {
    cut(OUT);
}
#[test]
fn replay_cannot_undo_discard() {
    cut(11);
}
#[test]
fn flush_waits_for_the_used_index() {
    cut(FLUSH);
}

/// Ring 1's write A was left open: it may be on the disk, so what ring 0
/// takes anew could see it, and a write B after that would be undone by A
/// done again.
#[test]
fn nothing_new_is_taken_before_every_ring_has_taken_again_what_was_open() {
    use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
    const APART: u64 = 0x40000;
    let file = memfd();
    let region =
        MmapRegion::from_file(FileOffset::new(file.try_clone().unwrap(), 0), MEMORY).unwrap();
    let memory: GuestMemoryMmap =
        GuestMemoryMmap::from_regions(vec![GuestRegionMmap::new(region, GuestAddress(0)).unwrap()])
            .unwrap();
    // Each ring's request: B is one sector into A.
    for (ring, sector) in [(0u64, 9u64), (1, 8)] {
        let at = |offset: u64| GuestAddress(ring * APART + offset);
        let header = at(BUFFERS).0;
        memory.write_obj(OUT, at(BUFFERS)).unwrap();
        memory.write_obj(sector, at(BUFFERS + 8)).unwrap();
        for (index, (addr, len, flags, next)) in [
            (header, 16u32, NEXT, 1u16),
            (header + 0x1000, 4096, NEXT, 2),
            (header + 0x1fff, 1, WRITE, 0),
        ]
        .into_iter()
        .enumerate()
        {
            let base = index as u64 * 16;
            memory.write_obj(addr, at(base)).unwrap();
            memory.write_obj(len, at(base + 8)).unwrap();
            memory.write_obj(flags, at(base + 12)).unwrap();
            memory.write_obj(next, at(base + 14)).unwrap();
        }
        memory.write_obj(1u16, at(AVAILABLE + 2)).unwrap();
    }
    let disk = Arc::new(Recorded::default());
    let mut device = crate::vhost::Device::new(
        disk.clone(),
        [0; 20],
        2,
        watcher().gate("round".into(), || 0),
        Arc::default(),
        "round".into(),
        None,
    )
    .unwrap();
    let (given, table) = crate::vhost::inflight::make(2, SIZE, 2).unwrap();
    let left = crate::vhost::inflight::Region::take(&given, table.try_clone().unwrap(), 2).unwrap();
    Arc::new(left).queue(1, SIZE).unwrap().taken(0, 1);
    device.set_inflight_fd(&given, table).unwrap();
    let whole = vhost::vhost_user::message::VhostUserMemoryRegion::new(0, MEMORY as u64, 0, 0);
    device.set_mem_table(&[whole], vec![file], None).unwrap();
    let mut start = |ring: u32| {
        let at = u64::from(ring) * APART;
        let flags = vhost::vhost_user::message::VhostUserVringAddrFlags::empty();
        device.set_vring_num(ring, u32::from(SIZE)).unwrap();
        device
            .set_vring_addr(ring, flags, at + TABLE, at + USED, at + AVAILABLE, 0)
            .unwrap();
        let kick = EventFd::new(0).unwrap();
        kick.write(1).unwrap();
        // SAFETY: the descriptor is a duplicate nothing else owns.
        let given = unsafe { File::from_raw_fd(libc::dup(kick.as_raw_fd())) };
        device.set_vring_kick(ring as u8, Some(given)).unwrap();
        device.set_vring_enable(ring, true).unwrap();
        kick
    };
    let _first = start(0);
    std::thread::sleep(Duration::from_millis(100));
    assert!(disk.done().is_empty(), "B went before A: {:?}", disk.done());
    let _second = start(1);
    let began = std::time::Instant::now();
    while disk.done().len() < 2 {
        assert!(
            began.elapsed() < Duration::from_secs(3),
            "{:?}",
            disk.done()
        );
        std::thread::sleep(Duration::from_millis(1));
    }
    assert_eq!(disk.done(), ["write 4096", "write 4608"]);
}

/// A flush is under way: it harms nothing when a crash has it done again, so
/// what comes after it goes on. The disk here answers the flush last.
#[test]
fn nothing_waits_for_a_flush() {
    #[derive(Default)]
    struct SlowFlush(Paused);
    impl Block for SlowFlush {
        type Error = std::io::Error;
        fn size(&self) -> u64 {
            self.0.size()
        }
        fn read(&self, at: u64, data: &mut [u8]) -> std::io::Result<()> {
            self.0.read(at, data)
        }
        fn write(&self, _: u64, data: &[u8]) -> std::io::Result<()> {
            self.0.byte.store(data[0] as usize, Ordering::SeqCst);
            Ok(())
        }
        fn write_zeroes(&self, _: u64, _: u64) -> std::io::Result<()> {
            Ok(())
        }
        fn discard(&self, _: u64, _: u64) -> std::io::Result<()> {
            Ok(())
        }
        fn flush(&self) -> std::io::Result<()> {
            self.0.paused.wait();
            Ok(())
        }
    }
    let disk = Arc::new(SlowFlush::default());
    let ring = ring(disk.clone(), watcher());
    ring.change(0, FLUSH, 0);
    ring.submit(1);
    let start = std::time::Instant::now();
    while disk.0.paused.started.load(Ordering::SeqCst) == 0 {
        assert!(start.elapsed() < Duration::from_secs(3));
        std::thread::yield_now();
    }
    ring.change(1, OUT, 8);
    read_request(&ring.memory, 2, 40);
    ring.submit(3);
    ring.until_answered(2, Duration::from_secs(3));
    assert_eq!(
        (ring.status(0), ring.status(1), ring.status(2)),
        (0xff, 0, 0)
    );
    disk.0.paused.open();
    ring.until_answered(3, Duration::from_secs(3));
    drop(ring.frontend);
    ring.serving.join().unwrap().unwrap();
}
