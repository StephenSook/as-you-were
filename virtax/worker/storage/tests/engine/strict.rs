//! Disks of a strict machine: nothing of them goes to the pool before a save of
//! the machine that has it is agreed.

use super::kept::{HERE, SIZE, Server, opened_by};
use super::*;

use virtax_storage::tail::{self, Agreed, Cut};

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
        let mut since = Instant::now();
        while since.elapsed() < Duration::from_millis(700) {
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
    while began.elapsed() < Duration::from_secs(2) {
        most = most.max(held());
        thread::sleep(Duration::from_millis(10));
    }
    assert!(
        stats(&server.engine, "v-0").copied > 0,
        "nothing is cleaned"
    );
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
