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
