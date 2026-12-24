//! Disks of a strict machine: nothing of them goes to the pool before a save of
//! the machine that has it is agreed.

use super::kept::{HERE, SIZE, Server, opened_by};
use super::*;

use virtax_storage::engine::{DiskError, SegmentHeader, SegmentKind, Strict};
use virtax_storage::tail::{self, Agreed, Cut, Writes};
use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

const ROOM: u64 = 16 * MIB;

fn volume() -> VolumeName {
    VolumeName::from("v")
}

fn file(place: &Place) -> std::path::PathBuf {
    virtax_storage::kept_disk(&place.dir.path().join("kept"), "v").join(tail::NAME)
}

fn cut(place: &Place) -> Cut {
    cut_in(&file(place))
}

fn cut_in(file: &Path) -> Cut {
    let file = std::fs::File::open(file).expect("the newest batches");
    let read = |at, into: &mut [u8]| std::os::unix::fs::FileExt::read_exact_at(&file, into, at);
    tail::read(&read).expect("a cut")
}

/// The machine is strict: the pool lacks no more than there is room for.
fn begins(server: &Server) -> tail::Point {
    begins_with(server, ROOM)
}

fn begins_with(server: &Server, room: u64) -> tail::Point {
    let began = Instant::now();
    loop {
        match server.engine.begin_strict(&volume(), room).expect("strict") {
            Some(strict) => return strict.end,
            None => assert!(began.elapsed() < Duration::from_secs(20)),
        }
        thread::sleep(Duration::from_millis(5));
    }
}

/// A save with all that is written is agreed.
fn agrees(place: &Place) -> u64 {
    let end = cut(place).end;
    Agreed::open(&file(place))
        .expect("the word")
        .to(end.sequence);
    end.at
}

fn pushed_to(server: &Server, end: u64) {
    let began = Instant::now();
    while stats(&server.engine, "v-0").pushed < end {
        let stats = stats(&server.engine, "v-0");
        assert!(
            began.elapsed() < Duration::from_secs(20),
            "{end}: {stats:?}"
        );
        thread::sleep(Duration::from_millis(1));
    }
}

/// Small writes, zeroes and some that go over a segment's end.
fn some(model: &mut Model, disk: &Disk, seed: u64) {
    for index in 0..12 {
        let at = (seed * 7 + index * 5) % 60 * MIB / 4;
        match index % 6 {
            5 => model.zero(disk, at, 64 << 10),
            _ => model.write(disk, at, &pattern(seed + index, 4096 << (index % 6))),
        }
    }
}

#[test]
fn the_pool_gets_nothing_before_a_save_with_it_is_agreed() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume()).expect("a volume warms");
    some(&mut model, &disk, 1);
    let end = begins(&first);
    let mut before = place.pool_snapshot();
    let mut agreed = end.at;
    for round in 0..8 {
        some(&mut model, &disk, 100 * round);
        let held = cut(&place);
        assert_eq!(held.end.at, stats(&first.engine, "v-0").end, "{round}");
        assert!(held.end.at > agreed);
        // Longer than the push ever waits before it looks again.
        if round < 2 {
            thread::sleep(Duration::from_millis(1100));
            assert!(
                stats(&first.engine, "v-0").pushed <= agreed,
                "round {round}"
            );
            let now = place.pool_snapshot();
            assert!(round == 0 || now == before, "round {round}: it is written");
        }
        agreed = agrees(&place);
        pushed_to(&first, agreed);
        assert_eq!(stats(&first.engine, "v-0").pushed, agreed);
        assert!(cut(&place).batches.is_empty());
        before = place.pool_snapshot();
    }
    // The stop does not wait for a save, and says that the pool lacks some.
    some(&mut model, &disk, 9);
    let began = Instant::now();
    assert!(!first.engine.push_then_stop(Duration::from_secs(20)));
    assert!(
        began.elapsed() < Duration::from_secs(10),
        "{:?}",
        began.elapsed()
    );
    let left = cut(&place);
    assert_eq!(left.batches.len(), 12);
    drop(disk);
    drop(first);

    // It is strict for the next server too, in the same Linux or the next.
    for (now, crashed) in [("a", None), ("b", Some("a"))] {
        let next = Server::boots(&place, now, crashed);
        let disk = next.engine.warm(&volume()).expect("opened again");
        assert_eq!(cut(&place).batches[..12], left.batches);
        model.check(&disk);
        some(&mut model, &disk, 10);
        if crashed.is_some() {
            next.keep.worker_is_back().expect("a worker");
            assert!(next.engine.agree(&volume()).expect("its word"));
        }
        thread::sleep(Duration::from_millis(1100));
        assert!(stats(&next.engine, "v-0").pushed <= agreed);
        if crashed.is_some() {
            pushed_to(&next, agrees(&place));
            next.engine
                .end_strict(&volume())
                .expect("not strict any more");
            some(&mut model, &disk, 11);
            settle(&next.engine);
            assert!(!file(&place).exists());
            // All of it is in the pool.
            let elsewhere = place.worker("worker-1");
            opened_by(&place, Some("worker-1"));
            model.check(&elsewhere.warm(&volume()).expect("opened elsewhere"));
            assert!(elsewhere.stop());
            opened_by(&place, Some(HERE));
        }
        drop(disk);
        next.ends();
    }
}

/// One thread takes the writes of others into its batch and then waits for
/// room, without the log. Each of them goes into the log once: one that its own
/// thread writes too would be written again later, over what came after it.
#[test]
fn a_write_that_waits_with_others_is_written_once() {
    // All of them in one batch take less than half of the room: more at once is
    // refused, and rings never have it.
    const WRITERS: u64 = 7;
    const EACH: usize = 256 << 10;
    const ROUNDS: u64 = 10;
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    server.engine.hold_cleaning(true);
    begins_with(&server, 4 * MIB);
    // Each batch stays in the file until a save with it is agreed.
    let mut batches = std::collections::BTreeMap::new();
    let mut agrees = || {
        let now = cut(&place);
        for batch in now.batches {
            batches.insert(batch.sequence, batch.bytes.len() - 4096);
        }
        let agreed = Agreed::open(&file(&place)).expect("the file");
        agreed.to(now.end.sequence);
    };
    let place_of = |writer: u64| 3 * MIB + writer * EACH as u64;
    for round in 0..ROUNDS {
        // Then there is room for three of the writers.
        for at in 0..3 {
            model.write(&disk, at * MIB, &pattern(round + at, MIB as usize));
        }
        let start = std::sync::Barrier::new(WRITERS as usize);
        let in_time = thread::scope(|scope| {
            let (disk, start) = (&disk, &start);
            let writers: Vec<_> = (0..WRITERS)
                .map(|writer| {
                    scope.spawn(move || {
                        start.wait();
                        for turn in [100, 200] {
                            let bytes = pattern(turn + round + writer, EACH);
                            disk.write(place_of(writer), &bytes).expect("a write");
                        }
                    })
                })
                .collect();
            thread::sleep(Duration::from_millis(50));
            let began = Instant::now();
            let done = || writers.iter().all(|writer| writer.is_finished());
            while !done() && began.elapsed() < Duration::from_secs(60) {
                agrees();
                thread::sleep(Duration::from_millis(1));
            }
            let in_time = done();
            if !in_time {
                server.engine.end_strict(&volume()).expect("it ends");
            }
            in_time
        });
        assert!(in_time, "it stood though saves were agreed");
        agrees();
        for writer in 0..WRITERS {
            model.wrote(place_of(writer), &pattern(200 + round + writer, EACH));
        }
        model.check(&disk);
    }
    let written: usize = batches.values().sum();
    let once = 3 * MIB as usize + 2 * WRITERS as usize * EACH;
    assert_eq!(written, ROUNDS as usize * once);
}

/// A write that finds no room waits for the next save, and the cleaner never
/// takes the last of it.
#[test]
fn a_machine_that_writes_more_than_there_is_room_for_waits_for_a_save() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    // Less than virtax lets the pool lack before it slows a write.
    const FEW: u64 = 4 * MIB;
    begins_with(&server, FEW);
    let written = AtomicU64::new(0);
    let done = AtomicBool::new(false);
    let mut stood_at = 0;
    let in_time = thread::scope(|scope| {
        let writer = scope.spawn(|| {
            // The same places over and over: most of the log is soon to be
            // cleaned, into the same room.
            for round in 0..80 {
                model.write(&disk, round % 4 * MIB, &pattern(round, MIB as usize));
                written.store(round + 1, Ordering::Release);
            }
            done.store(true, Ordering::Release);
        });
        // No save: it stands. Nothing is asserted in here, as it would then
        // stand for ever.
        let (first, mut since) = (Instant::now(), Instant::now());
        let begins = |at: u64| at == 0 && first.elapsed() < Duration::from_secs(20);
        while begins(stood_at) || since.elapsed() < Duration::from_millis(700) {
            thread::sleep(Duration::from_millis(5));
            let now = written.load(Ordering::Acquire);
            if std::mem::replace(&mut stood_at, now) != now {
                since = Instant::now();
            }
        }
        let began = Instant::now();
        while !writer.is_finished() && began.elapsed() < Duration::from_secs(60) {
            agrees(&place);
            thread::sleep(Duration::from_millis(1));
        }
        let in_time = done.load(Ordering::Acquire);
        if !in_time {
            server.engine.end_strict(&volume()).expect("it ends");
        }
        in_time
    });
    assert!((1..4).contains(&stood_at), "it stood after {stood_at}");
    assert!(in_time, "it stood though saves were agreed");
    agrees(&place);
    model.check(&disk);
    // One that never fits is refused, not kept waiting.
    let huge = vec![1; (FEW + MIB) as usize];
    assert!(disk.write(0, &huge).is_err());
    drop(disk);
    server.ends();
}

/// What is kept free for a request is never less than its batches take, for the
/// smallest one and for the largest that a ring gives.
#[test]
fn a_request_takes_no_more_than_the_room_that_was_kept_for_it() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    begins_with(&server, 80 * MIB);
    let wake = Arc::new(EventFd::new(0).expect("an eventfd"));
    for bytes in [512, 4096, 4608, MIB - 512, 4 * MIB, 4 * MIB + 512, 32 * MIB] {
        let writes = Writes { bytes, zeroes: 0 };
        let room = disk.keep_room(writes, 0, &wake).expect("room for it");
        let before = cut(&place).end;
        model.write(&disk, 0, &pattern(bytes, bytes as usize));
        let took = cut(&place).end.bytes - before.bytes;
        assert!(took >= bytes && took <= room.bytes(), "{bytes}: {took}");
        drop(room);
        pushed_to(&server, agrees(&place));
    }
    let writes = Writes {
        bytes: 0,
        zeroes: 16,
    };
    let room = disk.keep_room(writes, 0, &wake).expect("room for it");
    let before = cut(&place).end;
    for range in 0..16 {
        model.zero(&disk, range * MIB, 512 << (range % 8));
    }
    let took = cut(&place).end.bytes - before.bytes;
    assert!(took > 0 && took <= room.bytes(), "{took}");
    drop(room);
    model.check(&disk);
    drop(disk);
    server.ends();
}

/// Rings that ask for the room first fill all of it, and none of their writes
/// stands: no save is agreed here before each of them is done.
#[test]
fn a_write_that_has_its_room_does_not_wait_for_a_save() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    begins_with(&server, 4 * MIB);
    let wakes: Vec<_> = (0..4)
        .map(|_| Arc::new(EventFd::new(EFD_NONBLOCK).expect("an eventfd")))
        .collect();
    for round in 0..4 {
        let written = AtomicU64::new(0);
        let in_time = thread::scope(|scope| {
            let rings: Vec<_> = wakes
                .iter()
                .enumerate()
                .map(|(ring, wake)| {
                    let (disk, written) = (&disk, &written);
                    scope.spawn(move || {
                        for turn in 0.. {
                            let bytes = 4096 << ((turn + ring) % 7);
                            let writes = Writes { bytes, zeroes: 0 };
                            let Some(room) = disk.keep_room(writes, ring, wake) else {
                                return Ok(());
                            };
                            let at = (ring as u64 * 8 + turn as u64 % 8) * MIB;
                            disk.write(at, &pattern(at, bytes as usize))?;
                            written.fetch_add(bytes, Ordering::Relaxed);
                            drop(room);
                        }
                        Ok::<_, DiskError>(())
                    })
                })
                .collect();
            let began = Instant::now();
            while !rings.iter().all(|ring| ring.is_finished()) {
                if began.elapsed() > Duration::from_secs(20) {
                    server.engine.end_strict(&volume()).expect("it ends");
                    return false;
                }
                thread::sleep(Duration::from_millis(1));
            }
            rings.into_iter().all(|ring| ring.join().unwrap().is_ok())
        });
        assert!(in_time, "round {round}: a write stood, or failed");
        let written = written.load(Ordering::Relaxed);
        assert!(written > MIB, "round {round}: {written}");
        pushed_to(&server, agrees(&place));
        // Each that found no room is told that there is some.
        for wake in &wakes {
            assert!(wake.read().is_ok(), "round {round}");
        }
    }
    // Protection ends while a ring waits.
    let writes = Writes {
        bytes: MIB,
        zeroes: 0,
    };
    let mut taken = Vec::new();
    while let Some(room) = disk.keep_room(writes, 0, &wakes[0]) {
        taken.push(room);
    }
    server.engine.end_strict(&volume()).expect("it ends");
    assert!(wakes[0].read().is_ok(), "it is left waiting");
    let room = disk.keep_room(writes, 0, &wakes[0]);
    assert_eq!(room.map(|room| room.bytes()), Some(0));
    drop(taken);
    drop(disk);
    server.ends();
}

/// What the cleaner writes takes room too, and only up to half of it: the rest
/// is for the machine.
#[test]
fn the_cleaner_leaves_room_for_the_machine() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    // Segments that are half garbage once the later ones are written.
    for at in 0..32 {
        model.write(&disk, at * MIB, &pattern(at, MIB as usize));
    }
    // What the pool lacks as it begins stays in the room until a save.
    settle(&server.engine);
    begins_with(&server, 8 * MIB);
    for at in 0..3 {
        model.write(&disk, (2 * at + 1) * MIB, &pattern(40 + at, MIB as usize));
    }
    let held = || {
        let cut = cut(&place);
        cut.end.bytes - cut.from.bytes
    };
    let before = held();
    let mut most = before;
    let began = Instant::now();
    let cleans = || stats(&server.engine, "v-0").copied > 0;
    while began.elapsed() < Duration::from_secs(2)
        || (!cleans() && began.elapsed() < Duration::from_secs(20))
    {
        most = most.max(held());
        thread::sleep(Duration::from_millis(10));
    }
    assert!(cleans(), "nothing is cleaned");
    // And the step that it was in.
    assert!(most <= before.max(4 * MIB) + MIB / 2, "{before} {most}");
    model.check(&disk);
    drop(disk);
    server.ends();
}

#[test]
fn a_disk_is_not_frozen_or_moved_or_made_larger_while_its_machine_is_strict() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let mut model = Model::new(SIZE);
    let server = Server::boots(&place, "a", None);
    let engine = &server.engine;
    let disk = engine.warm(&volume()).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    begins(&server);
    let named = |refused: Result<(), EngineError>, what: &str| match refused {
        Err(error @ EngineError::Strict { .. }) => {
            assert!(error.to_string().contains(what), "{error}");
        }
        other => panic!("{what}: {other:?}"),
    };
    let within = Duration::from_secs(1);
    named(engine.freeze(&volume(), LayerName::from("v-1")), "frozen");
    named(engine.release(&volume(), within).map(|_| ()), "a move");
    named(engine.grow(&volume(), 2 * SIZE).map(|_| ()), "larger");
    named(engine.drop_volume(&volume()), "let go");
    model.write(&disk, 4096, &pattern(2, 4096));
    model.check(&disk);

    engine.end_strict(&volume()).expect("it ends");
    engine
        .freeze(&volume(), LayerName::from("v-1"))
        .expect("a snapshot");
    model.write(&disk, 8192, &pattern(3, 4096));
    begins(&server);
    // The machine is removed: nothing is left to be strict about.
    drop(disk);
    engine
        .drop_volume_for(&volume(), DropFor::Removal)
        .expect("removed");
    assert!(!file(&place).exists());
    server.ends();
}

/// What is left of a time when the machine was strict here says nothing about
/// a layer that came after it.
#[test]
fn a_file_of_another_layer_makes_no_machine_strict() {
    let place = Place::small();
    opened_by(&place, Some(HERE));
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("a volume warms");
    disk.write(0, &pattern(1, 4096)).expect("a write");
    begins(&server);
    drop(disk);
    assert!(server.engine.stop());
    drop(server);

    place.record.put("v", SIZE, &[], Some("v-1"), Some(HERE));
    let server = Server::boots(&place, "a", None);
    let disk = server.engine.warm(&volume()).expect("opened again");
    disk.write(0, &pattern(2, 4096)).expect("a write");
    settle(&server.engine);
    assert!(!file(&place).exists());
    drop(disk);
    server.ends();
}

/// A strict machine on server `HERE`, that runs until it is told to be gone.
struct Machine {
    place: Place,
    model: Model,
    server: Server,
}

/// A save of the machine: what it reads on its disk, and the file with the
/// batches that the pool may lack.
struct Save {
    bytes: Vec<u8>,
    file: std::path::PathBuf,
}

impl Machine {
    fn begins() -> Self {
        let place = Place::small();
        opened_by(&place, Some(HERE));
        let mut model = Model::new(SIZE);
        let server = Server::boots(&place, "a", None);
        let disk = server.engine.warm(&volume()).expect("a volume warms");
        some(&mut model, &disk, 1);
        begins(&server);
        agrees(&place);
        Self {
            place,
            model,
            server,
        }
    }

    fn writes(&mut self, seed: u64) {
        let disk = self.server.engine.disk(&volume()).expect("it is open");
        some(&mut self.model, &disk, seed);
    }

    fn saves(&self, name: &str) -> Save {
        let to = self.place.dir.path().join(name);
        std::fs::copy(file(&self.place), &to).expect("a copy of the newest batches");
        Save {
            bytes: self.model.bytes.clone(),
            file: to,
        }
    }

    fn gone(self) -> Place {
        dies(&self.place, self.server);
        self.place
    }
}

/// `server` is gone from one moment to the next: the pool has nothing that its
/// stop writes there.
pub(super) fn dies(place: &Place, server: Server) {
    let pool = place.pool_snapshot();
    assert!(server.engine.stop());
    restore(place, &pool);
}

/// The storage server of a neighbour, whose folder for kept things is its own.
fn neighbour(place: &Place, name: &str) -> Server {
    Server::boots_as(place, name, "a", None)
}

fn is_as_saved(server: &Server, save: &Save) {
    let disk = server.engine.disk(&volume()).expect("it is open");
    let model = Model {
        bytes: save.bytes.clone(),
    };
    model.check(&disk);
}

fn refused(put: Result<Option<Strict>, EngineError>) -> NotPut {
    match put {
        Err(EngineError::NotPut { why, .. }) => why,
        other => panic!("{other:?}"),
    }
}

/// The pool lacks what the machine wrote since the last agreed save, or has a
/// part of it: the neighbour's disk is as the save says, not a write more.
#[test]
fn a_neighbour_puts_the_disk_to_the_save() {
    for pushed in [false, true] {
        let mut machine = Machine::begins();
        for round in 0..3 {
            machine.writes(10 * round);
        }
        let save = machine.saves("save");
        if pushed {
            // It was agreed, and the owner has pushed it, before it died.
            pushed_to(&machine.server, agrees(&machine.place));
        }
        machine.writes(77);
        let place = machine.gone();
        opened_by(&place, Some("worker-1"));
        let next = neighbour(&place, "worker-1");
        next.engine
            .put_to_save(&volume(), &save.file, 2, ROOM)
            .expect("put");
        is_as_saved(&next, &save);

        // It goes on from there, strict from the first write on.
        let mut model = Model {
            bytes: save.bytes.clone(),
        };
        let disk = next.engine.disk(&volume()).expect("it is open");
        let before = place.pool_snapshot();
        some(&mut model, &disk, 5);
        thread::sleep(Duration::from_millis(1100));
        assert!(place.pool_snapshot() == before, "it is in the pool already");
        next.engine
            .end_strict(&volume())
            .expect("not strict any more");
        settle(&next.engine);
        drop(disk);
        next.ends();
        let elsewhere = place.worker("worker-2");
        opened_by(&place, Some("worker-2"));
        model.check(&elsewhere.warm(&volume()).expect("opened elsewhere"));
        assert!(elsewhere.stop());
    }
}

/// Takes `left` writes, and no more: a server that dies in the middle.
struct Dies {
    pool: Arc<dyn PoolIo>,
    left: AtomicU64,
}

impl Dies {
    /// How much of `data` is written: the last write is torn in the middle.
    fn writes<'a>(&self, data: &'a [u8]) -> (&'a [u8], Result<(), PoolFailure>) {
        let gone = Err(PoolFailure("the server is gone".to_owned()));
        let one_less = |left: u64| left.checked_sub(1);
        match self
            .left
            .try_update(Ordering::AcqRel, Ordering::Acquire, one_less)
        {
            Err(_) => (&[], gone),
            Ok(1) => (&data[..data.len() / 8192 * 4096], gone),
            Ok(_) => (data, Ok(())),
        }
    }
}

impl Through for Dies {
    fn inner(&self) -> &dyn PoolIo {
        self.pool.as_ref()
    }

    fn write(&self, at: u64, data: &[u8]) -> Result<(), PoolFailure> {
        let (written, then) = self.writes(data);
        if !written.is_empty() {
            self.pool.write(at, written)?;
        }
        then
    }

    fn write_then(&self, at: u64, data: Arc<[u8]>, done: WriteDone) {
        done(Through::write(self, at, &data));
    }
}

through!(Dies);

/// A new owner that dies at any point of it leaves a disk that nothing opens
/// before another, or itself, has put it to the same state.
#[test]
fn the_next_owner_takes_the_same_state_after_a_stop_in_the_middle() {
    let mut machine = Machine::begins();
    for round in 0..16 {
        machine.writes(10 * round);
    }
    let save = machine.saves("save");
    machine.writes(77);
    let place = machine.gone();
    let (mut stops, mut almost) = (0, 0);
    for epoch in 2.. {
        // Each owner is another server than the one before it.
        let node = ["worker-1", "worker-2"][epoch as usize % 2];
        opened_by(&place, Some(node));
        let pool = Arc::new(Dies {
            pool: place.base(),
            left: AtomicU64::new(epoch - 1),
        });
        let next = Server::boots_on(&place, node, "a", None, pool);
        let put = next.engine.put_to_save(&volume(), &save.file, epoch, ROOM);
        if put.is_ok() {
            is_as_saved(&next, &save);
            next.engine
                .put_to_save(&volume(), &save.file, epoch, ROOM)
                .expect("again");
            is_as_saved(&next, &save);
            next.ends();
            break;
        }
        assert!(matches!(put, Err(EngineError::Pool(_))), "{put:?}");
        match next.engine.warm(&volume()) {
            Err(EngineError::HalfPut { .. }) => {}
            // It was done, but for the segment of its own. It is a strict
            // machine's disk already.
            Ok(_) => {
                is_as_saved(&next, &save);
                let kept = place.dir.path().join(format!("kept-{node}"));
                let file = virtax_storage::kept_disk(&kept, "v").join(tail::NAME);
                assert_eq!(cut_in(&file).end.sequence, cut_in(&save.file).end.sequence);
                almost += 1;
            }
            Err(other) => panic!("{other}"),
        }
        stops += 1;
        next.ends();
    }
    assert!(stops >= 5 && almost > 0, "{stops} {almost}");
}

/// The cluster has the disk with the server that took its machine: this one
/// lets go of it though it is strict and a write waits for a save, and leaves
/// neither the pool changed nor the memory for its newest batches taken.
#[test]
fn a_strict_disk_that_another_worker_has_is_let_go() {
    for drop_it in [true, false] {
        let place = Place::small();
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume()).expect("a volume warms");
        begins(&first);
        thread::scope(|scope| {
            let writer = scope.spawn(|| {
                let write = |at| disk.write(at, &pattern(at, 64 << 10));
                (0..)
                    .map(|n| n % 64 * MIB / 4)
                    .find_map(|at| write(at).err())
            });
            let mut end = 0;
            loop {
                thread::sleep(Duration::from_millis(500));
                let now = stats(&first.engine, "v-0").end;
                match now == end {
                    true => break,
                    false => end = now,
                }
            }
            assert!(!writer.is_finished(), "it waits for a save");
            opened_by(&place, Some("worker-1"));
            let before = place.pool_snapshot();
            let let_go = match drop_it {
                true => first.engine.drop_volume(&volume()),
                false => first
                    .engine
                    .give_up_elsewhere(&volume(), Duration::from_secs(20)),
            };
            if let_go.is_err() {
                first.engine.end_strict(&volume()).expect("the writer ends");
                disk.hold();
                disk.end_waiting();
            }
            let_go.expect("let go");
            assert!(writer.join().expect("the writer").is_some());
            thread::sleep(Duration::from_millis(1100));
            assert!(place.pool_snapshot() == before, "the pool is written");
        });
        assert!(!file(&place).exists(), "dropped: {drop_it}");
    }
}

/// What the servers share: the pool, and to whom the cluster granted which of
/// its segments.
pub(super) struct Shared(Vec<u8>, Vec<Segment>);

impl Shared {
    pub(super) fn of(place: &Place) -> Self {
        let segments = place.record.state.lock().expect("record").segments.clone();
        Self(place.pool_snapshot(), segments)
    }

    pub(super) fn back(&self, place: &Place) {
        restore(place, &self.0);
        place.record.state.lock().expect("record").segments = self.1.clone();
    }
}

/// Takes the first `left` blocks of what is written, and no more.
struct Takes {
    pool: Arc<dyn PoolIo>,
    left: AtomicU64,
}

impl Through for Takes {
    fn inner(&self) -> &dyn PoolIo {
        self.pool.as_ref()
    }

    fn write(&self, at: u64, data: &[u8]) -> Result<(), PoolFailure> {
        let blocks = data.len() as u64 / 4096;
        let less = |left: u64| left.saturating_sub(blocks);
        let left = self.left.update(Ordering::AcqRel, Ordering::Acquire, less);
        if left > 0 {
            let written = left.min(blocks) as usize * 4096;
            self.pool.write(at, &data[..written])?;
        }
        match left < blocks {
            true => Err(PoolFailure("the server is gone".to_owned())),
            false => Ok(()),
        }
    }

    fn write_then(&self, at: u64, data: Arc<[u8]>, done: WriteDone) {
        done(Through::write(self, at, &data));
    }
}

through!(Takes);

/// The first new owner stops after each number of batches, and in the middle of
/// each. The second is another server, that knows nothing of it: with the same
/// state it ends what was begun. With one that the pool goes on behind, or on
/// another branch than, it is refused and nothing changes. While the pool has
/// nothing against another state, that one is taken whole: only the vote keeps
/// it out.
#[test]
fn the_second_new_owner_ends_what_the_first_one_began() {
    const EACH: u64 = 2;
    let mut machine = Machine::begins();
    pushed_to(&machine.server, agrees(&machine.place));
    let more = |machine: &mut Machine, seeds: std::ops::Range<u64>| {
        let disk = machine.server.engine.disk(&volume()).expect("it is open");
        for seed in seeds {
            let bytes = pattern(seed, 4096 * seed as usize);
            machine.model.write(&disk, seed << 16, &bytes);
        }
    };
    more(&mut machine, 1..1 + EACH);
    let older = machine.saves("older");
    more(&mut machine, 1 + EACH..1 + 2 * EACH);
    let chosen = machine.saves("chosen");
    let batches = cut_in(&chosen.file).batches;
    assert_eq!(batches.len() as u64, 2 * EACH);
    let place = machine.gone();
    let died = Shared::of(&place);

    // Another branch: one went on from the older save.
    opened_by(&place, Some("aside"));
    let aside = neighbour(&place, "aside");
    let strict = aside.engine.put_to_save(&volume(), &older.file, 2, ROOM);
    let strict = strict.expect("put").expect("the pool lacks nothing");
    let mut model = Model {
        bytes: older.bytes.clone(),
    };
    let disk = aside.engine.disk(&volume()).expect("it is open");
    model.write(&disk, 0, &pattern(8, 4096));
    let other = Save {
        bytes: model.bytes,
        file: place.dir.path().join("other"),
    };
    std::fs::copy(&strict.file, &other.file).expect("a save");
    drop(disk);
    dies(&place, aside);

    let blocks = |count: u64| -> u64 {
        let of = batches.iter().take(count as usize);
        of.map(|batch| batch.bytes.len() as u64 / 4096).sum()
    };
    for (count, torn) in (0..=2 * EACH).flat_map(|count| [(count, 0), (count, 1)]) {
        let when = format!("after {count} batches and {torn} blocks");
        died.back(&place);
        let first = format!("first-{count}-{torn}");
        opened_by(&place, Some(&first));
        let pool = Arc::new(Takes {
            pool: place.base(),
            left: AtomicU64::new(blocks(count) + torn),
        });
        let first = Server::boots_on(&place, &first, "a", None, pool);
        match first.engine.put_to_save(&volume(), &chosen.file, 2, ROOM) {
            Err(EngineError::Pool(_)) => {}
            // The last block is the segment for what comes next.
            Ok(_) if count == 2 * EACH && torn == 1 => {}
            put => panic!("{when}: {put:?}"),
        }
        dies(&place, first);
        let left = Shared::of(&place);
        let second = |save: &Save, name: &str| {
            left.back(&place);
            let node = format!("{name}-{count}-{torn}");
            opened_by(&place, Some(&node));
            let second = neighbour(&place, &node);
            let put = second.engine.put_to_save(&volume(), &save.file, 3, ROOM);
            let why = match put {
                Ok(_) => {
                    is_as_saved(&second, save);
                    None
                }
                put => {
                    let why = refused(put);
                    assert!(place.pool_snapshot() == left.0, "{when}: {why}: it wrote");
                    Some(why)
                }
            };
            dies(&place, second);
            why
        };
        assert_eq!(second(&chosen, "same"), None, "{when}");
        let why = second(&older, "older");
        match (count, torn) < (EACH, 1) {
            true => assert_eq!(why, None, "{when}"),
            false => assert!(matches!(why, Some(NotPut::Newer { .. })), "{when}: {why:?}"),
        }
        let why = second(&other, "other");
        match count.cmp(&EACH) {
            std::cmp::Ordering::Less => {
                assert!(matches!(why, Some(NotPut::Lacks { .. })), "{when}: {why:?}");
            }
            std::cmp::Ordering::Equal => assert_eq!(why, None, "{when}"),
            std::cmp::Ordering::Greater => {
                assert!(
                    matches!(why, Some(NotPut::OtherEnd { .. })),
                    "{when}: {why:?}"
                );
            }
        }
    }
}

/// Refused by name, with nothing changed.
#[test]
fn a_save_and_a_pool_that_do_not_belong_together_are_refused() {
    let mut machine = Machine::begins();
    machine.writes(1);
    let old = machine.saves("old");
    machine.writes(2);
    let save = machine.saves("save");
    let before = machine.place.pool_snapshot();
    pushed_to(&machine.server, agrees(&machine.place));
    machine.writes(3);
    let later = machine.saves("later");
    let place = machine.gone();
    opened_by(&place, Some("worker-1"));
    let kept = virtax_storage::kept_disk(&place.dir.path().join("kept-worker-1"), "v");
    let of = |from: &Path, epoch| {
        let next = neighbour(&place, "worker-1");
        let pool = place.pool_snapshot();
        let word = std::fs::read(kept.join("put")).ok();
        let why = refused(next.engine.put_to_save(&volume(), from, epoch, ROOM));
        assert!(place.pool_snapshot() == pool, "{why}: it wrote");
        assert_eq!(std::fs::read(kept.join("put")).ok(), word, "{why}");
        next.ends();
        why
    };
    // A save from before what the pool has: answers can have left since.
    let why = of(&old.file, 2);
    assert!(matches!(why, NotPut::Newer { .. }), "{why}");
    let torn = place.dir.path().join("torn");
    let mut bytes = std::fs::read(&save.file).expect("the save");
    let last = (cut_in(&save.file).end.bytes - 1) % ROOM;
    bytes[tail::LOG + last as usize] ^= 1;
    std::fs::write(&torn, bytes).expect("a torn one");
    let why = of(&torn, 2);
    assert!(
        matches!(why, NotPut::Unread(tail::Broken::Batch { .. })),
        "{why}"
    );
    // The save has only what the pool lacked then.
    let after = place.pool_snapshot();
    restore(&place, &before);
    let why = of(&later.file, 2);
    assert!(matches!(why, NotPut::Lacks { .. }), "{why}");
    restore(&place, &after);

    let next = neighbour(&place, "worker-1");
    next.engine
        .put_to_save(&volume(), &save.file, 4, ROOM)
        .expect("put");
    next.ends();
    // One owner takes one state, and no owner comes back after the next.
    let why = of(&later.file, 4);
    assert!(matches!(why, NotPut::OtherState { epoch: 4, .. }), "{why}");
    let why = of(&save.file, 3);
    assert!(matches!(why, NotPut::Older { last: 4, .. }), "{why}");

    // It writes on, and the pool gets that: another branch than the one that
    // the owner before it saved last.
    let next = neighbour(&place, "worker-1");
    let disk = next.engine.warm(&volume()).expect("opened again");
    disk.write(0, &pattern(8, 4096)).expect("a write");
    next.engine.end_strict(&volume()).expect("the pool gets it");
    settle(&next.engine);
    drop(disk);
    next.ends();
    let why = of(&later.file, 5);
    assert!(matches!(why, NotPut::OtherBatch { .. }), "{why}");

    place
        .record
        .put("v", SIZE, &["v-0"], Some("v-1"), Some("worker-1"));
    let why = of(&later.file, 6);
    assert!(matches!(why, NotPut::OtherLayer { .. }), "{why}");
}

fn restore(place: &Place, bytes: &[u8]) {
    let now = place.pool_snapshot();
    for (index, (now, then)) in now.chunks(1 << 20).zip(bytes.chunks(1 << 20)).enumerate() {
        if now != then {
            place.pool_write((index as u64) << 20, then);
        }
    }
}

/// The owner had taken a segment for what came next, and written nothing
/// there: it is no part of the log, and the log has no hole.
#[test]
fn a_segment_that_was_only_begun_is_left_out() {
    let mut machine = Machine::begins();
    machine.writes(1);
    pushed_to(&machine.server, agrees(&machine.place));
    let save = machine.saves("save");
    let end = cut(&machine.place).end.at;
    let place = machine.gone();
    let layer = AnyLayer::Disk(LayerName::from("v-0"));
    let next = place.record.view(HERE).segment(layer).expect("a segment");
    let header = SegmentHeader {
        kind: SegmentKind::Log,
        ordinal: (end / place.segment) as u32 + 1,
        segment: place.segment,
        at: next.at,
        layer: "v-0".to_owned(),
        node: HERE.to_owned(),
    };
    place.pool_write(next.at, &header.encode().expect("a header"));
    let begun = || {
        let block = &place.pool_snapshot()[next.at as usize..][..4096];
        SegmentHeader::decode(block).is_ok_and(|header| header.node == HERE)
    };
    assert!(begun());

    let mut model = Model {
        bytes: save.bytes.clone(),
    };
    let mut save = save;
    for (epoch, node) in [(2, "worker-1"), (3, "worker-2")] {
        opened_by(&place, Some(node));
        let server = neighbour(&place, node);
        let strict = server
            .engine
            .put_to_save(&volume(), &save.file, epoch, ROOM);
        let file = strict.expect("put").expect("the pool lacks nothing").file;
        is_as_saved(&server, &save);
        // Asked here, as a checkpoint can hide it from the next owner.
        assert!(!begun(), "owner {epoch}");
        let disk = server.engine.disk(&volume()).expect("it is open");
        some(&mut model, &disk, 20 * epoch);
        let to = place.dir.path().join(format!("save-{epoch}"));
        std::fs::copy(file, &to).expect("a save");
        save = Save {
            bytes: model.bytes.clone(),
            file: to,
        };
        drop(disk);
        dies(&place, server);
    }
}

/// Only the machine's monitor died: the disk is open here, and has more than
/// the save.
#[test]
fn a_disk_that_is_open_here_goes_back_to_the_save() {
    let mut machine = Machine::begins();
    machine.writes(1);
    let save = machine.saves("save");
    machine.writes(2);
    let engine = &machine.server.engine;
    let own = file(&machine.place);
    let why = refused(engine.put_to_save(&volume(), &own, 2, ROOM));
    assert_eq!(why, NotPut::OwnFile);
    engine
        .put_to_save(&volume(), &save.file, 2, ROOM)
        .expect("put");
    is_as_saved(&machine.server, &save);
    assert!(
        cut(&machine.place).batches.is_empty(),
        "it has what is no more"
    );
    machine.server.ends();
}

/// A server that comes back with batches that no save had, after its machine
/// went on elsewhere, does not take its own copy for the disk: also when the
/// machine has written nothing since.
#[test]
fn the_copy_of_the_server_before_is_known_as_old() {
    let mut machine = Machine::begins();
    machine.writes(1);
    let save = machine.saves("save");
    machine.writes(2);
    let place = machine.gone();
    opened_by(&place, Some("worker-1"));
    let next = neighbour(&place, "worker-1");
    next.engine
        .put_to_save(&volume(), &save.file, 2, ROOM)
        .expect("put");
    next.ends();

    let back = Server::boots(&place, "b", Some("a"));
    back.keep.worker_is_back().expect("a worker");
    let elsewhere = back.engine.warm(&volume()).err();
    assert!(
        matches!(elsewhere, Some(EngineError::OpenElsewhere { .. })),
        "{elsewhere:?}"
    );
    opened_by(&place, Some(HERE));
    back.engine.warm(&volume()).expect("opened from the pool");
    is_as_saved(&back, &save);
    back.ends();
}
