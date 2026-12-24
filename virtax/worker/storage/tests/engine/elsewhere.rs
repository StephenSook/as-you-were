//! Disks served here since a crash of the server's Linux, that the cluster has
//! given to another worker, and one that is here again after it was there.

use super::follow::{held_stray, left_at, switched};
use super::kept::{HERE, SIZE, Server, opened_by};
use super::*;
use virtax_storage::engine::{LetGo, SegmentHeader, SegmentKind, Tail};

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
    let second = Server::boots_on(place, HERE, "b", Some("a"), held.clone());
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

/// What `run` answers. Some of what is waited for here ends only by a word of
/// the cluster: one that is not heard is a fault, and not a slow computer.
fn ends<T: Send + 'static>(what: &str, run: impl FnOnce() -> T + Send + 'static) -> T {
    let (tell, told) = std::sync::mpsc::channel();
    thread::spawn(move || tell.send(run()));
    let answer = told.recv_timeout(IN_TIME + Duration::from_secs(5));
    answer.unwrap_or_else(|_| panic!("waits for ever: {what}"))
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
    /// The last of the tries to write such a header, which the pool all fails.
    LastFailedHeader(SegmentKind),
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
    tries: AtomicU64,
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
            tries: AtomicU64::new(0),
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
            At::Header(wanted) | At::FailedHeader(wanted) | At::LastFailedHeader(wanted) => {
                at == first && kind == Some(wanted)
            }
            At::Behind(wanted) => at > first && kind == Some(wanted),
            At::Piece(wanted) => at > first && kind == Some(wanted) && data.len() as u64 == MIB,
            At::GivingBack => false,
        };
        let is_near = self.goes.lock().expect("goes").is_some();
        let fails = match self.when {
            At::LastFailedHeader(_) if now && is_near => {
                if self.tries.fetch_add(1, Ordering::SeqCst) == 3 {
                    self.goes(at);
                }
                true
            }
            _ => now && self.goes(at) && matches!(self.when, At::FailedHeader(_)),
        };
        match fails {
            true => Err(PoolFailure(String::from("the pool fails this write"))),
            false => Ok(()),
        }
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

/// The pool is short, and the push is lent several places at once. The disk goes
/// as the first one cannot be begun. The others go back: nothing was begun in
/// them, and no one else would free them as long as there is the disk.
#[test]
fn the_rest_of_a_loan_goes_back_once_the_disk_is_another_workers() {
    let place = Place::small();
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    let mut pool = GoesAt::new(&place, At::LastFailedHeader(SegmentKind::Log));
    Arc::get_mut(&mut pool).expect("its only user").pool = held.clone();
    let (second, disk) = back(&place, &pool, &mut Model::new(SIZE));
    // The pool takes nothing for a while, so that no write waits for it. What
    // is written over pays for the loan.
    second.engine.hold_give_back(true);
    held.fail();
    for seed in [10, 50, 90] {
        for at in 0..8 {
            let written = disk.write(at * MIB, &pattern(seed + at, MIB as usize));
            written.expect("a write");
        }
    }
    drop(disk);
    // It has places for the first of them, and is lent those for the last.
    let record = || place.record.state.lock().expect("record");
    let kept = record().free() - 5;
    record().kept = kept;
    record().lends_before_held = Some(0);
    held.failing.store(false, Ordering::SeqCst);
    held.let_go();
    until("the pool is short", || record().free() == kept);
    let its = AnyLayer::Disk(LayerName::from("v-0"));
    let before = place.record.places_of(&its).len();
    thread::sleep(Duration::from_millis(300));

    let engine = second.engine.clone();
    let lent = Arc::new(AtomicU64::new(0));
    let (state, seen) = (place.record.state.clone(), lent.clone());
    pool.goes_by(move || {
        let left = state.lock().expect("record").free();
        seen.store((kept - left) as u64, Ordering::SeqCst);
        engine.mark_elsewhere(&v());
    });
    record().lends_before_held = None;
    until("the disk goes", || pool.is_gone());
    second
        .engine
        .give_up_elsewhere(&v(), IN_TIME)
        .expect("given up");
    second.ends();
    let lent = lent.load(Ordering::SeqCst);
    assert!(lent > 1, "{lent} places were lent");
    let after = place.record.places_of(&its).len();
    assert_eq!(after, before + 1, "but for the place it began");
}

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
        let third = Server::boots_on(&place, HERE, "c", Some("b"), pool.clone());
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
        At::LastFailedHeader(SegmentKind::Map),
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
            let engine = second.engine.clone();
            // The second is an order that came in between.
            ends(&case, move || match when {
                At::Header(_) => engine.give_up_elsewhere(&v(), IN_TIME),
                _ => engine.give_up_volume(&v()),
            })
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

/// The cluster did not say whose the layer frozen here is when the disk was to
/// go, and has the disk at `now` by the time it answers again: the layer waits.
/// Just before the disk was to go, `meanwhile` was done.
fn in_doubt(
    place: &Place,
    now: Option<&str>,
    model: &mut Model,
    meanwhile: impl FnOnce(&Engine),
) -> Server {
    let pool = GoesAt::new(place, At::Header(SegmentKind::Map));
    let (second, disk) = back(place, &pool, model);
    drop(disk);
    let (reached, go_on) = waits(&pool);
    let next = LayerName::from("v-1");
    second.engine.freeze(&v(), next).expect("a freeze");
    reached.recv_timeout(IN_TIME).expect("its map is written");
    meanwhile(&second.engine);
    second.engine.mark_elsewhere(&v());
    go_on.send(()).expect("the push goes on");
    until("the disk goes", || pool.is_gone());
    place
        .record
        .put("v", SIZE, &["v-0"], Some("v-1"), Some(THERE));
    answers(place, false);
    let asked = second.engine.give_up_elsewhere(&v(), IN_TIME);
    assert!(asked.is_err(), "no answer");
    place.record.put("v", SIZE, &["v-0"], Some("v-1"), now);
    second
}

/// The next order after a give-up that got no answer is to drop the disk, as
/// its machine has stopped at the other server: the drop asks, and ends.
#[test]
fn a_drop_after_a_give_up_without_an_answer_ends() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let second = in_doubt(&place, None, &mut model, |_| ());
    let engine = second.engine.clone();
    let asked = ends("a drop without an answer", move || engine.drop_volume(&v()));
    assert!(asked.is_err(), "no answer");
    assert!(!dropped(&place));

    answers(&place, true);
    let engine = second.engine.clone();
    ends("a drop", move || engine.drop_volume(&v())).expect("dropped");
    assert!(dropped(&place));
    assert!(told_whole(&place, "v-0"), "it is this server's");
    second.ends();
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

/// The next order after a give-up that got no answer is to open the disk, as
/// its machine comes back from the other server. What is here of it takes no
/// write any more: it is not served as it is, but let go and opened anew.
#[test]
fn an_opening_after_a_give_up_without_an_answer_is_a_new_one() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let second = in_doubt(&place, Some(HERE), &mut model, |_| ());
    answers(&place, true);
    let served = second.engine.warm(&v()).map(|_| "served").unwrap_err();
    assert!(
        matches!(served, EngineError::Refused { .. }),
        "a machine that comes before the order: {served}"
    );
    // Nor is it let go for a move, or taken back from one.
    let left = second.engine.release(&v(), Duration::from_millis(100));
    let taken_back = second.engine.resume(&v());
    for word in [left.err(), taken_back.err()] {
        let refused = matches!(word, Some(EngineError::Refused { .. }));
        assert!(refused, "{word:?}");
    }
    let here = second.engine.disk(&v()).expect("held here");
    assert!(here.write(0, &pattern(9, 4096)).is_err());
    drop(here);

    let engine = second.engine.clone();
    let disk = ends("an order to open it", move || {
        if engine.agree_or_old(&v()).expect("a word") {
            engine.forget_old(&v(), IN_TIME).expect("forgotten");
        }
        engine.warm(&v()).expect("open here again")
    });
    model.write(&disk, 8192, &pattern(6, 4096));
    model.check(&disk);
    drop(disk);
    settle(&second.engine);
    assert!(told_whole(&place, "v-0"), "it is this server's");
    second.ends();
    place
        .record
        .put("v", SIZE, &["v-0"], Some("v-1"), Some(THERE));
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

fn w() -> VolumeName {
    VolumeName::from("w")
}

/// Another disk on the layer that is frozen here, open on `node`.
fn other_disk(place: &Place, node: &str) {
    place
        .record
        .put("w", SIZE, &["v-0"], Some("w-0"), Some(node));
}

/// Another disk here stands on the layer that waits. Its own drop asks as
/// well, and does not wait for an order about the first one.
#[test]
fn a_drop_of_another_disk_on_the_layer_in_doubt_ends() {
    let place = Place::small();
    let second = in_doubt(&place, Some(THERE), &mut Model::new(SIZE), |engine| {
        other_disk(&place, HERE);
        drop(engine.warm(&w()).expect("the other disk opens"));
    });
    answers(&place, true);
    assert!(!told_whole(&place, "v-0"), "it waits");

    let engine = second.engine.clone();
    ends("a drop of the other disk", move || engine.drop_volume(&w())).expect("dropped");
    assert!(told_whole(&place, "v-0"), "it is this server's");
    second.ends();
}

/// Nor does a give-up of that other disk take its own newest layer, which goes
/// on here: only the first disk is another worker's.
#[test]
fn another_disk_on_the_layer_in_doubt_goes_on() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let second = in_doubt(&place, Some(THERE), &mut model, |engine| {
        other_disk(&place, HERE);
        drop(engine.warm(&w()).expect("the other disk opens"));
    });
    answers(&place, true);
    let disk = second.engine.disk(&w()).expect("open here");
    model.write(&disk, 4096, &pattern(6, 4096));
    let given_up = second.engine.give_up_volume(&w());
    assert!(
        matches!(given_up, Err(EngineError::TakesWrites(_))),
        "{given_up:?}"
    );
    model.write(&disk, 8192, &pattern(8, 4096));
    model.check(&disk);
    drop(disk);
    second.engine.drop_volume(&w()).expect("dropped");
    assert!(told_whole(&place, "w-0"), "its newest layer is whole");
    second
        .engine
        .give_up_elsewhere(&v(), IN_TIME)
        .expect("given up");
    second.ends();
    let (frozen, live) = (["v-0", "w-0"], Some("w-1"));
    place.record.put("w", SIZE, &frozen, live, Some(THERE));
    let there = place.worker(THERE);
    model.check(&there.warm(&w()).expect("open there"));
    assert!(there.stop());
}

/// A disk that is only followed here stands on the layer that waits. It is
/// not followed any more: that waits for no word about the first disk, and
/// the layer stays for its own.
#[test]
fn a_follow_of_a_disk_on_the_layer_in_doubt_ends() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let second = in_doubt(&place, Some(THERE), &mut model, |engine| {
        other_disk(&place, THERE);
        let _ = engine.follow(&w(), None).expect("a follow");
    });
    answers(&place, true);
    let engine = second.engine.clone();
    ends("an unfollow", move || engine.unfollow(&w()));
    assert!(!told_whole(&place, "v-0"), "it waits");
    second
        .engine
        .give_up_elsewhere(&v(), IN_TIME)
        .expect("given up");
    assert!(told_whole(&place, "v-0"), "it is this server's");
    second.ends();
    let there = place.worker(THERE);
    model.check(&there.warm(&v()).expect("open there"));
    assert!(there.stop());
}

/// Another disk is to be opened here on the layer that waits. The cluster's
/// answer about that one says whose the layer is too. If another worker writes
/// it, what is here of it is not what that one has there: it is not served.
#[test]
fn another_disk_is_opened_on_the_layer_in_doubt_only_if_it_is_this_servers() {
    for ours in [true, false] {
        let place = Place::small();
        let second = in_doubt(&place, Some(THERE), &mut Model::new(SIZE), |_| ());
        other_disk(&place, HERE);
        if !ours {
            let mut record = place.record.state.lock().expect("record");
            let its = AnyLayer::Disk(LayerName::from("v-0"));
            for segment in &mut record.segments {
                if let Use::Held { by, layer } = &mut segment.usage
                    && *layer == its
                {
                    *by = NodeName::from(THERE);
                }
            }
        }
        answers(&place, true);
        let opened = second.engine.warm(&w()).map(|_| "opened");
        assert_eq!(opened.is_ok(), ours, "{opened:?}");
        match ours {
            true => until("v-0 is whole", || told_whole(&place, "v-0")),
            false => assert!(!told_whole(&place, "v-0")),
        }
        second.ends();
    }
}

/// The cluster has no record of a disk any more: its answer about that one says
/// nothing of the layer, whose places it can give to any other if no disk is
/// on it. The layer goes on for another disk here, and for no other reason.
#[test]
fn a_layer_in_doubt_of_a_deleted_disk_goes_on_only_for_another_disk() {
    #[derive(Debug, PartialEq)]
    enum Case {
        FirstDeleted,
        FirstDeletedAndOtherDropped,
        OtherDeletedAndDropped,
    }
    for (case, whole) in [
        (Case::FirstDeleted, true),
        (Case::FirstDeletedAndOtherDropped, false),
        (Case::OtherDeletedAndDropped, true),
    ] {
        let place = Place::small();
        let second = in_doubt(&place, Some(THERE), &mut Model::new(SIZE), |engine| {
            other_disk(&place, HERE);
            drop(engine.warm(&w()).expect("the other disk opens"));
        });
        answers(&place, true);
        let deleted = |volume: VolumeName| {
            let mut record = place.record.state.lock().expect("record");
            record.volumes.remove(&volume).expect("a record");
        };
        match case {
            Case::FirstDeleted => deleted(v()),
            Case::FirstDeletedAndOtherDropped => {
                deleted(w());
                second.engine.drop_volume(&w()).expect("dropped");
                deleted(v());
            }
            Case::OtherDeletedAndDropped => {
                deleted(w());
                second.engine.drop_volume(&w()).expect("dropped");
            }
        }
        thread::sleep(Duration::from_millis(300));
        let early = told_whole(&place, "v-0");
        assert!(!early, "whole too early: {case:?}");
        let engine = second.engine.clone();
        ends("a give-up", move || engine.give_up_elsewhere(&v(), IN_TIME)).expect("given up");
        assert_eq!(told_whole(&place, "v-0"), whole, "{case:?}");
        second.ends();
    }
}

/// The disk was not opened here after the crash, as its newest layer could
/// not be, and is given to another worker. The layer frozen before that one
/// was opened, and goes to the pool: it ends as that of an open disk does. If
/// it is this server's, it is made whole, also when the cluster gave no answer
/// first and the next order is to drop the disk.
#[test]
fn a_layer_of_a_disk_that_was_not_opened_ends_as_well() {
    for (when, ours) in [
        (At::Header(SegmentKind::Map), false),
        (At::Behind(SegmentKind::Map), false),
        (At::Header(SegmentKind::Map), true),
    ] {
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
        let third = Server::boots_on(&place, HERE, "c", Some("b"), pool.clone());
        let refused = third.engine.warm(&v()).map(|_| "opened");
        assert!(refused.is_err(), "its newest layer has no mark");
        let engine = third.engine.clone();
        pool.goes_by(move || engine.mark_elsewhere(&v()));
        third.keep.worker_is_back().expect("the worker is back");
        third.engine.agree(&v()).expect("a word");
        until("the disk goes", || pool.is_gone());
        if ours {
            let chain = (&["v-0"][..], Some("v-1"));
            place.record.put("v", SIZE, chain.0, chain.1, Some(THERE));
            answers(&place, false);
            let asked = third.engine.give_up_elsewhere(&v(), IN_TIME);
            assert!(asked.is_err(), "no answer");
            answers(&place, true);
            place.record.put("v", SIZE, chain.0, chain.1, None);
            let engine = third.engine.clone();
            ends("a drop", move || engine.drop_volume(&v())).expect("dropped");
            until("v-0 is whole", || told_whole(&place, "v-0"));
            third.ends();
            continue;
        }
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

/// A pool of which a write waits until the test has done something.
fn waits(pool: &GoesAt) -> (std::sync::mpsc::Receiver<()>, std::sync::mpsc::Sender<()>) {
    let (tell, reached) = std::sync::mpsc::channel();
    let (go_on, gone_on) = std::sync::mpsc::channel();
    pool.goes_by(move || {
        tell.send(()).expect("the test waits");
        let _ = gone_on.recv_timeout(IN_TIME);
    });
    (reached, go_on)
}

/// A disk that was to be opened here and was not: its first layer was frozen
/// here, and the push of that one is about to write its map. By whose word it
/// was to be opened, the test says.
fn left_behind(
    place: &Place,
    pool: &Arc<GoesAt>,
    by_worker: bool,
) -> (Server, std::sync::mpsc::Sender<()>) {
    let held = Arc::new(WritesHeld::new(place.base()));
    held.let_go();
    let (second, disk) = back(place, &held, &mut Model::new(SIZE));
    held.hold();
    disk.write(4096, &pattern(2, 4096)).expect("a write");
    let next = LayerName::from("v-1");
    second.engine.freeze(&v(), next.clone()).expect("a freeze");
    drop(disk);
    held.fail();
    held.let_go();
    second.ends();

    let marks = place.dir.path().join("kept").join("marks");
    std::fs::remove_file(virtax_storage::kept_disk(&marks, next.as_str())).expect("a mark");
    let (reached, go_on) = waits(pool);
    let third = Server::boots_on(place, HERE, "c", Some("b"), pool.clone());
    if by_worker {
        // Its second frozen layer is not in the pool.
        let on = Some(HERE);
        place
            .record
            .put("v", SIZE, &["v-0", "v-1"], Some("v-2"), on);
        third.keep.worker_is_back().expect("the worker is back");
    }
    let refused = third.engine.warm(&v()).map(|_| "opened");
    assert!(refused.is_err());
    if !by_worker {
        third.keep.worker_is_back().expect("the worker is back");
        third.engine.agree(&v()).expect("a word");
    }
    let written = reached.recv_timeout(IN_TIME);
    assert!(written.is_ok(), "its map is not written, {by_worker}");
    (third, go_on)
}

/// The drop of a disk that was not opened gets no answer, and the next order
/// is to open it here: the cluster's word for that ends the waiting too.
#[test]
fn an_opening_after_a_drop_without_an_answer_ends_the_doubt() {
    let place = Place::small();
    let pool = GoesAt::new(&place, At::Header(SegmentKind::Map));
    let (third, go_on) = left_behind(&place, &pool, false);
    answers(&place, false);
    assert!(third.engine.drop_volume(&v()).is_err(), "no answer");
    go_on.send(()).expect("the push goes on");
    thread::sleep(Duration::from_millis(300));
    pool.wrote_nothing_yet("no answer");

    answers(&place, true);
    let on = Some(HERE);
    place.record.put("v", SIZE, &["v-0"], Some("v-2"), on);
    let disk = third.engine.warm(&v()).expect("open here");
    until("v-0 is whole", || told_whole(&place, "v-0"));
    disk.write(0, &pattern(9, 4096)).expect("a write");
    drop(disk);
    third.ends();
}

/// The same with the order that names another worker. Till one has let the disk
/// go it is not opened, also not for a machine that comes before the order.
#[test]
fn a_disk_given_away_is_opened_only_once_an_order_let_it_go() {
    let place = Place::small();
    let pool = GoesAt::new(&place, At::Header(SegmentKind::Map));
    let (third, go_on) = left_behind(&place, &pool, false);
    answers(&place, false);
    let asked = third.engine.give_up_elsewhere(&v(), IN_TIME);
    assert!(asked.is_err(), "no answer");
    go_on.send(()).expect("the push goes on");
    answers(&place, true);
    let on = Some(HERE);
    place.record.put("v", SIZE, &["v-0"], Some("v-2"), on);

    let tail = Tail {
        live: LayerName::from("v-2"),
        end: 0,
        seq: 0,
        newest: None,
    };
    let opened = third.engine.warm(&v()).map(|_| "opened");
    let taken = third.engine.take_over(&v(), &tail, false);
    for word in [opened.err(), taken.err()] {
        let refused = matches!(word, Some(EngineError::Refused { .. }));
        assert!(refused, "{word:?}");
    }
    assert!(third.engine.disk(&v()).is_none(), "it is open here");

    assert!(third.engine.agree_or_old(&v()).expect("a word"));
    third.engine.forget_old(&v(), IN_TIME).expect("forgotten");
    drop(third.engine.warm(&v()).expect("open here"));
    until("v-0 is whole", || told_whole(&place, "v-0"));
    third.ends();
}

/// Another disk is let go while the layer it stands on waits for the word about
/// a disk that was not opened. No disk open here has the layer then, and it
/// stays all the same: what it holds is nowhere else.
#[test]
fn a_layer_in_doubt_stays_though_no_disk_open_here_has_it() {
    let place = Place::small();
    let pool = GoesAt::new(&place, At::Header(SegmentKind::Map));
    let (third, go_on) = left_behind(&place, &pool, false);
    other_disk(&place, HERE);
    drop(third.engine.warm(&w()).expect("the other disk opens"));
    answers(&place, false);
    let asked = third.engine.give_up_elsewhere(&v(), IN_TIME);
    assert!(asked.is_err(), "no answer");
    go_on.send(()).expect("the push goes on");
    answers(&place, true);
    let mut record = place.record.state.lock().expect("record");
    record.volumes.remove(&w()).expect("a record");
    drop(record);
    third.engine.drop_volume(&w()).expect("dropped");
    let here = third.engine.log_stats(&LayerName::from("v-0"));
    assert!(here.is_some(), "the layer is gone");

    let on = Some(THERE);
    place.record.put("v", SIZE, &["v-0"], Some("v-2"), on);
    third
        .engine
        .give_up_elsewhere(&v(), IN_TIME)
        .expect("given up");
    until("v-0 is whole", || told_whole(&place, "v-0"));
    third.ends();
}

/// The drop of a disk that was not opened gets no answer. Another worker has the
/// disk after that, writes the layer that waits here, and the machine comes back
/// from there: the disk is served as that one left it, or not at all.
#[test]
fn a_disk_that_comes_back_is_not_opened_on_what_was_left_of_it() {
    let place = Place::small();
    let pool = GoesAt::new(&place, At::FailedHeader(SegmentKind::Map));
    let (third, go_on) = left_behind(&place, &pool, false);
    answers(&place, false);
    assert!(third.engine.drop_volume(&v()).is_err(), "no answer");
    go_on.send(()).expect("the push goes on");
    until("the write fails", || pool.is_gone());

    answers(&place, true);
    opened_by(&place, Some(THERE));
    let there = place.worker(THERE);
    let theirs = there.warm(&v()).expect("open there");
    let mut model = Model::new(SIZE);
    model.write(&theirs, 0, &pattern(20, MIB as usize));
    let next = LayerName::from("v-9");
    there.freeze(&v(), next).expect("a freeze");
    settle(&there);
    drop(theirs);
    assert!(there.stop());
    let on = Some(HERE);
    place.record.put("v", SIZE, &["v-0"], Some("v-9"), on);

    let served = third.engine.warm(&v()).map(|_| "served");
    assert!(served.is_err(), "its layer here is an old one");
    assert!(!third.engine.agree_or_old(&v()).expect("a word"));
    let disk = third.engine.warm(&v()).expect("open here");
    let differ = differ(&model, &disk);
    assert!(differ.is_empty(), "{differ:?}");
    drop(disk);
    third.ends();
}

/// As above, but the order says nothing of another worker: it is to drop the
/// disk, or to give it up. By whose word it was to be opened makes no
/// difference. The cluster's record says whose the layer left behind is.
#[test]
fn a_layer_of_a_disk_that_was_not_opened_ends_by_a_plain_order_as_well() {
    let cases = [
        // By the worker's word, a drop, now open at.
        (false, true, Some(THERE)),
        (false, false, Some(THERE)),
        (true, true, Some(THERE)),
        (true, false, Some(THERE)),
        (false, true, None),
        (true, false, None),
    ];
    for (by_worker, dropped, now) in cases {
        let case = format!("by the worker: {by_worker}, a drop: {dropped}, now {now:?}");
        let place = Place::small();
        let pool = GoesAt::new(&place, At::Header(SegmentKind::Map));
        let (third, go_on) = left_behind(&place, &pool, by_worker);
        opened_by(&place, now);
        std::thread::scope(|scope| {
            scope.spawn(|| {
                thread::sleep(Duration::from_millis(500));
                go_on.send(()).expect("the push goes on");
            });
            let engine = third.engine.clone();
            ends(&case, move || match dropped {
                true => engine.drop_volume(&v()),
                false => engine.give_up_volume(&v()),
            })
            .expect("let go");
        });
        match now {
            Some(_) => {
                pool.wrote_nothing_after(&place.record.told());
                assert!(!told_whole(&place, "v-0"), "{case}");
                let left = third.engine.log_stats(&LayerName::from("v-0"));
                assert!(left.is_none(), "a layer of it is open here, {case}");
            }
            // It was nowhere else: the cluster did not hear of the freeze.
            None => until("v-0 is whole", || told_whole(&place, "v-0")),
        }
        third.ends();
    }
}

/// A place given back while a write of it was on its way goes back once that
/// has landed. Not if another worker has the disk by then, nor while it can
/// have it: the place is that worker's.
#[test]
fn a_place_kept_for_a_write_on_its_way_does_not_go_back_from_a_disk_given_away() {
    for in_doubt in [false, true] {
        let place = Place::small();
        let held = Arc::new(WritesHeld::new(place.base()));
        held.let_go();
        let (second, disk) = back(&place, &held, &mut Model::new(SIZE));
        held.hold_give_backs(true);
        let began = Instant::now();
        let mut seed = 50;
        while second.engine.kept_back() == 0 {
            assert!(began.elapsed() < IN_TIME, "nothing is given back");
            more_than_a_segment(&mut Model::new(SIZE), &disk, seed);
            seed = 50 + (seed + 10) % 100;
            thread::sleep(Duration::from_millis(50));
        }
        held.hold_give_backs(false);
        drop(disk);
        let kept = held.held_give_backs.lock().expect("held").clone();
        assert!(!kept.is_empty());
        if in_doubt {
            held.fail();
            let next = LayerName::from("v-1");
            second.engine.freeze(&v(), next).expect("a freeze");
        }
        second.engine.mark_elsewhere(&v());
        let before = place.record.told().len();
        held.let_held_give_backs_go();
        // As anything that is told, or asked for, does it.
        for _ in 0..3 {
            second.engine.give_back_kept();
            thread::sleep(Duration::from_millis(100));
        }
        let gives_back = |told: &Told| match told {
            Told::GivenBack { segments, .. } => segments.iter().any(|(_, at)| kept.contains(at)),
            _ => false,
        };
        let told = place.record.told().split_off(before);
        assert!(!told.iter().any(gives_back), "{in_doubt}: {told:?}");
        opened_by(&place, Some(THERE));
        second
            .engine
            .give_up_elsewhere(&v(), IN_TIME)
            .expect("given up");
        second.ends();
        let told = place.record.told().split_off(before);
        assert!(!told.iter().any(gives_back), "{in_doubt}: {told:?}");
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
