//! A save stops the rings and waits for every request that is taken. So one
//! that has to wait for a save is not taken.
use super::*;
use crate::tail::tests::Log;
use crate::tail::{KeptFree, Tail, Writes};

const BATCH: u64 = 2 * 4096;

/// The disk of a strict machine: each write is a batch of two blocks.
struct Strict {
    log: Mutex<Log>,
    tail: Arc<Tail>,
}

impl Strict {
    fn with_room(batches: u64) -> Arc<Self> {
        let log = Log::new(batches * BATCH);
        let tail = Arc::clone(&log.tail);
        let log = Mutex::new(log);
        Arc::new(Self { log, tail })
    }

    fn written(&self) -> u64 {
        self.tail.end().sequence
    }
}

impl Block for Strict {
    type Error = std::io::Error;

    fn size(&self) -> u64 {
        1 << 30
    }

    fn read(&self, _: u64, into: &mut [u8]) -> std::io::Result<()> {
        into.fill(0x5a);
        Ok(())
    }

    fn write(&self, _: u64, _: &[u8]) -> std::io::Result<()> {
        self.log.lock().unwrap().write(1)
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

    fn keep_room(&self, writes: Writes, ring: usize, wake: &Arc<EventFd>) -> Option<KeptFree> {
        let bytes = writes.bytes.div_ceil(4096) * BATCH;
        self.tail.keep_free(bytes, ring, wake)
    }
}

/// Three writes where two have room, one after the other.
fn full() -> (Arc<Strict>, Ring) {
    let disk = Strict::with_room(3);
    let ring = ring(Arc::clone(&disk), watcher());
    for request in 0..3 {
        ring.change(request, OUT, 8);
    }
    ring.submit(3);
    ring.until_answered(2, Duration::from_secs(5));
    std::thread::sleep(Duration::from_millis(100));
    assert_eq!((ring.answered(), ring.status(2)), (2, 0xff));
    assert_eq!(disk.written(), 2);
    (disk, ring)
}

#[test]
fn a_ring_stops_for_a_save_while_a_request_in_it_waits_for_that_save() {
    let (disk, ring) = full();
    let (based, base) = channel();
    let (frontend, memory) = (ring.frontend, ring.memory);
    let stopping = std::thread::spawn(move || {
        let _ = based.send(frontend.get_vring_base(0));
        frontend
    });
    let base = base.recv_timeout(Duration::from_secs(5));
    let base = base.expect("the ring stops without the save").unwrap();
    assert_eq!(base, 2, "the third one is still in the ring");
    assert_eq!(memory.read_obj::<u16>(GuestAddress(USED + 2)).unwrap(), 2);
    assert_eq!(disk.written(), 2);
    drop(stopping.join().unwrap());
    ring.serving.join().unwrap().unwrap();
}

#[test]
fn a_request_that_waits_for_room_goes_on_without_a_word_of_the_machine() {
    let (disk, ring) = full();
    let end = disk.log.lock().unwrap().end;
    disk.tail.pushed(end).unwrap();
    ring.until_answered(3, Duration::from_secs(5));
    assert_eq!((ring.status(2), disk.written()), (0, 3));
    drop(ring.frontend);
    ring.serving.join().unwrap().unwrap();
}
