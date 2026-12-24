//! Disks served here since a crash of the server's Linux, that the cluster has
//! given to another worker, and one that is here again after it was there.

use super::follow::{held_stray, left_at, switched};
use super::kept::{HERE, SIZE, Server, opened_by};
use super::*;
use virtax_storage::engine::{LetGo, SegmentHeader, SegmentKind};

const THERE: &str = "worker-1";
const IN_TIME: Duration = Duration::from_secs(30);

fn v() -> VolumeName {
    VolumeName::from("v")
}

/// The disk of a server that crashed, open there since, by whose word it is
/// this server's: with `held` between it and the pool.
fn back(
    place: &Place,
    held: &Arc<impl PoolIo + 'static>,
    model: &mut Model,
) -> (Server, Arc<Disk>) {
    opened_by(place, Some(HERE));
    let first = Server::boots(place, "a", None);
    let disk = first.engine.warm(&v()).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    settle(&first.engine);
    drop(disk);
    first.ends();
    let second = Server::boots_on(place, held.clone(), "b", Some("a"));
    let disk = second.engine.warm(&v()).expect("served as it was kept");
    second.keep.worker_is_back().expect("the worker is back");
    assert!(second.engine.agree(&v()).expect("a word"));
    (second, disk)
}

fn until(what: &str, is: impl Fn() -> bool) {
    let began = Instant::now();
    while !is() {
        assert!(
            began.elapsed() < Duration::from_secs(20),
            "not seen: {what}"
        );
        thread::sleep(Duration::from_millis(1));
    }
}

/// Whether `held` has a batch of layer `layer` for the pool.
fn on_its_way(place: &Place, held: &WritesHeld, layer: &LayerName) -> bool {
    let places = place.record.places_of(&AnyLayer::Disk(layer.clone()));
    let writes = held.held.lock().expect("held");
    writes.iter().flatten().any(|(at, _, _)| {
        let first = at / place.segment * place.segment;
        *at > first && places.iter().any(|(_, from)| *from == first)
    })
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

/// The blocks of `disk` that are not as `model` has them: each with what the
/// disk has there, and what it should have. A write is called by its seed.
fn differ(model: &Model, disk: &Disk) -> Vec<String> {
    let mut whole = vec![0; model.bytes.len()];
    disk.read(0, &mut whole).expect("a read of the whole disk");
    let what = |block: &[u8]| {
        // Two seeds that follow each other can mean the same bytes.
        let seed = (1..100)
            .step_by(2)
            .find(|seed| block == pattern(*seed, 4096));
        match seed {
            Some(seed) => format!("write {} or {seed}", seed - 1),
            None if block.iter().all(|byte| *byte == 0) => String::from("nothing"),
            None => format!("{:?}...", &block[..8]),
        }
    };
    let blocks = whole.chunks(4096).zip(model.bytes.chunks(4096)).enumerate();
    let not_equal = blocks.filter(|(_, (has, wants))| has != wants);
    not_equal
        .map(|(block, (has, wants))| {
            format!("block {block} has {} and not {}", what(has), what(wants))
        })
        .collect()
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
    second.engine.freeze(&v(), next.clone()).expect("a freeze");
    // This one is in the next layer. It is on its way before the disk is the
    // other worker's, so that one has it too.
    model.write(&disk, 8192, &pattern(5, 4096));
    until("a write of the next layer is on its way", || {
        on_its_way(&place, &held, &next)
    });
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
    let differ = differ(&model, &there.warm(&v()).expect("open there"));
    assert!(differ.is_empty(), "{differ:?}");
    assert!(there.stop());
}

/// This server asks for a place for the layer's log, and is given one only
/// when the disk is another worker's and that one writes. Nothing is begun in
/// it: the pool would have two segments with one number.
#[test]
fn a_place_asked_for_before_the_disk_went_is_not_begun_after() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    let (second, disk) = back(&place, &held, &mut model);
    let record = || place.record.state.lock().expect("record");
    record().grants_held = true;
    let asks = record().segment_asks;
    more_than_a_segment(&mut Model::new(SIZE), &disk, 50);
    drop(disk);
    until("the push asks for a place", || record().segment_asks > asks);

    opened_by(&place, Some(THERE));
    second.engine.mark_elsewhere(&v());
    let there = place.worker(THERE);
    let theirs = there.warm(&v()).expect("open there");
    more_than_a_segment(&mut model, &theirs, 90);
    record().grants_held = false;
    second
        .engine
        .give_up_elsewhere(&v(), IN_TIME)
        .expect("given up");
    settle(&there);
    drop(theirs);
    assert!(there.stop());
    second.ends();

    opened_by(&place, Some("worker-2"));
    let last = place.worker("worker-2");
    let differ = differ(&model, &last.warm(&v()).expect("open after both"));
    assert!(differ.is_empty(), "{differ:?}");
    assert!(last.stop());
}

/// When a disk goes to another worker: while the pool is written or asked.
#[derive(Clone, Copy, Debug, PartialEq)]
enum At {
    /// The header of a segment of this kind.
    Header(SegmentKind),
    /// As before, and the pool fails that write.
    FailedHeader(SegmentKind),
    /// What comes into such a segment behind its header.
    Behind(SegmentKind),
    /// The first piece of a write that has several.
    Piece(SegmentKind),
    GivingBack,
}

/// A pool that gives the disk to another worker once, and keeps where it is
/// written after that.
struct GoesAt {
    pool: Arc<dyn PoolIo>,
    segment: u64,
    when: At,
    kinds: Mutex<HashMap<u64, SegmentKind>>,
    goes: Mutex<Option<Box<dyn FnOnce() + Send>>>,
    went_at: Mutex<Option<u64>>,
    after: Mutex<Option<Vec<u64>>>,
}

impl GoesAt {
    fn new(place: &Place, when: At) -> Arc<Self> {
        Arc::new(Self {
            pool: place.base(),
            segment: place.segment,
            when,
            kinds: Mutex::new(HashMap::new()),
            goes: Mutex::new(None),
            went_at: Mutex::new(None),
            after: Mutex::new(None),
        })
    }

    fn goes_by(&self, goes: impl FnOnce() + Send + 'static) {
        *self.goes.lock().expect("goes") = Some(Box::new(goes));
    }

    fn is_gone(&self) -> bool {
        self.after.lock().expect("after").is_some()
    }

    fn goes(&self, at: u64) -> bool {
        let goes = self.goes.lock().expect("goes").take();
        let Some(goes) = goes else {
            return false;
        };
        goes();
        *self.went_at.lock().expect("went at") = Some(at);
        *self.after.lock().expect("after") = Some(Vec::new());
        true
    }

    fn writes(&self, at: u64, data: &[u8]) -> Result<(), PoolFailure> {
        if let Some(after) = self.after.lock().expect("after").as_mut() {
            after.push(at);
            return Ok(());
        }
        let first = at / self.segment * self.segment;
        let kind = {
            let mut kinds = self.kinds.lock().expect("kinds");
            if at == first
                && let Ok(header) = SegmentHeader::decode(data)
            {
                kinds.insert(at, header.kind);
            }
            kinds.get(&first).copied()
        };
        let now = match self.when {
            At::Header(wanted) | At::FailedHeader(wanted) => at == first && kind == Some(wanted),
            At::Behind(wanted) => at > first && kind == Some(wanted),
            At::Piece(wanted) => at > first && kind == Some(wanted) && data.len() as u64 == MIB,
            At::GivingBack => false,
        };
        if now && self.goes(at) && matches!(self.when, At::FailedHeader(_)) {
            return Err(PoolFailure(String::from("the pool fails this write")));
        }
        Ok(())
    }

    fn wrote_nothing_yet(&self, case: &str) {
        let after = self.after.lock().expect("after").clone();
        assert_eq!(after, Some(Vec::new()), "{case}");
    }

    /// Asserts that nothing was begun after the disk went, and that `told`
    /// has nothing of the place where it went.
    fn wrote_nothing_after(&self, told: &[Told]) {
        let after = self.after.lock().expect("after").take();
        assert_eq!(after, Some(Vec::new()), "written after {:?}", self.when);
        let went_at = self.went_at.lock().expect("went at").expect("it went");
        let place = went_at / self.segment * self.segment;
        let given_back = |told: &Told| match told {
            Told::GivenBack { segments, .. } => segments.iter().any(|(_, at)| *at == place),
            _ => false,
        };
        assert!(
            self.when == At::GivingBack || !told.iter().any(given_back),
            "the other worker's by now, and given back after {:?}: {place}",
            self.when
        );
    }
}

impl Through for GoesAt {
    fn inner(&self) -> &dyn PoolIo {
        &*self.pool
    }

    fn write(&self, at: u64, data: &[u8]) -> Result<(), PoolFailure> {
        self.writes(at, data)?;
        self.pool.write(at, data)
    }

    fn write_zeroes(&self, at: u64, len: u64) -> Result<(), PoolFailure> {
        self.writes(at, &[])?;
        self.pool.write_zeroes(at, len)
    }

    fn write_then(&self, at: u64, data: Arc<[u8]>, done: WriteDone) {
        match self.writes(at, &data) {
            Ok(()) => self.pool.write_then(at, data, done),
            Err(failure) => done(Err(failure)),
        }
    }

    fn give_back(&self, at: u64, len: u64) -> Result<LetGo, PoolFailure> {
        if self.when == At::GivingBack {
            self.goes(at);
        }
        self.pool.give_back(at, len)
    }
}

through!(GoesAt);

/// The disk goes while the push writes to the pool. It writes nothing more
/// there, though it has the place: the other worker writes the same ones. Nor
/// is that place given back: the other worker takes one that has a header.
#[test]
fn a_push_writes_nothing_more_once_the_disk_is_another_workers() {
    for when in [
        At::Header(SegmentKind::Log),
        At::FailedHeader(SegmentKind::Log),
        At::Piece(SegmentKind::Log),
        At::Header(SegmentKind::Checkpoint),
        At::FailedHeader(SegmentKind::Checkpoint),
    ] {
        let place = Place::small();
        let pool = GoesAt::new(&place, when);
        let (second, disk) = back(&place, &pool, &mut Model::new(SIZE));
        let engine = second.engine.clone();
        pool.goes_by(move || engine.mark_elsewhere(&v()));
        // More than a segment, till the disk goes.
        for at in 0..6 {
            let _ = disk.write((8 + at) * MIB, &pattern(50 + at, MIB as usize));
        }
        drop(disk);
        until("the disk goes", || pool.is_gone());
        second
            .engine
            .give_up_elsewhere(&v(), IN_TIME)
            .expect("given up");
        second.ends();
        pool.wrote_nothing_after(&place.record.told());
    }
}

/// A layer frozen here goes while its map is brought to the pool: by the
/// cluster's record the other worker writes it yet. Nothing more of the map is
/// written, and this server does not say that the layer is whole, nor gives a
/// place of it back: the cluster would take them from the other worker.
#[test]
fn a_frozen_layer_is_not_whole_here_once_it_is_another_workers() {
    for when in [
        At::Header(SegmentKind::Map),
        At::FailedHeader(SegmentKind::Map),
        At::Behind(SegmentKind::Map),
        At::GivingBack,
    ] {
        let place = Place::small();
        let pool = GoesAt::new(&place, when);
        let (second, disk) = back(&place, &pool, &mut Model::new(SIZE));
        // Written twice, for places that its map does not reach. They are due
        // for the next server that opens it.
        second.engine.hold_give_back(true);
        for seed in [50, 90] {
            more_than_a_segment(&mut Model::new(SIZE), &disk, seed);
        }
        settle(&second.engine);
        drop(disk);
        second.ends();
        let third = Server::boots_on(&place, pool.clone(), "c", Some("b"));
        third.engine.hold_give_back(true);
        drop(third.engine.warm(&v()).expect("served as it was kept"));
        third.keep.worker_is_back().expect("the worker is back");
        assert!(third.engine.agree(&v()).expect("a word"));

        let layers = ["v-0", "v-1"].map(LayerName::from);
        let (engine, frozen) = (third.engine.clone(), layers[..1].to_vec());
        pool.goes_by(move || engine.mark_removed(&frozen));
        let before = place.record.told().len();
        third
            .engine
            .freeze(&v(), layers[1].clone())
            .expect("a freeze");
        until("the layer goes", || pool.is_gone());
        // Waits for the push of the layer to end.
        third
            .engine
            .let_go_removed(&v(), &layers, IN_TIME)
            .expect("let go");
        third.ends();
        let told = place.record.told().split_off(before);
        pool.wrote_nothing_after(&told);
        let said = |told: &&Told| match told {
            Told::Whole { .. } => true,
            Told::GivenBack { .. } => when != At::GivingBack,
            _ => false,
        };
        let said: Vec<&Told> = told.iter().filter(said).collect();
        assert!(said.is_empty(), "said after {when:?}: {said:?}");
    }
}

/// Sees to it that the next one asked about a volume gets an answer, or not.
fn answers(place: &Place, answers: bool) {
    place.record.state.lock().expect("record").unanswered = !answers;
}

/// Whether this server said that `layer` is whole in the pool.
fn told_whole(place: &Place, layer: &str) -> bool {
    let layer = AnyLayer::Disk(LayerName::from(layer));
    let told = place.record.told();
    told.iter()
        .any(|told| matches!(told, Told::Whole { layer: whole, .. } if *whole == layer))
}

/// The order to let the disk go comes while the map of a layer frozen here is
/// brought to the pool. Whose that layer is, the cluster's record says, and
/// it is asked only later, or does not answer: till then nothing more of the
/// layer is written. It is made whole after that, or never.
#[test]
fn a_layer_frozen_here_waits_until_it_is_known_whose_it_is() {
    for when in [
        At::Header(SegmentKind::Map),
        At::FailedHeader(SegmentKind::Map),
        At::Behind(SegmentKind::Map),
    ] {
        for ours in [false, true] {
            let case = format!("{when:?}, ours: {ours}");
            let place = Place::small();
            let pool = GoesAt::new(&place, when);
            let mut model = Model::new(SIZE);
            let (second, disk) = back(&place, &pool, &mut model);
            drop(disk);
            let engine = second.engine.clone();
            pool.goes_by(move || engine.mark_elsewhere(&v()));
            let next = LayerName::from("v-1");
            second.engine.freeze(&v(), next).expect("a freeze");
            until("the disk goes", || pool.is_gone());
            match ours {
                // The cluster never heard of the freeze.
                false => opened_by(&place, Some(THERE)),
                true => place
                    .record
                    .put("v", SIZE, &["v-0"], Some("v-1"), Some(THERE)),
            }

            thread::sleep(Duration::from_millis(300));
            answers(&place, false);
            let asked = second.engine.give_up_elsewhere(&v(), IN_TIME);
            assert!(asked.is_err(), "no answer, {case}");
            let asked = second.engine.give_up_volume(&v());
            assert!(asked.is_err(), "no answer, {case}");
            thread::sleep(Duration::from_millis(300));
            assert!(!told_whole(&place, "v-0"), "whole too early, {case}");
            pool.wrote_nothing_yet(&case);

            answers(&place, true);
            // The second is an order that came in between.
            match when {
                At::Header(_) => second.engine.give_up_elsewhere(&v(), IN_TIME),
                _ => second.engine.give_up_volume(&v()),
            }
            .expect("given up");
            second.ends();
            assert_eq!(told_whole(&place, "v-0"), ours, "{case}");
            match ours {
                false => pool.wrote_nothing_after(&place.record.told()),
                true => {
                    let there = place.worker(THERE);
                    model.check(&there.warm(&v()).expect("open there"));
                    assert!(there.stop());
                }
            }
        }
    }
}

/// The disk was not opened here after the crash, as its newest layer could
/// not be, and is given to another worker. The layer frozen before that one
/// was opened, and goes to the pool: it ends as that of an open disk does.
#[test]
fn a_layer_of_a_disk_that_was_not_opened_ends_as_well() {
    for when in [At::Header(SegmentKind::Map), At::Behind(SegmentKind::Map)] {
        let place = Place::small();
        let held = Arc::new(WritesHeld::new(place.base()));
        held.let_go();
        let (second, disk) = back(&place, &held, &mut Model::new(SIZE));
        held.hold();
        disk.write(4096, &pattern(2, 4096)).expect("a write");
        let next = LayerName::from("v-1");
        second.engine.freeze(&v(), next.clone()).expect("a freeze");
        disk.write(8192, &pattern(4, 4096)).expect("a write");
        disk.flush().expect("a flush");
        drop(disk);
        held.fail();
        held.let_go();
        second.ends();

        let marks = place.dir.path().join("kept").join("marks");
        std::fs::remove_file(virtax_storage::kept_disk(&marks, next.as_str())).expect("a mark");
        let pool = GoesAt::new(&place, when);
        let third = Server::boots_on(&place, pool.clone(), "c", Some("b"));
        let refused = third.engine.warm(&v()).map(|_| "opened");
        assert!(refused.is_err(), "its newest layer has no mark");
        let engine = third.engine.clone();
        pool.goes_by(move || engine.mark_elsewhere(&v()));
        third.keep.worker_is_back().expect("the worker is back");
        third.engine.agree(&v()).expect("a word");
        until("the disk goes", || pool.is_gone());
        opened_by(&place, Some(THERE));
        thread::sleep(Duration::from_millis(300));
        third
            .engine
            .give_up_elsewhere(&v(), IN_TIME)
            .expect("given up");
        assert!(!told_whole(&place, "v-0"), "{when:?}");
        pool.wrote_nothing_after(&place.record.told());
        assert!(
            third.engine.log_stats(&LayerName::from("v-0")).is_none(),
            "a layer of it is open here"
        );
        third.ends();
    }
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

    let second = Server::boots_on(&place, held, "b", Some("a"));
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
    let second = Server::boots_on(&place, held, "b", Some("a"));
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
