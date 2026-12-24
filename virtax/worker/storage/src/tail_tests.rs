use super::*;
use crate::engine::format::Entry;

const SEGMENT: u64 = 16 * BLOCK_U64;

fn layer() -> LayerName {
    LayerName::from("live".to_owned())
}

/// A batch of `blocks` of data and one entry that zeroes.
fn batch(sequence: u64, blocks: usize) -> Vec<u8> {
    let data = vec![sequence as u8 ^ 0x5a; blocks * BLOCK];
    let mut entries = vec![Entry {
        sector: 8 * sequence,
        sectors: 8,
        kind: EntryKind::Zero,
    }];
    if blocks > 0 {
        entries.push(Entry {
            sector: 0,
            sectors: (data.len() / 512) as u32,
            kind: EntryKind::Data {
                crc: data_crc(&data),
            },
        });
    }
    let descriptor = Descriptor {
        tag: tag(layer().as_str()),
        seq: sequence,
        payload_blocks: blocks as u32,
        entries,
    };
    let mut batch = descriptor.encode().unwrap();
    batch.extend_from_slice(&data);
    batch
}

/// A log as the layer lays it out, and the file next to it.
pub(crate) struct Log {
    dir: tempfile::TempDir,
    pub(crate) tail: Arc<Tail>,
    pub(crate) end: u64,
    batches: Vec<Batch>,
}

impl Log {
    pub(crate) fn new(room: u64) -> Self {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join(NAME);
        let blank = Blank::at(&path, room).unwrap();
        let tail = blank.begins(&layer(), SEGMENT, (BLOCK_U64, 0)).unwrap();
        Self {
            dir,
            tail: Arc::new(tail),
            end: BLOCK_U64,
            batches: Vec::new(),
        }
    }

    fn path(&self) -> std::path::PathBuf {
        self.dir.path().join(NAME)
    }

    pub(crate) fn write(&mut self, blocks: usize) -> io::Result<()> {
        let sequence = self.batches.len() as u64;
        let bytes = batch(sequence, blocks);
        let mut at = self.end;
        if at % SEGMENT + bytes.len() as u64 > SEGMENT {
            at = (at / SEGMENT + 1) * SEGMENT + BLOCK_U64;
        }
        self.tail.add(at, sequence, &bytes)?;
        self.end = at + bytes.len() as u64;
        if self.end.is_multiple_of(SEGMENT) {
            self.end += BLOCK_U64;
        }
        self.batches.push(Batch {
            at,
            sequence,
            bytes,
        });
        Ok(())
    }

    fn read(&self) -> Result<Cut, Unread> {
        let file = File::open(self.path()).unwrap();
        read(&|at, into: &mut [u8]| file.read_exact_at(into, at))
    }

    /// Changes one byte of the file.
    fn spoil(&self, at: usize) {
        let file = File::options().read(true).write(true).open(self.path());
        let file = file.unwrap();
        let mut byte = [0];
        file.read_exact_at(&mut byte, at as u64).unwrap();
        file.write_all_at(&[!byte[0]], at as u64).unwrap();
    }

    fn newest(&self) -> usize {
        HOLDS[(self.tail.state().holds.turn % 2) as usize]
    }
}

fn broken(read: Result<Cut, Unread>) -> Broken {
    match read {
        Err(Unread::Broken(broken)) => broken,
        other => panic!("{other:?}"),
    }
}

/// Over many segments, and many times round the file: what is read is what is
/// not pushed yet, byte for byte.
#[test]
fn what_the_pool_may_lack_reads_back() {
    for room in [3 * SEGMENT, 3 * SEGMENT + 3 * BLOCK_U64] {
        let mut log = Log::new(room);
        let mut held = 0;
        let mut seen = 0;
        for turn in 0..400 {
            log.write([0, 1, 5, 14, 2, 3][turn % 6]).unwrap();
            // The pool is up to two batches behind, and not the same each time.
            let keep = turn % 3;
            if log.batches.len() - held > keep {
                held = log.batches.len() - keep;
                let to = match log.batches.get(held) {
                    Some(next) => next.at,
                    None => log.end,
                };
                log.tail.pushed(to).unwrap();
            }
            let cut = log.read().unwrap();
            assert_eq!(cut.batches, log.batches[held..], "turn {turn}");
            assert_eq!(cut.end.at, log.end);
            assert_eq!(cut.end.sequence, log.batches.len() as u64);
            assert_eq!(cut.from.sequence, held as u64);
            seen += cut.batches.len();
        }
        assert!(
            seen > 300 && log.end > 20 * room,
            "{seen} up to {}",
            log.end
        );
    }
}

/// A crash can cut off the last of what is written: that batch was not
/// answered yet, and the file says what it held before it.
#[test]
fn a_header_that_is_cut_off_leaves_the_one_before_it() {
    let mut log = Log::new(2 * SEGMENT);
    for _ in 0..3 {
        log.write(2).unwrap();
    }
    log.spoil(log.newest() + 9);
    assert_eq!(log.read().unwrap().batches, log.batches[..2]);
    log.spoil(HOLDS[0] + HOLDS[1] - log.newest() + 9);
    assert_eq!(broken(log.read()), Broken::Torn);
}

#[test]
fn what_does_not_read_back_whole_is_refused_by_name() {
    // The descriptor and the data of the second batch, and the last byte of
    // the third one's descriptor. Each has two blocks.
    for at in [2 * BLOCK + 20, 3 * BLOCK + 7, 5 * BLOCK - 1] {
        let mut log = Log::new(2 * SEGMENT);
        for _ in 0..3 {
            log.write(1).unwrap();
        }
        log.spoil(LOG + at);
        let second = Broken::Batch {
            at: log.batches[1].at,
            sequence: 1,
        };
        let third = Broken::Batch {
            at: log.batches[2].at,
            sequence: 2,
        };
        let expected = if at < 4 * BLOCK { second } else { third };
        assert_eq!(broken(log.read()), expected, "{at}");
    }
}

/// Each batch is whole and has the number that comes next, but one is of
/// another branch of the same log.
#[test]
fn a_batch_of_another_branch_is_refused() {
    let mut log = Log::new(2 * SEGMENT);
    for _ in 0..3 {
        log.write(1).unwrap();
    }
    let mut other = batch(1, 1);
    other[BLOCK..].fill(7);
    let descriptor = Descriptor::decode(&other[..BLOCK]).unwrap();
    let entries = vec![Entry {
        sector: 0,
        sectors: 8,
        kind: EntryKind::Data {
            crc: data_crc(&other[BLOCK..]),
        },
    }];
    let head = Descriptor {
        entries,
        ..descriptor
    };
    other[..BLOCK].copy_from_slice(&head.encode().unwrap());
    let file = File::options().write(true).open(log.path()).unwrap();
    let second = LOG + log.batches[0].bytes.len();
    file.write_all_at(&other, second as u64).unwrap();
    assert_eq!(broken(log.read()), Broken::Others);
}

#[test]
fn it_takes_what_fits_and_not_one_block_more() {
    // Each is a block more than its data: 15, 3 and 2 of the room's 20. That
    // the second one begins a new segment of the log takes nothing of it.
    let mut log = Log::new(20 * BLOCK_U64);
    for blocks in [14, 2, 1] {
        log.write(blocks).unwrap();
    }
    let full = log.read().unwrap();
    let refused = log.write(0).unwrap_err();
    assert_eq!(refused.kind(), io::ErrorKind::StorageFull);
    assert_eq!(log.read().unwrap(), full, "it left something behind");
    // A batch that the pool has in part makes no room.
    log.tail.pushed(log.batches[1].at - 2 * BLOCK_U64).unwrap();
    assert_eq!(log.read().unwrap(), full);
    log.tail.pushed(log.batches[1].at).unwrap();
    log.write(14).unwrap();
    assert_eq!(log.read().unwrap().batches, log.batches[1..]);
}

/// A request that is taken has its room, whatever else is written, and the
/// ring that found none is woken when there is some.
#[test]
fn room_is_kept_for_what_is_taken() {
    let mut log = Log::new(20 * BLOCK_U64);
    let wake = Arc::new(EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK).unwrap());
    let keep = |log: &Log, blocks| log.tail.keep_free(blocks * BLOCK_U64, 0, &wake);
    let clean = |log: &Log, blocks| log.tail.keep_free_for_cleaning(blocks * BLOCK_U64);
    let (first, second) = (keep(&log, 4).unwrap(), keep(&log, 6).unwrap());
    assert!(keep(&log, 1).is_none(), "all of it is kept free");
    log.write(3).unwrap();
    assert!(wake.read().is_err(), "woken for nothing");
    // The first request is written: its batch is what takes the room now.
    drop(first);
    assert_eq!(wake.read().unwrap(), 1);
    assert!(keep(&log, 3).is_none());
    assert!(clean(&log, 0).is_none(), "a ring waits");
    log.tail.pushed(log.end).unwrap();
    assert_eq!(wake.read().unwrap(), 1);
    let third = keep(&log, 4).unwrap();
    assert!(keep(&log, 1).is_none());
    drop((second, third));
    assert_eq!(wake.read().unwrap(), 1);
    // The cleaner has half of it.
    assert!(clean(&log, 11).is_none());
    let cleaning = clean(&log, 10).unwrap();
    assert!(clean(&log, 1).is_none());
    assert!(keep(&log, 1).is_none());
    drop(cleaning);
    // One that never fits does not keep its ring waiting for ever.
    assert!(keep(&log, 11).is_some());
}

/// What a crash left open is done again next to what it had written before.
#[test]
fn a_request_that_is_written_a_second_time_has_room_too() {
    let mut log = Log::new(20 * BLOCK_U64);
    let wake = Arc::new(EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK).unwrap());
    log.write(3).unwrap();
    let mut taken = Vec::new();
    while let Some(kept) = log.tail.keep_free(4 * BLOCK_U64, 0, &wake) {
        taken.push(kept);
    }
    assert_eq!(taken.len(), 2);
    for _ in &taken {
        log.write(3).unwrap();
    }
    let tail = Arc::new(Tail::again(&log.path()).unwrap());
    let again: Vec<_> = taken
        .iter()
        .map(|_| tail.keep_free_again(4 * BLOCK_U64))
        .collect();
    assert!(tail.keep_free(BLOCK_U64, 0, &wake).is_none());
    log.tail = tail;
    for kept in again {
        assert!(log.tail.has_room(4 * BLOCK_U64));
        log.write(3).unwrap();
        drop(kept);
    }
}

/// Protection ends while a ring waits: it goes on, and one that asks the same
/// file later does not wait either.
#[test]
fn a_ring_does_not_wait_for_room_in_a_file_that_is_given_up() {
    let mut log = Log::new(4 * BLOCK_U64);
    let wake = Arc::new(EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK).unwrap());
    log.write(1).unwrap();
    assert!(log.tail.keep_free(2 * BLOCK_U64, 0, &wake).is_none());
    log.tail.let_all_go();
    assert_eq!(wake.read().unwrap(), 1);
    assert!(log.tail.keep_free(2 * BLOCK_U64, 0, &wake).is_some());
}

/// A server that starts after a crash goes on in the next segment, however
/// much of the last one is free.
#[test]
fn a_segment_can_be_left_before_it_is_full() {
    let mut log = Log::new(2 * SEGMENT);
    log.write(1).unwrap();
    log.end = SEGMENT + BLOCK_U64;
    log.write(1).unwrap();
    log.write(1).unwrap();
    assert_eq!(log.batches[1].at, SEGMENT + BLOCK_U64);
    assert_eq!(log.read().unwrap().batches, log.batches);
    log.tail = Arc::new(Tail::again(&log.path()).unwrap());
    log.tail.pushed(log.batches[1].at).unwrap();
    assert_eq!(log.read().unwrap().batches, log.batches[1..]);
}

#[test]
fn the_agreed_number_only_grows_and_never_past_what_is_written() {
    let mut log = Log::new(2 * SEGMENT);
    let agreed = Agreed::open(&log.path()).unwrap();
    for _ in 0..3 {
        log.write(6).unwrap();
    }
    // Two of them fill the first segment but for one block.
    assert_eq!(log.batches[2].at, SEGMENT + BLOCK_U64);
    assert_eq!(log.tail.agreed(), BLOCK_U64, "nothing is agreed yet");
    agreed.to(2);
    assert_eq!(log.tail.agreed(), log.batches[2].at);
    agreed.to(1);
    assert_eq!(log.tail.agreed(), log.batches[2].at, "it went back");
    agreed.to(3);
    assert_eq!(log.tail.agreed(), log.end);
    log.tail.pushed(log.end).unwrap();
    log.write(1).unwrap();
    assert_eq!(log.tail.agreed(), log.batches[3].at);
    agreed.to(9);
    assert_eq!(log.tail.agreed(), log.batches[3].at, "9 were never written");
}

/// The next server goes on with it, also with what was agreed.
#[test]
fn a_server_after_this_one_goes_on_with_it() {
    let mut log = Log::new(2 * SEGMENT);
    for _ in 0..4 {
        log.write(6).unwrap();
    }
    log.tail.pushed(log.batches[1].at).unwrap();
    Agreed::open(&log.path()).unwrap().to(3);
    let before = log.read().unwrap();
    log.tail = Arc::new(Tail::again(&log.path()).unwrap());
    assert_eq!(log.read().unwrap(), before);
    assert_eq!(log.tail.agreed(), log.batches[3].at);
    log.write(1).unwrap();
    assert_eq!(log.read().unwrap().batches, log.batches[1..]);

    log.spoil(0);
    let again = Tail::again(&log.path()).err().unwrap();
    assert!(matches!(again, Unread::Broken(Broken::NotOne)), "{again}");
}

/// Who copies the newest batches for a save reads the file while the pool gets
/// batches and others take their room.
#[test]
fn it_reads_back_whole_while_it_is_written() {
    let mut log = Log::new(6 * BLOCK_U64);
    let path = log.path();
    let done = std::sync::atomic::AtomicBool::new(false);
    std::thread::scope(|scope| {
        let reader = scope.spawn(|| {
            let file = File::open(&path).unwrap();
            let mut read_back = 0;
            while !done.load(Ordering::Acquire) {
                read(&|at, into: &mut [u8]| file.read_exact_at(into, at))?;
                read_back += 1;
            }
            Ok::<u64, Unread>(read_back)
        });
        for _ in 0..20_000 {
            let end = log.tail.end().at;
            if log.write(1).is_err() {
                log.tail.pushed(end).unwrap();
            }
        }
        done.store(true, Ordering::Release);
        let read_back = reader.join().unwrap().expect("every one is whole");
        assert!(read_back > 100, "{read_back}");
    });
}
