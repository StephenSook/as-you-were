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

/// A ring of a disk that goes on after a crash.
fn ordered<B: Block>(disk: Arc<B>) -> Ring {
    let watcher = watcher();
    let ring = ring(disk, watcher.clone());
    watcher.keep_order();
    ring
}

/// What a crash cannot have done twice need not wait.
#[test]
fn a_disk_that_is_not_kept_answers_a_request_beside_one_in_the_same_place() {
    let disk = Arc::new(Paused::default());
    let ring = ring(disk.clone(), watcher());
    ring.change(0, OUT, 8);
    ring.memory
        .write_obj(b'A', GuestAddress(ring.header(0) + 4096))
        .unwrap();
    ring.submit(1);
    let start = std::time::Instant::now();
    while disk.paused.started.load(Ordering::SeqCst) == 0 {
        assert!(start.elapsed() < Duration::from_secs(3));
        std::thread::yield_now();
    }
    read_request(&ring.memory, 1, 8);
    ring.submit(2);
    ring.until_answered(1, Duration::from_secs(3));
    assert_eq!((ring.status(0), ring.status(1)), (0xff, 0));
    disk.paused.open();
    ring.until_answered(2, Duration::from_secs(3));
    drop(ring.frontend);
    ring.serving.join().unwrap().unwrap();
}

fn cut(kind: u32) {
    let disk = Arc::new(Paused::default());
    let ring = ordered(disk.clone());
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
    let disk = Arc::new(Recorded::default());
    // B is one sector into A.
    let mut crashed = Crashed::with(disk.clone(), [9, 8], &[1]);
    crashed.start(0);
    std::thread::sleep(Duration::from_millis(100));
    assert!(disk.done().is_empty(), "B went before A: {:?}", disk.done());
    crashed.start(1);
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

/// A machine of two rings that a crash left with one write handed over in
/// each, and the disk's server that goes on with it.
struct Crashed<B: Block> {
    memory: GuestMemoryMmap,
    device: crate::vhost::Device<B>,
    kicks: Vec<EventFd>,
    kept: tempfile::TempDir,
}

const APART: u64 = 0x40000;

impl<B: Block> Crashed<B> {
    /// The rings' writes are at `sectors`; those of the rings `open` were
    /// taken before the crash, in this order.
    fn with(disk: Arc<B>, sectors: [u64; 2], open: &[u16]) -> Self {
        use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
        let file = memfd();
        let region =
            MmapRegion::from_file(FileOffset::new(file.try_clone().unwrap(), 0), MEMORY).unwrap();
        let memory: GuestMemoryMmap = GuestMemoryMmap::from_regions(vec![
            GuestRegionMmap::new(region, GuestAddress(0)).unwrap(),
        ])
        .unwrap();
        let kept = tempfile::tempdir().unwrap();
        let table = crate::vhost::Table {
            dir: kept.path().join("round"),
            owed: Arc::new(Mutex::new(crate::vhost::Owed::Open)),
        };
        let mut device = crate::vhost::Device::new(
            disk,
            [0; 20],
            2,
            watcher().gate("round".into(), || 0),
            Arc::default(),
            "round".into(),
            Some(table.clone()),
        )
        .unwrap();
        let (given, open_before) = crate::vhost::inflight::create(&table.dir, 2, SIZE, 2).unwrap();
        for (taken, ring) in (100u64..).zip(open) {
            // Its row is marked in flight, as the disk's `taken`th.
            let row = u64::from(*ring) * given.mmap_size / 2 + 16;
            let mut marked = [0; 16];
            marked[0] = 1;
            marked[8..].copy_from_slice(&taken.to_le_bytes());
            std::os::unix::fs::FileExt::write_all_at(&open_before, &marked, row).unwrap();
        }
        device.set_inflight_fd(&given, open_before).unwrap();
        let whole = vhost::vhost_user::message::VhostUserMemoryRegion::new(0, MEMORY as u64, 0, 0);
        device.set_mem_table(&[whole], vec![file], None).unwrap();
        let crashed = Self {
            memory,
            device,
            kicks: vec![EventFd::new(0).unwrap(), EventFd::new(0).unwrap()],
            kept,
        };
        for (ring, sector) in (0..).zip(sectors) {
            crashed.hand(ring, 0, OUT, sector);
        }
        crashed
    }

    fn at(ring: u64, offset: u64) -> GuestAddress {
        GuestAddress(ring * APART + offset)
    }

    /// Request `index` of `ring`: 4095 bytes from `sector`.
    fn hand(&self, ring: u64, index: u16, kind: u32, sector: u64) {
        let memory = &self.memory;
        let header = Self::at(ring, BUFFERS + u64::from(index) * 0x2000);
        memory.write_obj(kind, header).unwrap();
        memory
            .write_obj(sector, GuestAddress(header.0 + 8))
            .unwrap();
        let first = index * 3;
        let data = if kind == OUT { NEXT } else { NEXT | WRITE };
        for (descriptor, (addr, len, flags, next)) in (first..).zip([
            (header.0, 16u32, NEXT, first + 1),
            (header.0 + 0x1000, 4096, data, first + 2),
            (header.0 + 0x1fff, 1, WRITE, 0),
        ]) {
            let base = u64::from(descriptor) * 16;
            memory.write_obj(addr, Self::at(ring, base)).unwrap();
            memory.write_obj(len, Self::at(ring, base + 8)).unwrap();
            memory.write_obj(flags, Self::at(ring, base + 12)).unwrap();
            memory.write_obj(next, Self::at(ring, base + 14)).unwrap();
        }
        let place = AVAILABLE + 4 + 2 * u64::from(index);
        memory.write_obj(first, Self::at(ring, place)).unwrap();
        memory
            .write_obj(index + 1, Self::at(ring, AVAILABLE + 2))
            .unwrap();
        self.kicks[ring as usize].write(1).unwrap();
    }

    fn start(&mut self, ring: u32) {
        use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
        let at = u64::from(ring) * APART;
        let flags = vhost::vhost_user::message::VhostUserVringAddrFlags::empty();
        let device = &mut self.device;
        device.set_vring_num(ring, u32::from(SIZE)).unwrap();
        device
            .set_vring_addr(ring, flags, at + TABLE, at + USED, at + AVAILABLE, 0)
            .unwrap();
        let kick = &self.kicks[ring as usize];
        // SAFETY: the descriptor is a duplicate nothing else owns.
        let given = unsafe { File::from_raw_fd(libc::dup(kick.as_raw_fd())) };
        device.set_vring_kick(ring as u8, Some(given)).unwrap();
        device.set_vring_enable(ring, true).unwrap();
    }

    fn stop(&mut self, ring: u32) {
        use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
        self.device.get_vring_base(ring).unwrap();
    }

    /// The table as the vmm finds it by its path.
    fn table(&self) -> File {
        let path = self.kept.path().join("round").join("inflight");
        File::options().read(true).write(true).open(path).unwrap()
    }

    fn answered(&self, ring: u64) -> u16 {
        self.memory.read_obj(Self::at(ring, USED + 2)).unwrap()
    }

    fn until_answered(&self, ring: u64, count: u16) {
        let began = std::time::Instant::now();
        while self.answered(ring) < count {
            assert!(began.elapsed() < Duration::from_secs(3), "ring {ring}");
            std::thread::sleep(Duration::from_millis(1));
        }
    }
}

/// Half of ring 0's write was on the disk when the crash came, and ring 1's
/// read of the same place waited for it. Ring 1 is there again before.
#[test]
fn a_read_left_open_sees_all_of_a_write_that_was_taken_before_it() {
    let disk = Arc::new(Slow(Mutex::new(vec![b'-'; 1 << 20])));
    disk.0.lock().unwrap()[4096..6144].fill(b'A');
    let mut crashed = Crashed::with(disk.clone(), [8, 8], &[0, 1]);
    let data = Crashed::<Slow>::at(0, BUFFERS + 0x1000);
    crashed.memory.write_slice(&[b'A'; 4096], data).unwrap();
    crashed.hand(1, 0, 0, 8);
    crashed.start(1);
    std::thread::sleep(Duration::from_millis(100));
    crashed.start(0);
    crashed.until_answered(0, 1);
    crashed.until_answered(1, 1);
    let mut read = [0; 4095];
    let data = Crashed::<Slow>::at(1, BUFFERS + 0x1000);
    crashed.memory.read_slice(&mut read, data).unwrap();
    assert_eq!(read, [b'A'; 4095]);
}

/// The next crash finds in the table in which order the disk took them, and
/// not each ring its own.
#[test]
fn the_table_says_in_which_order_a_disk_took_the_requests_of_its_rings() {
    let disk = Arc::new(Paused::default());
    let mut crashed = Crashed::with(disk.clone(), [8, 8], &[0]);
    let data = Crashed::<Paused>::at(0, BUFFERS + 0x1000);
    crashed.memory.write_slice(b"A", data).unwrap();
    let region = crashed.device.inflight.clone().unwrap();
    crashed.start(0);
    let taken = |ring| {
        (region.left_open().any(|open| open == ring))
            .then(|| region.queue(ring, SIZE).unwrap().when(0))
    };
    let until = |ring| {
        let began = std::time::Instant::now();
        while taken(ring).is_none() {
            assert!(began.elapsed() < Duration::from_secs(3), "ring {ring}");
            std::thread::sleep(Duration::from_millis(1));
        }
        taken(ring)
    };
    let first = until(0);
    crashed.start(1);
    let second = until(1);
    disk.paused.open();
    crashed.until_answered(1, 1);
    assert!(second > first, "{second:?} after {first:?}");
}

/// The vmm stops ring 0 before it starts ring 1 again: it expects what was
/// open in ring 0 to be answered, and there is nothing to wait for.
#[test]
fn a_ring_can_be_stopped_while_another_is_not_there_again() {
    use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
    let disk = Arc::new(Recorded::default());
    let mut crashed = Crashed::with(disk.clone(), [8, 8], &[1, 0]);
    let (say, stopped) = channel();
    std::thread::spawn(move || {
        crashed.start(0);
        std::thread::sleep(Duration::from_millis(50));
        crashed.device.set_vring_enable(0, false).unwrap();
        say.send(crashed.answered(0)).unwrap();
        crashed.start(1);
        crashed.until_answered(1, 1);
        say.send(crashed.answered(1)).unwrap();
    });
    let limit = Duration::from_secs(5);
    assert_eq!(stopped.recv_timeout(limit), Ok(1), "ring 0 hangs");
    assert_eq!(stopped.recv_timeout(limit), Ok(1), "ring 1 hangs");
    assert_eq!(disk.done(), ["write 4096", "write 4096"]);
}

/// The machine resets its disk while ring 0 waits for ring 1 to be there
/// again. That ends every request, answered or not: the vmm gives the table
/// back with none marked, and gets a new one.
#[test]
fn a_machine_that_starts_anew_does_not_wait_for_what_it_had_open_before() {
    use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
    use vhost::vhost_user::message::VhostUserInflight;
    for started in [false, true] {
        let disk = Arc::new(Recorded::default());
        let mut crashed = Crashed::with(disk, [8, 32], &[0, 1]);
        if started {
            crashed.start(0);
            std::thread::sleep(Duration::from_millis(50));
            crashed.stop(0);
        }
        let given = crashed.device.inflight.as_ref().unwrap().given();
        let asked = VhostUserInflight::new(0, 0, 2, SIZE);
        // As it is, it is still needed.
        let as_it_is = crashed.table();
        crashed.device.set_inflight_fd(&given, as_it_is).unwrap();
        assert!(crashed.device.get_inflight_fd(&asked).is_err());

        let emptied = crashed.table();
        for row in 0..2 * u64::from(SIZE) {
            let queue = row / u64::from(SIZE);
            let mark = queue * given.mmap_size / 2 + 16 + row % u64::from(SIZE) * 16;
            std::os::unix::fs::FileExt::write_all_at(&emptied, &[0], mark).unwrap();
        }
        crashed.device.set_inflight_fd(&given, emptied).unwrap();
        let (given, new) = crashed.device.get_inflight_fd(&asked).unwrap();
        crashed.device.set_inflight_fd(&given, new).unwrap();
        for index in [AVAILABLE + 2, USED + 2] {
            let at = Crashed::<Recorded>::at(0, index);
            crashed.memory.write_obj(0u16, at).unwrap();
        }
        crashed.start(0);
        crashed.hand(0, 0, OUT, 8);
        crashed.until_answered(0, 1);
    }
}

/// Ring 0 waited for ring 1, was stopped, and started with another kick. It
/// was woken by the one before: its requests had no answer until the machine
/// kicked again, and one that waits for the answer first does not.
#[test]
fn a_ring_that_waits_for_another_is_woken_by_the_kick_it_has_now() {
    let disk = Arc::new(Recorded::default());
    let mut crashed = Crashed::with(disk, [8, 32], &[1]);
    crashed.start(0);
    std::thread::sleep(Duration::from_millis(50));
    crashed.stop(0);
    crashed.kicks[0] = EventFd::new(0).unwrap();
    crashed.start(0);
    std::thread::sleep(Duration::from_millis(50));
    assert_eq!(crashed.answered(0), 0);
    crashed.start(1);
    crashed.until_answered(1, 1);
    crashed.until_answered(0, 1);
}

/// The machine's vmm is gone and its memory replaced by zeroes: an index of
/// zero is one request more than 65535.
#[test]
fn nothing_is_taken_from_memory_that_is_not_the_machine_s_any_more() {
    let disk = Arc::new(Recorded::default());
    let mut crashed = Crashed::with(disk.clone(), [8, 8], &[]);
    for index in [AVAILABLE + 2, USED + 2] {
        let at = Crashed::<Recorded>::at(0, index);
        crashed.memory.write_obj(u16::MAX, at).unwrap();
    }
    crashed.start(0);
    std::thread::sleep(Duration::from_millis(50));
    crashed.device.mapped.let_go();
    crashed.kicks[0].write(1).unwrap();
    std::thread::sleep(Duration::from_millis(100));
    let region = crashed.device.inflight.clone().unwrap();
    assert_eq!(region.left_open().next(), None, "a request of nobody");
}

/// The machine is gone before its ring is there again: what it left open is no
/// request for the first sector, as its memory reads now, and stays open.
#[test]
fn nothing_is_taken_again_from_memory_that_is_not_the_machine_s_any_more() {
    let disk = Arc::new(Recorded::default());
    let mut crashed = Crashed::with(disk.clone(), [8, 8], &[0]);
    crashed.device.mapped.let_go();
    crashed.start(0);
    std::thread::sleep(Duration::from_millis(100));
    let region = crashed.device.inflight.clone().unwrap();
    assert_eq!(region.left_open().collect::<Vec<_>>(), [0]);
    assert!(disk.done().is_empty());
}

/// Ring 0 is stopped as soon as both are there again. What it had open was
/// taken after what ring 1 had, and is answered by the stop.
#[test]
fn a_ring_that_is_stopped_waits_until_the_others_have_taken_theirs_again() {
    for round in 0..50 {
        let disk = Arc::new(Slow(Mutex::new(vec![b'-'; 1 << 20])));
        let mut crashed = Crashed::with(disk.clone(), [8, 8], &[1, 0]);
        for (ring, byte) in [(0, b'A'), (1, b'B')] {
            let data = Crashed::<Slow>::at(ring, BUFFERS + 0x1000);
            crashed.memory.write_slice(&[byte; 4096], data).unwrap();
        }
        crashed.start(0);
        crashed.start(1);
        crashed.stop(0);
        assert_eq!(crashed.answered(0), 1, "round {round}");
        crashed.until_answered(1, 1);
        assert!(
            disk.0.lock().unwrap()[4096..8191] == [b'A'; 4095],
            "round {round}"
        );
    }
}

/// The crash came when the answer was in the used ring and its machine not yet
/// called: with nothing left open and nothing new to ask, it sleeps until
/// somebody does. The vmm gives what to call before the ring runs, or after.
#[test]
fn a_ring_that_is_there_again_calls_its_machine() {
    use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
    for before in [true, false] {
        let disk = Arc::new(Recorded::default());
        let mut crashed = Crashed::with(disk.clone(), [8, 8], &[]);
        let used = Crashed::<Recorded>::at(0, USED + 2);
        crashed.memory.write_obj(1u16, used).unwrap();
        let call = EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK).unwrap();
        // SAFETY: the descriptor is a duplicate nothing else owns.
        let given = unsafe { File::from_raw_fd(libc::dup(call.as_raw_fd())) };
        if before {
            crashed.device.set_vring_call(0, Some(given)).unwrap();
            crashed.start(0);
        } else {
            crashed.start(0);
            crashed.device.set_vring_call(0, Some(given)).unwrap();
        }
        let began = std::time::Instant::now();
        while call.read().is_err() {
            assert!(began.elapsed() < Duration::from_secs(3), "before: {before}");
            std::thread::sleep(Duration::from_millis(1));
        }
        assert!(disk.done().is_empty(), "it was answered");
    }
}

/// A disk whose requests take their time over each sector, so that two at
/// once in one place would mix.
struct Slow(Mutex<Vec<u8>>);

impl Block for Slow {
    type Error = std::io::Error;
    fn size(&self) -> u64 {
        1 << 20
    }
    fn read(&self, at: u64, data: &mut [u8]) -> std::io::Result<()> {
        for (sector, into) in (0..).zip(data.chunks_mut(512)) {
            let from = at as usize + sector * 512;
            into.copy_from_slice(&self.0.lock().unwrap()[from..from + into.len()]);
            std::thread::sleep(Duration::from_millis(1));
        }
        Ok(())
    }
    fn write(&self, at: u64, data: &[u8]) -> std::io::Result<()> {
        for (sector, from) in (0..).zip(data.chunks(512)) {
            let to = at as usize + sector * 512;
            self.0.lock().unwrap()[to..to + from.len()].copy_from_slice(from);
            std::thread::sleep(Duration::from_millis(1));
        }
        Ok(())
    }
    fn write_zeroes(&self, _: u64, _: u64) -> std::io::Result<()> {
        Ok(())
    }
    fn discard(&self, _: u64, _: u64) -> std::io::Result<()> {
        Ok(())
    }
    fn flush(&self) -> std::io::Result<()> {
        Ok(())
    }
}

/// Neither A nor B was answered, so the machine is owed no order between
/// them. It gets the one they were taken in, whichever ring is there again
/// before the other.
#[test]
fn two_writes_of_one_block_left_open_on_two_rings_end_as_the_one_taken_last() {
    use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
    for (order, taken) in [
        ([0, 1], [0, 1]),
        ([0, 1], [1, 0]),
        ([1, 0], [0, 1]),
        ([1, 0], [1, 0]),
    ] {
        let disk = Arc::new(Slow(Mutex::new(vec![b'-'; 1 << 20])));
        let mut crashed = Crashed::with(disk.clone(), [8, 8], &taken);
        for (ring, byte) in [(0, b'A'), (1, b'B')] {
            let data = Crashed::<Slow>::at(ring, BUFFERS + 0x1000);
            crashed.memory.write_slice(&[byte; 4096], data).unwrap();
        }
        // Reads handed over from here on, one of them before the second ring
        // is there.
        crashed.start(order[0]);
        crashed.hand(order[0].into(), 1, 0, 8);
        std::thread::sleep(Duration::from_millis(5));
        crashed.start(order[1]);
        crashed.hand(order[1].into(), 1, 0, 8);
        for ring in [0, 1] {
            crashed.until_answered(ring, 2);
        }
        let asked = vhost::vhost_user::message::VhostUserInflight::new(0, 0, 2, SIZE);
        assert!(crashed.device.get_inflight_fd(&asked).is_err(), "rings run");
        for ring in [0, 1] {
            crashed.device.set_vring_enable(ring, false).unwrap();
        }
        crashed.device.get_inflight_fd(&asked).unwrap();
        std::thread::sleep(Duration::from_millis(50));
        assert_eq!([0, 1].map(|ring| crashed.answered(ring)), [2, 2]);
        let end = disk.0.lock().unwrap()[4096..8191].to_vec();
        let last = if taken[1] == 0 { b'A' } else { b'B' };
        assert_eq!(end, [last; 4095], "{taken:?}, there again {order:?}");
        for ring in [0, 1] {
            let mut read = [0; 4095];
            let data = Crashed::<Slow>::at(ring, BUFFERS + 0x2000 + 0x1000);
            crashed.memory.read_slice(&mut read, data).unwrap();
            assert!(read[..] == end[..], "ring {ring} read what is gone since");
        }
    }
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
    let ring = ordered(disk.clone());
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
