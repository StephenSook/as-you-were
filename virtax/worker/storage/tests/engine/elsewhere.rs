//! Disks served here since a crash of the server's Linux, that the cluster has
//! given to another worker, and one that is here again after it was there.

use super::follow::{held_stray, left_at, switched};
use super::kept::{HERE, SIZE, Server, opened_by};
use super::*;

const THERE: &str = "worker-1";
const IN_TIME: Duration = Duration::from_secs(30);

fn v() -> VolumeName {
    VolumeName::from("v")
}

/// The disk of a server that crashed, open there since, by whose word it is
/// this server's: with `held` between it and the pool.
fn back(place: &Place, held: &Arc<WritesHeld>, model: &mut Model) -> (Server, Arc<Disk>) {
    opened_by(place, Some(HERE));
    let first = Server::boots(place, "a", None);
    let disk = first.engine.warm(&v()).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    settle(&first.engine);
    drop(disk);
    first.ends();
    let second = Server::boots_on(place, HERE, "b", Some("a"), held.clone());
    let disk = second.engine.warm(&v()).expect("served as it was kept");
    second.keep.worker_is_back().expect("the worker is back");
    assert!(second.engine.agree(&v()).expect("a word"));
    (second, disk)
}

fn dropped(place: &Place) -> bool {
    place.record.told().contains(&Told::Dropped(v()))
}

/// Writes more than a segment of the log.
fn more_than_a_segment(model: &mut Model, disk: &Disk, seed: u64) {
    for at in 0..6 {
        model.write(disk, (8 + at) * MIB, &pattern(seed + at, MIB as usize));
    }
    disk.flush().expect("a flush");
}

/// The cluster gives the disk to another worker after it said that it is this
/// one's, so that this one writes into the same layer. It goes as it is,
/// however it is let go: else the pool has two segments with one number, and
/// the layer is read nowhere any more.
#[test]
fn a_disk_that_another_worker_has_now_goes_with_what_was_not_pushed() {
    for drop_it in [false, true] {
        let place = Place::small();
        let mut model = Model::new(SIZE);
        let held = Arc::new(WritesHeld::new(place.base()));
        held.let_go();
        let (second, disk) = back(&place, &held, &mut model);
        // The pool takes nothing from here for a while.
        held.fail();
        more_than_a_segment(&mut Model::new(SIZE), &disk, 50);

        opened_by(&place, Some(THERE));
        let there = place.worker(THERE);
        let theirs = there.warm(&v()).expect("open there");
        model.check(&theirs);
        more_than_a_segment(&mut model, &theirs, 90);
        settle(&there);
        drop(theirs);
        assert!(there.stop());
        let before = place.pool_snapshot();
        drop(disk);
        std::thread::scope(|scope| {
            scope.spawn(|| {
                thread::sleep(Duration::from_millis(300));
                held.failing.store(false, Ordering::SeqCst);
                held.let_go();
            });
            match drop_it {
                true => second.engine.drop_volume(&v()),
                false => second.engine.give_up_elsewhere(&v(), IN_TIME),
            }
            .expect("let go");
        });
        thread::sleep(Duration::from_millis(1500));
        assert!(dropped(&place), "it is told");
        assert!(second.engine.disk(&v()).is_none());
        assert!(
            place.pool_snapshot() == before,
            "the pool is written, dropped: {drop_it}"
        );
        second.ends();
        let again = place.worker(THERE);
        model.check(&again.warm(&v()).expect("the layer is read"));
        assert!(again.stop());
    }
}

/// A write of the layer is on its way to the pool when the disk is given up:
/// it is told let go once that has ended, and not before.
#[test]
fn a_disk_of_another_worker_is_let_go_once_its_last_write_to_the_pool_ended() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    let (second, disk) = back(&place, &held, &mut model);
    held.hold();
    disk.write(4096, &pattern(2, 4096)).expect("a write");
    disk.flush().expect("a flush");
    let began = Instant::now();
    while held.holds() == 0 {
        assert!(began.elapsed() < IN_TIME, "nothing is pushed");
        thread::sleep(Duration::from_millis(5));
    }
    disk.write(8192, &pattern(3, 4096)).expect("a write");
    opened_by(&place, Some(THERE));

    let early = second
        .engine
        .give_up_elsewhere(&v(), Duration::from_millis(300));
    assert!(early.is_err(), "a write is on its way");
    assert!(!dropped(&place));
    assert!(disk.write(0, &pattern(4, 4096)).is_err(), "it is held");
    drop(disk);

    let on_their_way = held.holds();
    std::thread::scope(|scope| {
        scope.spawn(|| {
            thread::sleep(Duration::from_millis(300));
            assert!(!dropped(&place), "a write is on its way");
            assert_eq!(held.holds(), on_their_way);
            held.let_go();
        });
        second
            .engine
            .give_up_elsewhere(&v(), IN_TIME)
            .expect("given up");
    });
    assert!(dropped(&place));
    let after = place.pool_snapshot();
    thread::sleep(Duration::from_millis(1500));
    assert!(place.pool_snapshot() == after, "the pool is written");
    second.ends();
}

/// A layer frozen here is this server's to bring to the pool, whoever has the
/// disk now: the other worker cannot read the disk before.
#[test]
fn a_disk_of_another_worker_goes_once_what_was_frozen_here_is_whole() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    let (second, disk) = back(&place, &held, &mut model);
    held.hold();
    model.write(&disk, 4096, &pattern(2, 4096));
    disk.flush().expect("a flush");
    let next = LayerName::from("v-1");
    second.engine.freeze(&v(), next).expect("a freeze");
    disk.write(8192, &pattern(3, 4096)).expect("a write");
    drop(disk);
    let on = |node| {
        place
            .record
            .put("v", SIZE, &["v-0"], Some("v-1"), Some(node))
    };
    on(THERE);
    std::thread::scope(|scope| {
        scope.spawn(|| {
            thread::sleep(Duration::from_millis(300));
            held.let_go();
        });
        second
            .engine
            .give_up_elsewhere(&v(), IN_TIME)
            .expect("given up");
    });
    second.ends();
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

/// The machine ran at another worker while this server was away, and is here
/// again, by a stop and a start or by a move, before the worker asked for what
/// was kept of its disk. What this server wrote last never reached the pool.
#[test]
fn a_disk_that_another_worker_had_meanwhile_is_opened_from_the_pool() {
    let ways = ["stopped", "frozen before it wrote", "moved"];
    for (way, open) in ways.iter().flat_map(|way| [(*way, true), (*way, false)]) {
        let what = format!("{way}, open: {open}");
        let place = Place::small();
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&v()).expect("a volume warms");
        model.write(&disk, 0, &pattern(1, 4096));
        settle(&first.engine);
        place.set_broken(true);
        // More bytes than the other one writes, so that this copy looks newer.
        disk.write(0, &pattern(2, MIB as usize)).expect("a write");
        disk.flush().expect("a flush");
        drop(disk);
        first.ends();
        place.set_broken(false);

        opened_by(&place, Some(THERE));
        let there = place.worker(THERE);
        let theirs = there.warm(&v()).expect("open there");
        let next = LayerName::from("v-1");
        if way == "frozen before it wrote" {
            there.freeze(&v(), next.clone()).expect("a freeze");
        }
        for at in 1..6 {
            model.write(&theirs, at * 4096, &pattern(10 + at, 4096));
        }
        match way {
            "moved" => {
                let left = there.release(&v(), IN_TIME).expect("a release").tail;
                switched(&place, "v-0", THERE, HERE);
                left_at(&place, "v-0", left.end, left.seq);
            }
            _ => {
                if way == "stopped" {
                    there.freeze(&v(), next).expect("a freeze");
                }
                settle(&there);
                let chain = (&["v-0"][..], Some("v-1"));
                place.record.put("v", SIZE, chain.0, chain.1, Some(HERE));
            }
        }
        drop(theirs);
        assert!(there.stop());

        let second = Server::boots(&place, "b", Some("a"));
        let kept = virtax_storage::kept_disk(&place.dir.path().join("kept"), "v");
        if open {
            let disk = second.engine.warm(&v()).expect("served as it was kept");
            disk.write(4096, &pattern(3, 4096)).expect("a write");
            disk.flush().expect("a flush");
        }
        assert!(kept.join("answer").exists());
        let before = place.pool_snapshot();
        second.keep.worker_is_back().expect("the worker is back");
        let word = second.engine.agree(&v());
        assert_eq!(word.is_err(), open, "{what}: {word:?}");
        assert!(!kept.join("answer").exists(), "{what}: a crash finds it");
        // Its machine from before the crash comes for it once more.
        let refused = second.engine.warm(&v()).map(|_| "served");
        assert!(
            matches!(refused, Err(EngineError::Refused { .. })),
            "{what}: {refused:?}"
        );
        // As the order to open it does it.
        assert!(second.engine.agree_or_old(&v()).expect("a word"), "{what}");
        second.engine.forget_old(&v(), IN_TIME).expect("forgotten");
        assert!(
            place.pool_snapshot() == before,
            "{what}: the pool is written"
        );
        assert!(!dropped(&place), "{what}: the worker has it here");
        let disk = second.engine.warm(&v()).expect("opened anew");
        model.check(&disk);
        model.write(&disk, 0, &pattern(4, 4096));
        settle(&second.engine);
        drop(disk);
        second.ends();
        let third = Server::boots(&place, "c", Some("b"));
        model.check(&third.engine.warm(&v()).expect("kept anew"));
        third.ends();
    }
}

/// The cluster froze the disk's live layer, and the order for it was not
/// carried out before the crash: the disk was nowhere else, and all that it
/// has comes to the pool.
#[test]
fn a_disk_frozen_by_an_order_not_carried_out_yet_is_still_this_servers() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&v()).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    settle(&first.engine);
    drop(disk);
    first.ends();

    let second = Server::boots_on(&place, HERE, "b", Some("a"), held);
    let disk = second.engine.warm(&v()).expect("served as it was kept");
    model.write(&disk, 4096, &pattern(2, 4096));
    disk.flush().expect("a flush");
    drop(disk);
    second.keep.worker_is_back().expect("the worker is back");
    let frozen = |on| place.record.put("v", SIZE, &["v-0"], Some("v-1"), on);
    frozen(Some(HERE));
    assert!(second.engine.agree(&v()).expect("a word"));
    // It is stopped, and the record has it open nowhere any more.
    frozen(None);
    second.engine.drop_volume(&v()).expect("dropped");
    second.ends();
    frozen(Some(THERE));
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

/// The crash came before the cluster agreed that the disk's machine runs here,
/// so that its record names no worker. The live layer is the one that is here:
/// no other one had it, and a drop brings all of it to the pool.
#[test]
fn a_disk_that_the_cluster_has_open_nowhere_yet_is_still_this_servers() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let nowhere = || place.record.put("v", SIZE, &[], Some("v-0"), None);
    nowhere();
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&v()).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    settle(&first.engine);
    drop(disk);
    first.ends();

    let second = Server::boots(&place, "b", Some("a"));
    let disk = second.engine.warm(&v()).expect("served as it was kept");
    model.write(&disk, 4096, &pattern(2, 4096));
    disk.flush().expect("a flush");
    drop(disk);
    second.keep.worker_is_back().expect("the worker is back");
    second.engine.agree(&v()).expect("a word");
    second.engine.drop_volume(&v()).expect("dropped");
    assert!(dropped(&place));
    second.ends();
    place
        .record
        .put("v", SIZE, &["v-0"], Some("v-1"), Some(THERE));
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

/// While the one that had the disk makes its layer whole, it cannot be told
/// yet who froze it: nothing of it goes to the pool until it can.
#[test]
fn a_disk_whose_layer_another_worker_makes_whole_waits_for_the_word() {
    let place = Place::small();
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    first.engine.warm(&v()).expect("a volume warms");
    first.ends();
    let second = Server::boots_on(&place, HERE, "b", Some("a"), held);
    let disk = second.engine.warm(&v()).expect("served as it was kept");
    second.keep.worker_is_back().expect("the worker is back");
    let (on, at) = held_stray(&place, THERE, "v-0");
    place
        .record
        .put("v", SIZE, &["v-0"], Some("v-1"), Some(HERE));
    let word = second.engine.agree(&v());
    assert!(matches!(word, Err(EngineError::Unanswered(_))), "{word:?}");
    assert!(second.keep.unsure(&v()));
    disk.write(0, &pattern(1, 4096)).expect("served until then");

    for segment in &mut place.record.state.lock().expect("record").segments {
        if (&segment.on, segment.at) == (&on, at) {
            segment.usage = Use::Sealed {
                layer: AnyLayer::Disk(LayerName::from("v-0")),
            };
        }
    }
    let word = second.engine.agree(&v());
    assert!(matches!(word, Err(EngineError::Refused { .. })), "{word:?}");
    drop(disk);
    second.ends();
}
