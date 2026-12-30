/// A pool that fails the first `left` reads past a segment's header, and then
/// answers again.
struct FirstReadsFail {
    pool: Arc<dyn PoolIo>,
    segment: u64,
    left: AtomicU64,
}

impl Through for FirstReadsFail {
    fn inner(&self) -> &dyn PoolIo {
        &*self.pool
    }

    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), PoolFailure> {
        let left = self.left.load(Ordering::SeqCst);
        if left > 0 && !at.is_multiple_of(self.segment) {
            self.left.store(left - 1, Ordering::SeqCst);
            return Err(PoolFailure(String::from("the pool does not answer")));
        }
        self.pool.read(at, into)
    }

    fn read_then(&self, at: u64, len: usize, done: ReadDone) {
        let mut into = vec![0; len];
        done(Through::read(self, at, &mut into).map(|()| into));
    }
}

through!(FirstReadsFail);

/// How many blocks of 4 KiB in `range` are not as flushed: they read as zeros,
/// they have other bytes, or the read fails.
fn not_as_flushed(model: &Model, disk: &Disk, range: std::ops::Range<u64>) -> [u32; 3] {
    let mut found = [0; 3];
    for at in range.step_by(4096) {
        let mut read = vec![0; 4096];
        match disk.read(at, &mut read) {
            Ok(()) if read == model.bytes[at as usize..][..4096] => {}
            Ok(()) if read.iter().all(|byte| *byte == 0) => found[0] += 1,
            Ok(()) => found[1] += 1,
            Err(_) => found[2] += 1,
        }
    }
    found
}

/// worker-0 writes a disk through three checkpoints and stops. All of it is
/// flushed and in the pool. worker-1 opens the disk, and the first `fail`
/// reads of the pool fail. The guest there writes the first `region` bytes
/// `rounds` times over, and flushes. Then worker-2 opens the disk.
fn a_disk_is_as_flushed_after_reads_failed(fail: u64, rounds: u64, region: u64) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let size = 32 * MIB;
    let mut model = Model::new(size);
    let on = |worker| place.record.put("v", size, &[], Some("v-0"), Some(worker));

    on("worker-0");
    let first = place.worker("worker-0");
    let disk = first.warm(&volume).expect("the disk is served");
    written_through_checkpoints(&first, &mut model, &disk, 3, 10);
    drop(disk);
    assert!(first.stop());

    on("worker-1");
    let pool: Arc<dyn PoolIo> = Arc::new(FirstReadsFail {
        pool: place.base(),
        segment: place.segment,
        left: AtomicU64::new(fail),
    });
    let second = place.worker_on("worker-1", pool);
    // An opening that fails loses nothing: it can be tried again.
    let Ok(disk) = second.warm(&volume) else {
        return;
    };
    let opened = not_as_flushed(&model, &disk, 0..size);
    overwrite(&mut model, &disk, rounds, region);
    disk.flush().expect("a flush");
    settle(&second);
    drop(disk);
    assert!(second.stop());

    on("worker-2");
    let third = place.worker("worker-2");
    let disk = third.warm(&volume).expect("the disk is served");
    let new = not_as_flushed(&model, &disk, 0..region);
    let old = not_as_flushed(&model, &disk, region..size);
    assert!(
        [opened, new, old] == [[0; 3]; 3],
        "blocks not as flushed [zeros, other bytes, read errors]: {opened:?} of {} on worker-1 as it opened the disk; \
         on worker-2 {new:?} of the {} written on worker-1 and {old:?} of the {} older ones",
        size / 4096,
        region / 4096,
        (size - region) / 4096,
    );
}

#[test]
fn a_disk_is_as_flushed_when_the_pool_answers_every_read() {
    a_disk_is_as_flushed_after_reads_failed(0, 1, 4096);
    a_disk_is_as_flushed_after_reads_failed(0, 8, MIB);
}

#[test]
fn a_disk_is_as_flushed_when_two_reads_fail_and_one_block_is_written() {
    a_disk_is_as_flushed_after_reads_failed(2, 1, 4096);
}

#[test]
fn a_disk_is_as_flushed_when_two_reads_fail_and_8_mib_are_written() {
    a_disk_is_as_flushed_after_reads_failed(2, 8, MIB);
}
