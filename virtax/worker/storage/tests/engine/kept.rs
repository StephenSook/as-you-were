//! Disks kept through a crash of the server's Linux: what the engine does with
//! them until, and once, the worker says whose they are.

use super::*;

use std::collections::BTreeMap;
use std::path::PathBuf;

use virtax_storage::keep::{Keep, Kept};

pub(super) const SIZE: u64 = 64 * MIB;
pub(super) const HERE: &str = "worker-0";

pub(super) struct Server {
    pub(super) keep: Arc<Keep>,
    pub(super) engine: Arc<Engine>,
    identity: Arc<virtax_storage::identity::Identity>,
    cluster: Kept,
}

/// The id of the boot that a test calls `name`.
fn boot(name: &str) -> String {
    format!("{name:0>8}-0000-4000-8000-000000000000")
}

impl Server {
    /// Starts the storage server in the Linux of boot `now`, which `crashed`
    /// started if it says so.
    pub(super) fn boots(place: &Place, now: &str, crashed: Option<&str>) -> Self {
        Self::boots_on(place, place.base(), now, crashed)
    }

    /// As [`Self::boots`], with `pool` as the pool of the place.
    pub(super) fn boots_on(
        place: &Place,
        pool: Arc<dyn PoolIo>,
        now: &str,
        crashed: Option<&str>,
    ) -> Self {
        let server = Self::boots_unknown(place, pool, now, crashed);
        let identity = server.identity.clone();
        identity.known(&identity.id()).expect("the store is known");
        server
    }

    /// As [`Self::boots_on`], before the worker says that it knows the store.
    fn boots_unknown(
        place: &Place,
        pool: Arc<dyn PoolIo>,
        now: &str,
        crashed: Option<&str>,
    ) -> Self {
        let root = place.dir.path().join("kept");
        std::fs::create_dir_all(&root).expect("the kept folder");
        let raised = place.dir.path().join("raised");
        match crashed {
            Some(crashed) => std::fs::write(&raised, boot(crashed)).expect("the word of a crash"),
            None => assert!(!raised.exists()),
        }
        let keep = Arc::new(Keep::open(&root, &raised, HERE, &boot(now)).expect("the keeping"));
        keep.with_store("store".to_owned(), &place.dir.path().join(HERE))
            .expect("the kept answers are read");
        let cluster = Kept {
            keep: keep.clone(),
            link: place.record.view(HERE),
        };
        let engine = Engine::new(EngineConfig {
            node: NodeName::from(HERE),
            local: place.dir.path().join(HERE),
            pools: HashMap::from([(PoolName::from("pool-a"), pool)]),
            chunk: place.chunk,
            segment: place.segment,
            cluster: Arc::new(cluster.clone()),
            pieces: virtax_storage::engine::PIECES,
        })
        .expect("an engine");
        let store = virtax_storage::identity::Identity::open(&place.dir.path().join(HERE));
        let (identity, _) = store.expect("the store");
        let identity = Arc::new(identity);
        engine.keep_identity(identity.clone());
        engine.keep_through_crash(keep.clone());
        Self {
            keep,
            engine,
            identity,
            cluster,
        }
    }

    pub(super) fn ends(self) {
        assert!(self.engine.stop());
    }
}

pub(super) fn opened_by(place: &Place, node: Option<&str>) {
    place.record.put("v", SIZE, &[], Some("v-0"), node);
}

/// The pool cannot be read for a moment while the disk is opened, and its
/// machine is gone by the time the worker is back.
#[test]
fn a_disk_that_could_not_be_opened_is_not_served_after_the_next_crash_once_it_is_open_nowhere() {
    for (node, served) in [(Some(HERE), true), (None, false)] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        model.write(&disk, 0, &pattern(1, 4096));
        disk.flush().expect("a flush");
        // A place the opening after the crash has to read.
        let live = AnyLayer::Disk(LayerName::from("v-0"));
        let began = Instant::now();
        while place.record.places_of(&live).is_empty() {
            assert!(began.elapsed() < Duration::from_secs(20));
            thread::sleep(Duration::from_millis(10));
        }
        first.ends();

        let second = Server::boots(&place, "b", Some("a"));
        place.set_broken(true);
        assert!(second.engine.warm(&volume).is_err(), "the pool is broken");
        place.set_broken(false);
        assert_eq!(
            second.keep.worker_is_back().unwrap(),
            std::slice::from_ref(&volume)
        );
        opened_by(&place, node);
        assert!(
            second.engine.agree(&volume).expect("a word"),
            "it is not open here: nothing is left to ask"
        );
        second.ends();

        let third = Server::boots(&place, "c", Some("b"));
        match (third.engine.warm(&volume), served) {
            (Ok(disk), true) => model.check(&disk),
            (Err(EngineError::Refused { .. }), false) => {}
            (other, _) => panic!("open at {node:?}: {:?}", other.map(|_| "served")),
        }
        third.ends();
    }
}

/// The disk of a machine on its way here is opened while the worker is still
/// asked about what was kept of it: a place granted to it whose header was
/// never written can be one that the server it comes from is about to write.
#[test]
fn a_word_gives_no_stray_back_of_a_disk_that_is_held_for_a_move() {
    for writer in ["worker-1", HERE] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        first.engine.warm(&volume).expect("a volume warms");
        first.ends();

        let second = Server::boots(&place, "b", Some("a"));
        assert_eq!(
            second.keep.worker_is_back().unwrap(),
            std::slice::from_ref(&volume)
        );
        opened_by(&place, None);
        let stray = follow::held_stray(&place, HERE, "v-0");
        let disk = second
            .engine
            .warm_until_resumed(&volume)
            .expect("a held open");
        assert!(disk.held());
        opened_by(&place, Some(writer));
        assert!(second.engine.agree(&volume).expect("a word"));
        let given_back = || {
            place.record.told().contains(&Told::GivenBack {
                layer: AnyLayer::Disk(LayerName::from("v-0")),
                segments: vec![stray.clone()],
            })
        };
        assert!(!given_back(), "open at {writer}, and held here");
        second.engine.resume(&volume).expect("resumed");
        assert!(given_back(), "its writes go on here");
        second.ends();
    }
}

#[test]
fn a_word_gives_the_strays_back_of_a_disk_served_since_the_crash() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let live = AnyLayer::Disk(LayerName::from("v-0"));
    let first = Server::boots(&place, "a", None);
    first.engine.warm(&volume).expect("a volume warms");
    // The crash comes before anything is written there.
    let stray = first.cluster.segment(live.clone()).expect("a place");
    first.ends();

    let second = Server::boots(&place, "b", Some("a"));
    second.engine.warm(&volume).expect("served as it was kept");
    let given_back = || {
        place.record.told().contains(&Told::GivenBack {
            layer: live.clone(),
            segments: vec![(stray.on.clone(), stray.at)],
        })
    };
    assert_eq!(
        second.keep.worker_is_back().unwrap(),
        std::slice::from_ref(&volume)
    );
    assert!(!given_back(), "the worker has not said whose the disk is");
    assert!(second.engine.agree(&volume).expect("a word"));
    assert!(given_back());
    second.ends();
}

/// Until the worker says whose the disk is nothing goes to the pool, however
/// long that takes. The writes wait for it no more than for a worker that does
/// not answer.
#[test]
fn a_machine_writes_on_while_the_worker_has_not_said_whose_its_disk_is() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    model.write(&disk, 0, &pattern(1, 4096));
    drop(disk);
    first.ends();

    let second = Server::boots(&place, "b", Some("a"));
    let disk = second.engine.warm(&volume).expect("served as it was kept");
    let before = place.pool_snapshot();
    let began = Instant::now();
    // Many times what the log may hold beside what can still be read of it.
    for round in 2..34 {
        model.write(&disk, 0, &pattern(round, MIB as usize));
    }
    assert!(place.pool_snapshot() == before, "something is pushed");
    let stats = second.engine.log_stats(&LayerName::from("v-0"));
    let waited = stats.expect("it is open").escapes;
    assert_eq!(waited, 0, "writes waited, {:?} in all", began.elapsed());
    assert_eq!(
        second.keep.worker_is_back().unwrap(),
        std::slice::from_ref(&volume)
    );
    assert!(second.engine.agree(&volume).expect("a word"));
    model.write(&disk, MIB, &pattern(40, MIB as usize));
    assert!(second.engine.settle(Duration::from_secs(60)));
    let stats = second.engine.log_stats(&LayerName::from("v-0"));
    assert!(!stats.expect("it is open").starved, "the pool has room");
    model.check(&disk);
    drop(disk);
    second.ends();
}

/// The first opening after the crash finds a place granted to the disk with
/// nothing in it, and is refused. Until the next one the cluster takes the
/// place back and grants it to another disk.
#[test]
fn a_place_found_by_an_opening_that_was_refused_is_not_given_back_by_the_next() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let live = AnyLayer::Disk(LayerName::from("v-0"));
    let first = Server::boots(&place, "a", None);
    first.engine.warm(&volume).expect("a volume warms");
    let stray = first.cluster.segment(live.clone()).expect("a place");
    first.ends();

    let second = Server::boots(&place, "b", Some("a"));
    let folder = virtax_storage::kept_disk(&place.dir.path().join("kept"), "v");
    let blocker = folder.join("answer.next");
    std::fs::create_dir(&blocker).expect("a name that cannot be written");
    assert!(second.engine.warm(&volume).is_err(), "it cannot be kept");
    std::fs::remove_dir(&blocker).expect("the name again");
    second.keep.worker_is_back().unwrap();
    let mut state = place.record.state.lock().expect("record");
    let granted = state
        .segments
        .iter_mut()
        .find(|segment| (&segment.on, segment.at) == (&stray.on, stray.at))
        .expect("the place");
    granted.usage = Use::Held {
        by: NodeName::from("worker-1"),
        layer: AnyLayer::Disk(LayerName::from("w-0")),
    };
    drop(state);
    second.engine.warm(&volume).expect("the worker says so");
    second.engine.agree(&volume).expect("a word");
    let place_of = |told: &Told| match told {
        Told::GivenBack { segments, .. } => segments.contains(&(stray.on.clone(), stray.at)),
        _ => false,
    };
    let given_back = place.record.told().into_iter().find(place_of);
    assert_eq!(given_back, None, "it is another disk's");
    second.ends();
}

/// Its machine is gone and another server writes on in the places that this
/// one was granted, while what was written here before the crash still waits
/// for the pool.
#[test]
fn a_disk_whose_opening_was_refused_writes_nothing_into_the_pool() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    place.set_broken(true);
    model.write(&disk, 0, &pattern(1, 4096));
    disk.flush().expect("a flush");
    first.ends();
    place.set_broken(false);

    let second = Server::boots(&place, "b", Some("a"));
    let folder = virtax_storage::kept_disk(&place.dir.path().join("kept"), "v");
    let blocker = folder.join("answer.next");
    std::fs::create_dir(&blocker).expect("a name that cannot be written");
    let live = AnyLayer::Disk(LayerName::from("v-0"));
    let (before, places) = (place.pool_snapshot(), place.record.places_of(&live));
    assert!(second.engine.warm(&volume).is_err(), "it cannot be kept");
    std::fs::remove_dir(&blocker).expect("the name again");
    assert_eq!(
        second.keep.worker_is_back().unwrap(),
        std::slice::from_ref(&volume)
    );
    opened_by(&place, Some("worker-1"));
    assert!(second.engine.agree(&volume).expect("a word"));
    second.cluster.tell(Told::Dropped(volume));
    // A push that waits for the word looks again each second.
    thread::sleep(Duration::from_millis(2500));
    assert_eq!(place.record.places_of(&live), places);
    assert!(place.pool_snapshot() == before, "the pool is written");
    second.ends();
}

/// It was served here since the crash, with writes that wait for the worker's
/// word to go to the pool. The word is that another server has it, which
/// writes on in the same places, and the worker orders it given up here.
#[test]
fn a_disk_given_up_after_a_crash_writes_nothing_into_its_old_places() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    disk.write(0, &pattern(1, 4096)).expect("a write");
    assert!(first.engine.settle(Duration::from_secs(60)));
    first.ends();

    let second = Server::boots(&place, "b", Some("a"));
    let disk = second.engine.warm(&volume).expect("served as it was kept");
    disk.write(4096, &pattern(2, 4096)).expect("a write");
    disk.flush().expect("a flush");
    second.keep.worker_is_back().unwrap();
    opened_by(&place, Some("worker-1"));
    let before = place.pool_snapshot();
    assert!(second.engine.agree(&volume).is_err(), "it is another's");
    // As the orders do it.
    disk.end_waiting();
    drop(disk);
    second.engine.give_up_volume(&volume).expect("given up");
    thread::sleep(Duration::from_millis(1500));
    assert!(place.pool_snapshot() == before, "the pool is written");
    second.ends();
}

/// What it wrote until a snapshot is not whole in the pool when the worker says
/// that the disk is another server's. By the time it comes back, the places
/// that this server knew of that layer can be another disk's.
#[test]
fn a_disk_that_comes_back_is_opened_with_no_place_that_it_had_after_the_crash() {
    // The disk was open here, or its opening was refused half way.
    for open in [true, false] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        model.write(&disk, 0, &pattern(1, 4096));
        assert!(first.engine.settle(Duration::from_secs(60)));
        place.set_broken(true);
        model.write(&disk, 4096, &pattern(2, 4096));
        disk.flush().expect("a flush");
        let snapshot = first.engine.freeze(&volume, LayerName::from("v-1"));
        snapshot.expect("a snapshot");
        first.ends();
        place.set_broken(false);
        let of = |node| {
            let before = &["v-0"][..];
            place.record.put("v", SIZE, before, Some("v-1"), Some(node));
        };
        of(HERE);

        let second = Server::boots(&place, "b", Some("a"));
        let folder = virtax_storage::kept_disk(&place.dir.path().join("kept"), "v");
        let blocker = folder.join("answer.next");
        if !open {
            std::fs::create_dir(&blocker).expect("a name that cannot be written");
        }
        let disk = second.engine.warm(&volume);
        assert_eq!(disk.is_ok(), open);
        if !open {
            std::fs::remove_dir(&blocker).expect("the name again");
        }
        second.keep.worker_is_back().unwrap();
        of("worker-1");
        let before = place.pool_snapshot();
        assert_eq!(second.engine.agree(&volume).is_err(), open);
        if let Ok(disk) = disk {
            disk.end_waiting();
        }
        second.engine.give_up_volume(&volume).expect("given up");
        // A push that waits for the word looks again each second.
        thread::sleep(Duration::from_millis(2500));
        assert!(place.pool_snapshot() == before, "the pool is written");

        of(HERE);
        match second.engine.warm(&volume) {
            Ok(disk) if open => model.check(&disk),
            Err(EngineError::Refused { why, .. }) if !open => {
                assert!(why.to_string().contains("layer v-0"), "{why}");
            }
            other => panic!("open: {open}: {:?}", other.map(|_| "served")),
        }
        second.ends();
        // One that starts again knows no more than the worker says.
        let again = Server::boots(&place, "b", None);
        let disk = again.engine.warm(&volume).expect("opened by the worker");
        model.check(&disk);
        drop(disk);
        again.ends();
    }
}

/// The disk was taken over for a machine that a move brought here, and the
/// server's Linux crashed before the machine could write to it. After the crash
/// it opens with all that the server it came from had let go of, once the
/// worker says that it is here, and not before. If it is another server's by
/// then, or one wrote to it since, a machine from before the crash never gets
/// it.
#[test]
fn a_disk_taken_over_in_a_move_opens_after_a_crash_once_the_worker_has_it_here() {
    for (on, written) in [(HERE, false), ("worker-1", false), (HERE, true)] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some("worker-1"));
        let source = place.worker("worker-1");
        let disk = source.warm(&volume).expect("warm");
        for at in 0..40 {
            model.write(&disk, at * 64 * 1024, &pattern(at, 4096));
        }
        disk.flush().expect("a flush");
        let first = Server::boots(&place, "a", None);
        first.engine.follow(&volume, None).expect("a follow");
        let released = source.release(&volume, Duration::from_secs(30));
        let tail = released.expect("a release").tail;
        // The cluster agrees to the move before the disk is taken over.
        follow::switched(&place, "v-0", "worker-1", HERE);
        follow::left_at(&place, "v-0", tail.end, tail.seq);
        let taken = first.engine.take_over(&volume, &tail, true);
        let taken = taken.expect("a take over");
        assert!(taken.held());
        drop(taken);
        first.ends();
        if on != HERE || written {
            follow::switched(&place, "v-0", HERE, "worker-1");
        }
        if written {
            // The machine was brought back there, and came here once more.
            source.resume(&volume).expect("taken back");
            model.write(&disk, 0, &pattern(98, 4096));
            disk.flush().expect("a flush");
            let released = source.release(&volume, Duration::from_secs(30));
            let tail = released.expect("a release").tail;
            follow::switched(&place, "v-0", "worker-1", HERE);
            follow::left_at(&place, "v-0", tail.end, tail.seq);
        }

        let second = Server::boots(&place, "b", Some("a"));
        for _ in 0..2 {
            match second.engine.warm(&volume).map(drop) {
                Err(EngineError::Unanswered(why)) => assert!(why.contains("a move"), "{why}"),
                other => panic!("it does not wait: {other:?}"),
            }
        }
        second.keep.worker_is_back().unwrap();
        if on == HERE && !written {
            assert!(second.engine.agree(&volume).expect("a word"));
            let disk = second.engine.warm(&volume).expect("it is here");
            assert!(!disk.held());
            model.check(&disk);
            model.write(&disk, 0, &pattern(99, 4096));
            disk.flush().expect("a flush");
            model.check(&disk);
        } else {
            let refused = |why: &str| match second.engine.warm(&volume).map(drop) {
                Err(EngineError::Refused { why: said, .. }) => {
                    assert!(said.to_string().contains(why), "{said}");
                }
                other => panic!("not refused: {other:?}"),
            };
            let why = match written {
                true => "another server had it since",
                false => "server worker-1 has it open",
            };
            refused(why);
            follow::switched(&place, "v-0", "worker-1", HERE);
            refused(why);
            // An order alone opens it, as on a server that never had it.
            assert!(second.engine.agree_or_old(&volume).expect("a word"));
            let forgotten = second.engine.forget_old(&volume, Duration::from_secs(30));
            forgotten.expect("forgotten");
            let disk = second.engine.warm(&volume).expect("opened by an order");
            model.check(&disk);
        }
        second.ends();
    }
}

/// The disks are opened ahead of their machines while a worker comes back, who
/// can say that one is another server's: none is opened by that word.
#[test]
fn no_disk_is_opened_ahead_once_the_worker_is_back() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    first.engine.warm(&volume).expect("a volume warms");
    first.ends();
    for back in [true, false] {
        let next = Server::boots(&place, "a", Some("a"));
        if back {
            next.keep.worker_is_back().unwrap();
        }
        next.engine.warm_kept();
        let start = Instant::now();
        let long = Duration::from_millis(500);
        while next.engine.disk(&volume).is_none() && (!back || start.elapsed() < long) {
            assert!(start.elapsed() < Duration::from_secs(60), "not opened");
            thread::sleep(Duration::from_millis(5));
        }
        assert_eq!(next.engine.disk(&volume).is_none(), back);
        next.ends();
    }
}

/// The storage server that takes the disks over waits for the end of the one
/// before it, and the machines wait for both. One of its threads used to sleep
/// on for the rest of a second.
#[test]
fn an_engine_told_to_stop_has_no_thread_that_sleeps_on() {
    let place = Place::small();
    let engine = place.worker(HERE);
    let total = 1 << 40;
    // The drive's writes begin to wait and go on again: the thread that makes
    // room has been awake just now, and sleeps from here.
    engine.room_seen(0, 1, total);
    engine.room_seen(total, 0, total);
    thread::sleep(Duration::from_millis(50));
    let within = Duration::from_millis(700);
    assert!(engine.stop_within(within), "one is still there");
}

/// Each file and folder below `at`, how much of it is on the drive, and when it
/// was last changed.
fn everything(at: &Path) -> Vec<String> {
    use std::os::unix::fs::MetadataExt as _;
    let mut found = Vec::new();
    for entry in std::fs::read_dir(at).expect("a folder").flatten() {
        let (path, is) = (entry.path(), entry.metadata().expect("a file"));
        let changed = (is.mtime(), is.mtime_nsec());
        found.push(format!("{} {} {changed:?}", path.display(), is.blocks()));
        if is.is_dir() {
            found.extend(everything(&path));
        }
    }
    found
}

/// The segment that a log comes to next is filled by a thread of its own, which
/// the first write into a segment starts. Whoever reads the layer's folder
/// after the stop finds it as it stays.
#[test]
fn the_next_segment_of_a_log_gets_no_name_once_the_engine_has_stopped() {
    for _ in 0..5 {
        // Long enough that it is still being filled at the stop.
        let place = Place::new(512 * MIB, SIZE, SIZE);
        opened_by(&place, Some(HERE));
        let server = Server::boots(&place, "a", None);
        let disk = server.engine.warm(&VolumeName::from("v")).expect("a disk");
        disk.write(0, &pattern(1, 4096)).expect("a write");
        drop(disk);
        server.ends();
        let layers = place.dir.path().join(HERE).join("layers");
        let before = everything(&layers);
        thread::sleep(Duration::from_millis(500));
        assert_eq!(before, everything(&layers));
    }
}

/// The rest of a chunk comes from the pool after a machine's read of it is
/// answered, and is kept on the drive by threads of their own. The sleep of
/// the thread above used to give them the time for it.
#[test]
fn nothing_is_written_to_the_local_store_once_the_engine_has_stopped() {
    // A chunk is long enough here that one is still being written at the stop.
    let place = Place::new(512 * MIB, SIZE, SIZE);
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let local = place.dir.path().join(HERE);
    let written = pattern(3, SIZE as usize);
    {
        let engine = place.worker(HERE);
        let disk = engine.warm(&volume).expect("a new disk");
        disk.write(0, &written).expect("a write");
        disk.flush().expect("a flush");
        settle(&engine);
        drop(disk);
        assert!(engine.stop());
    }
    for after in [true, false] {
        std::fs::remove_dir_all(&local).expect("the store is emptied");
        let gate = Arc::new(Gated::new(place.base()));
        let engine = place.worker_on(HERE, Arc::clone(&gate) as Arc<dyn PoolIo>);
        let disk = engine.warm(&volume).expect("the disk from the pool");
        gate.hold_all_but_the_next();
        let mut read = vec![0; 4096];
        disk.read(MIB, &mut read).expect("a read");
        assert!(read == written[MIB as usize..][..4096]);
        assert!(gate.held() > 0, "the chunk came whole");
        if !after {
            gate.release();
            let mut rest = vec![0; written.len()];
            disk.read(0, &mut rest).expect("a read");
        }
        drop(disk);
        assert!(engine.stop(), "it waits for the pool");
        let before = everything(&local);
        gate.release();
        thread::sleep(Duration::from_millis(300));
        assert_eq!(
            before,
            everything(&local),
            "it came after the stop: {after}"
        );
    }
}

/// Zeroes the last `blocks` written of the log in `layer`.
fn cut_log(layer: &Path, blocks: usize) {
    let written = |of: &u32| {
        let log = std::fs::read(layer.join(of.to_string()));
        log.is_ok_and(|log| log[4096..].iter().any(|byte| *byte != 0))
    };
    let last = (0..8).rev().find(written).expect("the log");
    let path = layer.join(last.to_string());
    let mut log = std::fs::read(&path).expect("the log");
    let end = log.iter().rposition(|byte| *byte != 0).expect("a batch") / 4096 + 1;
    assert!(end > blocks + 1);
    log[(end - blocks) * 4096..end * 4096].fill(0);
    std::fs::write(path, log).expect("the log");
}

/// A server that keeps disks has each write on its drive before the pool has
/// it. The one before it kept none, and lost power took the end of its log.
/// What the pool has more can be that end, or be from before an end that was
/// lost earlier: that is not guessed, and no file has the drive's end count.
#[test]
fn a_disk_whose_log_ends_before_the_pools_after_lost_power_is_refused() {
    for (lost, frozen) in [(0, false), (2, false), (4, false), (0, true), (2, true)] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let (mut model, mut left) = (Model::new(SIZE), Model::new(SIZE));
        opened_by(&place, Some(HERE));
        let first = place.worker(HERE);
        let disk = first.warm(&volume).expect("a volume warms");
        for block in 0..8 {
            let data = pattern(block + 1, 4096);
            model.write(&disk, block * 4096, &data);
            if block < 8 - lost as u64 / 2 {
                left.wrote(block * 4096, &data);
            }
        }
        assert!(first.settle(Duration::from_secs(60)));
        if frozen {
            place.set_broken(true);
            first
                .freeze(&volume, LayerName::from("v-1"))
                .expect("frozen");
        }
        drop(disk);
        assert!(first.stop());
        place.set_broken(false);
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        if lost > 0 {
            cut_log(&layer, lost);
        }
        let had = std::fs::read(layer.join("0")).expect("the log");

        let second = Server::boots(&place, "b", None);
        let why = match second.engine.warm(&volume).map_err(|e| e.to_string()) {
            Ok(disk) if lost == 0 => {
                model.check(&disk);
                String::new()
            }
            Err(why) if lost > 0 => why,
            other => panic!(
                "{lost} lost, frozen {frozen}: {:?}",
                other.map(|_| "served")
            ),
        };
        second.ends();
        if lost == 0 {
            continue;
        }
        let ends = format!("after {} batches", 8 - lost / 2);
        for part in ["volume v", "layer v-0", &ends, "after 8 in the pool"] {
            assert!(why.contains(part), "no {part}: {why}");
        }
        assert!(std::fs::read(layer.join("0")).expect("the log") == had);

        std::fs::File::create(layer.join("own-end")).expect("a file");
        let third = Server::boots(&place, "c", None);
        assert_eq!(refused(&third), Ok(why));
        third.ends();
        assert!(std::fs::read(layer.join("0")).expect("the log") == had);
    }
}

/// What is in `folder`: each folder, and each file with its bytes. An error
/// when one goes away meanwhile.
fn read_all(folder: &Path) -> std::io::Result<BTreeMap<PathBuf, Option<Vec<u8>>>> {
    let mut all = BTreeMap::from([(folder.to_owned(), None)]);
    for entry in std::fs::read_dir(folder)? {
        let path = entry?.path();
        match path.is_dir() {
            true => all.extend(read_all(&path)?),
            false => drop(all.insert(path.clone(), Some(std::fs::read(path)?))),
        }
    }
    Ok(all)
}

/// Copies `from` as it stands at one moment, though an engine works in it: as
/// two looks one after the other find it.
fn copied(from: &Path, to: &Path) {
    let (began, mut before) = (Instant::now(), None);
    let all = loop {
        match read_all(from) {
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => before = None,
            read => {
                let now = read.expect("a folder");
                if before.as_ref() == Some(&now) {
                    break now;
                }
                before = Some(now);
            }
        }
        assert!(
            began.elapsed() < Duration::from_secs(60),
            "it does not stand still"
        );
    };
    for (path, bytes) in all {
        let to = to.join(path.strip_prefix(from).expect("in it"));
        match bytes {
            None => std::fs::create_dir_all(to).expect("a folder"),
            Some(bytes) => std::fs::write(to, bytes).expect("a file"),
        }
    }
}

/// The engine's own threads keep the places that they are granted: each time a
/// file is written beside the one that it replaces, and gets its name then.
#[test]
fn a_folder_that_files_are_put_into_is_copied_as_it_stood_at_one_moment() {
    for _ in 0..50 {
        let places = tempfile::tempdir().expect("a folder");
        let (from, to) = (places.path().join("from"), places.path().join("to"));
        let put = |name: &str, number: u32| {
            let beside = from.join(name).with_extension("next");
            std::fs::write(&beside, number.to_string()).expect("a file");
            std::fs::rename(&beside, from.join(name)).expect("its name");
        };
        std::fs::create_dir(&from).expect("a folder");
        put("second", 0);
        put("first", 0);
        let begun = std::sync::Barrier::new(2);
        thread::scope(|at_once| {
            at_once.spawn(|| {
                begun.wait();
                for number in 1..=100 {
                    put("first", number);
                    put("second", number);
                }
            });
            begun.wait();
            copied(&from, &to);
        });
        let number = |name: &str| -> u32 {
            let read = std::fs::read_to_string(to.join(name)).expect("a file");
            read.parse().expect("a number, whole")
        };
        let (first, second) = (number("first"), number("second"));
        assert!(first == second || first == second + 1, "{first} {second}");
    }
}

/// The storage server is killed while it appends a write to the log: the first
/// `cut` bytes of the batch are there, and behind them what was there before.
/// Every sector is as it was, or every one is new.
#[test]
fn a_write_that_a_kill_cuts_anywhere_in_the_log_is_there_whole_or_not_at_all() {
    const BLOCK: usize = 4096;
    let (at, len) = (BLOCK + 512, 10 * 512);
    let place = Place::small();
    let volume = VolumeName::from("v");
    let old = pattern(1, 16 * BLOCK);
    let mut new = old.clone();
    new[at..at + len].copy_from_slice(&pattern(2, len));
    let folders = [HERE, "kept"].map(|name| place.dir.path().join(name));
    let as_they_were = place.dir.path().join("as-they-were");
    let log = folders[0].join("layers").join("v-0").join("0");

    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    place.set_broken(true);
    disk.write(0, &old).expect("a write");
    for folder in &folders {
        copied(folder, &as_they_were.join(folder.file_name().unwrap()));
    }
    let before = std::fs::read(&log).expect("the log");
    disk.write(at as u64, &new[at..at + len]).expect("a write");
    let after = std::fs::read(&log).expect("the log");
    drop(disk);
    first.ends();
    place.set_broken(false);

    let begins = before.iter().zip(&after).position(|(was, is)| was != is);
    let begins = begins.expect("the batch") / BLOCK * BLOCK;
    let batch = &after[begins..begins + BLOCK + len.next_multiple_of(BLOCK)];
    assert!(batch.starts_with(b"VXLB") && before[begins..].iter().all(|byte| *byte == 0));
    // In its head: in the count, in the entry, in the data's checksum and in the
    // head's own. Then around each border of a sector or a block of the data.
    let mut cuts = vec![0, 7, 33, 49, BLOCK - 2];
    for border in [0, 512, 2560, BLOCK, len] {
        cuts.extend([BLOCK + border - 1, BLOCK + border, BLOCK + border + 1]);
    }
    cuts.push(batch.len());
    let mut whole = 0;
    // A segment that is used again has older bytes there.
    for (cut, there) in cuts.iter().flat_map(|cut| [(*cut, 0), (*cut, 0xa5)]) {
        for folder in &folders {
            std::fs::remove_dir_all(folder).expect("a folder");
            copied(&as_they_were.join(folder.file_name().unwrap()), folder);
        }
        let mut left = before.clone();
        left[begins..begins + batch.len()].fill(there);
        left[begins..begins + cut].copy_from_slice(&batch[..cut]);
        std::fs::write(&log, left).expect("the log");

        let second = Server::boots(&place, "b", Some("a"));
        let disk = second.engine.warm(&volume).expect("a volume warms");
        let mut read = vec![0; old.len()];
        disk.read(0, &mut read).expect("a read");
        assert!(read == old || read == new, "cut at {cut} before {there}");
        whole += usize::from(read == new);
        // Its machine was not answered: it is done again.
        disk.write(at as u64, &new[at..at + len]).expect("a write");
        disk.read(0, &mut read).expect("a read");
        assert!(read == new, "cut at {cut} before {there}, done again");
        drop(disk);
        second.ends();
    }
    // The whole batch, or all but some of what fills its last block.
    println!("{} cuts, {whole} of them behind the data", 2 * cuts.len());
    assert!(whole > 0 && whole < cuts.len());
}

/// The pool has nothing yet of what the machine was told is written, or only
/// the beginning, and a crash leaves this server's drive without the end of
/// it, or without all.
#[test]
fn a_disk_whose_log_ends_before_what_was_answered_is_refused() {
    for (lost, frozen) in [
        ("nothing", false),
        ("the end", false),
        ("all", false),
        ("all but what the pool has", false),
        ("nothing", true),
        ("the end", true),
        ("all", true),
    ] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        let pooled = 3 * u64::from(lost.ends_with("the pool has"));
        for block in 0..8 {
            if block == pooled {
                assert!(first.engine.settle(Duration::from_secs(60)));
                place.set_broken(true);
            }
            model.write(&disk, block * 4096, &pattern(block + 1, 4096));
        }
        if frozen {
            first
                .engine
                .freeze(&volume, LayerName::from("v-1"))
                .expect("frozen");
            model.write(&disk, 0, &pattern(9, 4096));
        }
        disk.flush().expect("a flush");
        first.ends();
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        match lost {
            "nothing" => {}
            "the end" => cut_log(&layer, 2),
            _ => std::fs::rename(&layer, place.dir.path().join("lost")).expect("the layer"),
        }
        place.set_broken(false);

        let second = Server::boots(&place, "b", Some("a"));
        match (lost, second.engine.warm(&volume).map_err(|e| e.to_string())) {
            ("nothing", Ok(disk)) => model.check(&disk),
            ("the end", Err(why)) if why.contains("and 8 were answered") => {}
            ("all but what the pool has", Err(why))
                if why.contains("after 3 batches, and 8 were answered") => {}
            ("all", Err(why)) if why.contains("after 0 batches, and 8 were answered") => {}
            (_, other) => panic!(
                "{lost} lost, frozen {frozen}: {:?}",
                other.map(|_| "served")
            ),
        }
        second.ends();
    }
}

/// What a crash took of the disk's log, of which a machine had been told that
/// eight writes are there, and the pool has none.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Lost {
    TheEnd,
    All,
    /// Of the layer before the live one, which has a write more.
    TheEndOfAFrozenOne,
    /// Of such a one what says whose log it is, and the pool has three.
    TheRecordOfAFrozenOne,
    /// Of such a one the file that says so.
    TheRecordsFileOfAFrozenOne,
}

impl Lost {
    const EACH: [Self; 5] = [
        Self::TheEnd,
        Self::All,
        Self::TheEndOfAFrozenOne,
        Self::TheRecordOfAFrozenOne,
        Self::TheRecordsFileOfAFrozenOne,
    ];

    fn is_of_a_frozen_one(self) -> bool {
        !matches!(self, Self::TheEnd | Self::All)
    }

    /// How many of the eight there are still.
    fn left(self) -> u64 {
        match self {
            Self::TheEnd | Self::TheEndOfAFrozenOne => 6,
            Self::All => 0,
            Self::TheRecordOfAFrozenOne | Self::TheRecordsFileOfAFrozenOne => 3,
        }
    }

    /// What the refusal says of it.
    fn says(self) -> &'static str {
        match self {
            Self::TheEnd | Self::TheEndOfAFrozenOne => {
                "its log ends after 6 batches, and 8 were answered: 2 are missing"
            }
            Self::All => "its log ends after 0 batches, and 8 were answered: 8 are missing",
            Self::TheRecordOfAFrozenOne | Self::TheRecordsFileOfAFrozenOne => {
                "its record does not name this layer"
            }
        }
    }
}

/// The cluster's record of the disk, open at `node`.
fn recorded(place: &Place, lost: Lost, node: Option<&str>) {
    match lost.is_of_a_frozen_one() {
        true => place.record.put("v", SIZE, &["v-0"], Some("v-1"), node),
        false => opened_by(place, node),
    }
}

/// The server started by the crash that lost that, and what is left.
fn after_a_loss(place: &Place, lost: Lost) -> (Server, Model) {
    let volume = VolumeName::from("v");
    let mut left = Model::new(SIZE);
    opened_by(place, Some(HERE));
    let first = Server::boots(place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    place.set_broken(lost.left() != 3);
    for block in 0..8 {
        if block == 3 {
            assert!(lost.left() != 3 || first.engine.settle(Duration::from_secs(60)));
            place.set_broken(true);
        }
        let (at, data) = (block * 4096, pattern(block + 1, 4096));
        match block < lost.left() {
            true => left.write(&disk, at, &data),
            false => disk.write(at, &data).expect("a write"),
        }
    }
    if lost.is_of_a_frozen_one() {
        let frozen = first.engine.freeze(&volume, LayerName::from("v-1"));
        frozen.expect("frozen");
        left.write(&disk, 0, &pattern(9, 4096));
    }
    disk.flush().expect("a flush");
    drop(disk);
    first.ends();
    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    match lost {
        Lost::All => std::fs::remove_dir_all(&layer).expect("the layer"),
        Lost::TheRecordOfAFrozenOne => std::fs::write(layer.join("layer"), []).expect("the record"),
        Lost::TheRecordsFileOfAFrozenOne => {
            std::fs::remove_file(layer.join("layer")).expect("the record")
        }
        _ => cut_log(&layer, 4),
    }
    recorded(place, lost, Some(HERE));
    place.set_broken(false);
    (Server::boots(place, "b", Some("a")), left)
}

/// The server's own drive lost its power: what was kept in memory is gone.
fn switched_off(place: &Place, server: Server) -> Server {
    server.ends();
    std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
    std::fs::remove_file(place.dir.path().join("raised")).ok();
    Server::boots(place, "c", None)
}

/// Why the disk is not served, when it is asked for.
fn refused(server: &Server) -> Result<String, &'static str> {
    not_served(server, "v")
}

fn not_served(server: &Server, volume: &str) -> Result<String, &'static str> {
    match server.engine.warm(&VolumeName::from(volume)) {
        Err(why) => Ok(why.to_string()),
        Ok(_) => Err("served"),
    }
}

/// The store's own file, which has the list of what is refused.
pub(super) fn listed(place: &Place) -> String {
    let store = place.dir.path().join(HERE).join("store");
    std::fs::read_to_string(store).expect("the store's own file")
}

/// Whether a worker was told that the disk is not served, as it `lacks` that.
fn told_why(place: &Place, lacks: &str) -> bool {
    place
        .record
        .told()
        .iter()
        .any(|told| matches!(told, Told::Behind { why, .. } if why.contains(lacks)))
}

/// Neither the worker's word, nor a stop of the machine, nor a start of the
/// storage server or of Linux has the next opening take what is left for all.
/// A stop is told that the disk is not served, so that it stays held here and
/// no other server gets it.
#[test]
fn a_disk_whose_log_lacks_what_was_answered_is_not_served_by_itself_again() {
    let mut wrong = Vec::new();
    for lost in Lost::EACH {
        for then in [
            "nothing",
            "another storage server",
            "open here",
            "open here, a stop",
            "open nowhere",
            "open nowhere, before it was asked for",
            "open here, detached",
            "open here, switched off",
            "open nowhere, switched off",
            "open nowhere, another crash",
        ] {
            let place = Place::small();
            let volume = VolumeName::from("v");
            let (mut server, _) = after_a_loss(&place, lost);
            let lacks = lost.says();
            if !then.ends_with("before it was asked for") {
                let why = refused(&server).expect("right after the crash");
                assert!(why.contains(lacks), "{lost:?}, {then}: {why}");
                let layer = place.dir.path().join(HERE).join("layers").join("v-0");
                let has = match lost {
                    Lost::All => String::from("this server's drive has nothing of it"),
                    _ => format!(
                        "all that this server's drive has of it is in '{}'",
                        layer.display()
                    ),
                };
                assert!(why.contains(&has), "{lost:?}, {then}: {why}");
                assert_eq!(layer.exists(), lost != Lost::All, "{lost:?}, {then}");
            }
            let node = then.starts_with("open here").then_some(HERE);
            if then.starts_with("open") {
                server.keep.worker_is_back().expect("told");
                recorded(&place, lost, node);
                assert!(server.engine.agree(&volume).expect("a word"));
            }
            let mut stopped = Vec::new();
            match then.rsplit(", ").next().expect("a word") {
                "another storage server" => {
                    server.ends();
                    server = Server::boots(&place, "b", Some("a"));
                }
                "a stop" => stopped.push(server.engine.drop_volume(&volume)),
                "detached" => {
                    recorded(&place, lost, None);
                    stopped.push(server.engine.drop_volume(&volume));
                }
                "switched off" => server = switched_off(&place, server),
                "another crash" => {
                    server.ends();
                    recorded(&place, lost, Some(HERE));
                    server = Server::boots(&place, "c", Some("b"));
                    refused(&server).expect("nothing was kept of it");
                    server.keep.worker_is_back().expect("told");
                }
                _ => {}
            }
            let case = format!("{lost:?}, {then}");
            for node in [Some(HERE), None] {
                recorded(&place, lost, node);
                match refused(&server) {
                    Ok(why) if why.contains(lacks) => {}
                    other => wrong.push(format!("{case}, a start at {node:?}: {other:?}")),
                }
                stopped.push(server.engine.drop_volume(&volume));
            }
            for stopped in stopped {
                match stopped.map_err(|why| why.to_string()) {
                    Err(why) if why.contains(lacks) => {}
                    other => wrong.push(format!("{case}, a stop: {other:?}")),
                }
            }
            if !told_why(&place, lacks) {
                wrong.push(format!("{case}: the worker is not told why"));
            }
            if told_dropped(&place, &volume) {
                wrong.push(format!("{case}: the worker is told that it was let go"));
            }
            server.ends();
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
}

/// The worker hears of such a disk as soon as it is found. Its machine is
/// removed then: nothing holds the disk here any more. This server still does
/// not serve it by itself, until no disk has the layer.
#[test]
fn a_disk_whose_log_lacks_what_was_answered_is_let_go_for_a_removal() {
    for lost in Lost::EACH {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let (server, _) = after_a_loss(&place, lost);
        refused(&server).expect("right after the crash");
        assert!(told_why(&place, lost.says()), "{lost:?}");
        server.keep.worker_is_back().expect("told");
        let removed = server.engine.drop_volume_for(&volume, DropFor::Removal);
        removed.expect("a removal");
        assert!(told_dropped(&place, &volume));
        // Each worker's link is told of the disks that the list names.
        assert!(!listed(&place).contains("\"v\""), "{}", listed(&place));
        let server = switched_off(&place, server);
        let why = refused(&server).expect("a new machine with it");
        assert!(why.contains(lost.says()), "{lost:?}: {why}");
        let removed = server.engine.drop_volume_for(&volume, DropFor::Removal);
        removed.expect("a removal of that one");
        let layer = LocalLayer::Disk(LayerName::from("v-0"));
        let refused = server.engine.forget(&[layer]).expect("no disk has it");
        assert!(refused.is_empty(), "{refused:?}");
        assert!(!listed(&place).contains("v-0"), "{}", listed(&place));
        server.ends();
    }
}

/// A copy of such a disk has the same layer: it is refused as well, its worker
/// hears so, and it stays refused when the first one is let go.
#[test]
fn a_copy_of_a_disk_whose_log_lacks_what_was_answered_is_not_served_either() {
    for lost in Lost::EACH
        .into_iter()
        .filter(|lost| lost.is_of_a_frozen_one())
    {
        let place = Place::small();
        let (server, _) = after_a_loss(&place, lost);
        let (volume, copy) = (VolumeName::from("v"), VolumeName::from("w"));
        let put = |node| place.record.put("w", SIZE, &["v-0"], Some("w-0"), node);
        put(Some(HERE));
        refused(&server).expect("right after the crash");
        server.keep.worker_is_back().expect("told");
        assert!(server.engine.agree(&volume).expect("a word"));
        for _ in 0..2 {
            let why = not_served(&server, "w").expect("the copy");
            assert!(why.contains(lost.says()), "{lost:?}: {why}");
        }
        let told = place.record.told().into_iter();
        let told =
            told.filter(|told| matches!(told, Told::Behind { volume, .. } if *volume == copy));
        assert_eq!(told.count(), 1, "{lost:?}");

        let removed = server.engine.drop_volume_for(&volume, DropFor::Removal);
        removed.expect("a removal");
        let server = switched_off(&place, server);
        let why = not_served(&server, "w").expect("the copy alone");
        assert!(why.contains(lost.says()), "{lost:?}: {why}");
        server.ends();
    }
}

/// The copy was not asked for before the first disk was removed: this server
/// still knows that the layer beneath it lacks something.
#[test]
fn a_copy_asked_for_after_the_first_disk_was_removed_is_not_served_either() {
    for (lost, off) in Lost::EACH
        .into_iter()
        .filter(|lost| lost.is_of_a_frozen_one())
        .flat_map(|lost| [(lost, false), (lost, true)])
    {
        let place = Place::small();
        let (mut server, _) = after_a_loss(&place, lost);
        refused(&server).expect("right after the crash");
        server.keep.worker_is_back().expect("told");
        let volume = VolumeName::from("v");
        let removed = server.engine.drop_volume_for(&volume, DropFor::Removal);
        removed.expect("a removal");
        if off {
            server = switched_off(&place, server);
        }
        place
            .record
            .put("w", SIZE, &["v-0"], Some("w-0"), Some(HERE));
        let why = not_served(&server, "w").expect("the copy");
        assert!(why.contains(lost.says()), "{lost:?}, {off}: {why}");
        let stopped = server.engine.drop_volume(&VolumeName::from("w"));
        stopped.expect_err("a stop of its machine");
        server.ends();
    }
}

/// Where the loss of what the pool has begins on the server's drive.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum LostFrom {
    TheMiddle,
    TheFirstBatch,
    TheCheckpoint,
    TheStartOfTheServer,
    ASegmentTheLogWentOnIn,
}

impl LostFrom {
    const EACH: [Self; 5] = [
        Self::TheMiddle,
        Self::TheFirstBatch,
        Self::TheCheckpoint,
        Self::TheStartOfTheServer,
        Self::ASegmentTheLogWentOnIn,
    ];
}

/// The layer's log on the drive has zeros from `at` on.
pub(super) fn lost_from(place: &Place, at: u64) {
    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    for ordinal in at / place.segment..256 {
        let path = layer.join(ordinal.to_string());
        let Ok(mut log) = std::fs::read(&path) else {
            continue;
        };
        let keeps = at.saturating_sub(ordinal * place.segment).max(4096);
        log[keeps as usize..].fill(0);
        std::fs::write(path, log).expect("the log");
    }
}

/// The newest checkpoint of the log once there is one: it is written after the
/// push that it waits for.
fn checkpointed(server: &Server) -> u64 {
    let began = Instant::now();
    loop {
        assert!(server.engine.settle(Duration::from_secs(60)));
        match stats(&server.engine, "v-0").checkpoint {
            0 => assert!(began.elapsed() < Duration::from_secs(60), "no checkpoint"),
            at => return at,
        }
        thread::sleep(Duration::from_millis(10));
    }
}

/// Writes that were answered and are all in the pool, and the drive lost them
/// from there on. The layer is `frozen` since, and not whole in the pool.
pub(super) fn after_a_loss_of_what_the_pool_has(
    place: &Place,
    from: LostFrom,
    frozen: bool,
) -> Model {
    let volume = VolumeName::from("v");
    let mut all = Model::new(SIZE);
    opened_by(place, Some(HERE));
    let mut server = Server::boots(place, "a", None);
    let mut disk = server.engine.warm(&volume).expect("a volume warms");
    let mut lost = 0;
    if !matches!(from, LostFrom::TheMiddle | LostFrom::TheFirstBatch) {
        for at in 8..13 {
            all.write(&disk, at * MIB, &pattern(at, MIB as usize));
        }
        disk.flush().expect("a flush");
        lost = checkpointed(&server);
        assert!(
            lost > place.segment && lost % place.segment > 4096,
            "{lost}"
        );
    }
    let next = lost.next_multiple_of(place.segment);
    let next_has = || {
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        let log = std::fs::read(layer.join((next / place.segment).to_string()));
        log.is_ok_and(|log| log[4096..].iter().any(|byte| *byte != 0))
    };
    match from {
        LostFrom::TheStartOfTheServer => {
            drop(disk);
            server.ends();
            server = Server::boots(place, "a", None);
            server.keep.worker_is_back().expect("told");
            disk = server.engine.warm(&volume).expect("started again");
            lost = next;
        }
        LostFrom::ASegmentTheLogWentOnIn => {
            let mut at = 16 * MIB;
            while !next_has() {
                assert!(at < 24 * MIB, "the log goes on in the next segment");
                all.write(&disk, at, &pattern(at, MIB as usize / 4));
                disk.flush().expect("a flush");
                at += MIB / 4;
            }
            lost = next;
        }
        _ => {}
    }
    for (block, seed) in [
        (0, 40),
        (1, 41),
        (2, 42),
        (3, 43),
        (0, 44),
        (1, 45),
        (2, 46),
    ] {
        all.write(&disk, block * 4096, &pattern(seed, 4096));
    }
    disk.flush().expect("a flush");
    drop(disk);
    assert!(server.engine.settle(Duration::from_secs(60)));
    if lost == next && lost > 0 {
        assert!(next_has(), "{from:?}");
    }
    if frozen {
        place.set_broken(true);
        let frozen = server.engine.freeze(&volume, LayerName::from("v-1"));
        frozen.expect("frozen");
        recorded(place, Lost::TheEndOfAFrozenOne, Some(HERE));
    }
    server.ends();
    place.set_broken(false);
    match from {
        LostFrom::TheMiddle => {
            cut_log(&place.dir.path().join(HERE).join("layers").join("v-0"), 4);
        }
        _ => lost_from(place, lost),
    }
    all
}

/// The files of the layer on the server's drive.
fn on_the_drive(layer: &Path) -> BTreeMap<String, Vec<u8>> {
    let files = std::fs::read_dir(layer).expect("the layer");
    files
        .map(|file| file.expect("a file"))
        .map(|file| {
            let has = std::fs::read(file.path()).expect("a file");
            (file.file_name().into_string().expect("a name"), has)
        })
        .collect()
}

/// The pool has all that was answered, and more than the server's drive. The
/// refusal says how many are where. The drive's end is not gone on with, and
/// what is on the drive is left as it is. Another server has all of it.
#[test]
fn a_log_that_lacks_what_the_pool_has_is_not_gone_on_with() {
    for (from, frozen) in LostFrom::EACH
        .into_iter()
        .flat_map(|from| [(from, false), (from, true)])
    {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let case = format!("lost from {from:?}, frozen {frozen}");
        let all = after_a_loss_of_what_the_pool_has(&place, from, frozen);
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        let has = on_the_drive(&layer);
        let server = Server::boots(&place, "b", Some("a"));
        let why = refused(&server).expect(&case);
        let answered = why
            .split(" were answered")
            .next()
            .and_then(|before| before.rsplit(' ').next())
            .expect("how many were answered");
        for part in [
            format!(". The pool has {answered}. Nothing was deleted: "),
            format!("in '{}'. This build does not", layer.display()),
        ] {
            assert!(why.contains(&part), "{case}: no {part}: {why}");
        }
        server.keep.worker_is_back().expect("told");
        std::fs::File::create(layer.join("own-end")).expect("a file");
        let server = switched_off(&place, server);
        assert_eq!(refused(&server).as_ref(), Ok(&why), "{case}");
        std::fs::remove_file(layer.join("own-end")).expect("a file");
        assert!(on_the_drive(&layer) == has, "{case}");
        server.ends();
        // Nor where nothing is kept.
        let plain = place.worker(HERE);
        let store = virtax_storage::identity::Identity::open(&place.dir.path().join(HERE));
        plain.keep_identity(Arc::new(store.expect("the store").0));
        let plainly = plain.warm(&volume).map(|_| "served").unwrap_err();
        assert_eq!(plainly.to_string(), why, "{case}");
        let away = place.dir.path().join("away");
        std::fs::rename(&layer, away).expect("moved away");
        let without = plain.warm(&volume).map(|_| "served").unwrap_err();
        assert_eq!(without.to_string(), why, "{case}");
        let removed = plain.drop_volume_for(&volume, DropFor::Removal);
        removed.expect("a removal");
        assert!(plain.stop());
        if frozen {
            // Whole nowhere, so opened nowhere.
            continue;
        }
        opened_by(&place, Some("worker-1"));
        all.check(&place.worker("worker-1").warm(&volume).expect(&case));
    }
}

/// How much was answered is not known any more, and the pool has more than the
/// drive. With the layer's folder moved away the disk is opened with what the
/// pool has. What is written since is there after another start, and is what
/// another server reads.
#[test]
fn with_the_folder_moved_away_the_log_goes_on_from_the_pools_end() {
    let mut said = Vec::new();
    for (from, frozen) in LostFrom::EACH
        .into_iter()
        .flat_map(|from| [(from, false), (from, true)])
    {
        for since in 0..3 {
            let place = Place::small();
            let volume = VolumeName::from("v");
            let case = format!("lost from {from:?}, frozen {frozen}, {since} writes since");
            let mut all = after_a_loss_of_what_the_pool_has(&place, from, frozen);
            std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
            let server = Server::boots(&place, "c", None);
            let why = refused(&server).expect(&case);
            assert!(why.contains("which end is the true one"), "{case}: {why}");
            let layer = place.dir.path().join(HERE).join("layers").join("v-0");
            assert!(why.contains(&format!("'{}'", layer.display())), "{why}");
            assert!(!listed(&place).contains("v-0"), "{case}");
            let away = place.dir.path().join("away");
            std::fs::rename(&layer, away).expect("moved away");
            let disk = server.engine.warm(&volume).expect(&case);
            all.check(&disk);
            for block in 0..since {
                all.write(&disk, block * 4096, &pattern(50 + block, 4096));
            }
            disk.flush().expect("a flush");
            drop(disk);
            assert!(server.engine.settle(Duration::from_secs(60)));
            server.ends();
            let server = Server::boots(&place, "c", None);
            all.check(&server.engine.warm(&volume).expect(&case));
            assert!(server.engine.settle(Duration::from_secs(60)));
            server.ends();
            match frozen {
                true => recorded(&place, Lost::TheEndOfAFrozenOne, Some("worker-1")),
                false => opened_by(&place, Some("worker-1")),
            }
            let other = place.worker("worker-1");
            let disk = other.warm(&volume).expect(&case);
            let wrong: Vec<u64> = (0..SIZE / 4096)
                .filter(|block| {
                    let mut has = vec![0; 4096];
                    disk.read(block * 4096, &mut has).expect("a read");
                    has != all.bytes[*block as usize * 4096..][..4096]
                })
                .collect();
            said.push(format!("{case}: {wrong:?}"));
        }
    }
    assert!(said.iter().all(|case| case.ends_with(": []")), "{said:?}");
}

/// A pool that answers for the start of each segment alone.
struct ReadsFail {
    pool: Arc<dyn PoolIo>,
    segment: u64,
}

impl Through for ReadsFail {
    fn inner(&self) -> &dyn PoolIo {
        &*self.pool
    }

    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), PoolFailure> {
        match at.is_multiple_of(self.segment) {
            true => self.pool.read(at, into),
            false => Err(PoolFailure(String::from("the pool does not answer"))),
        }
    }

    fn read_then(&self, at: u64, len: usize, done: ReadDone) {
        let mut into = vec![0; len];
        done(Through::read(self, at, &mut into).map(|()| into));
    }
}

through!(ReadsFail);

/// A pool whose places do not read at the first asking, but for the start of
/// each segment.
struct FailsAtFirst {
    pool: Arc<dyn PoolIo>,
    segment: u64,
    asked: std::sync::Mutex<std::collections::BTreeSet<u64>>,
}

impl Through for FailsAtFirst {
    fn inner(&self) -> &dyn PoolIo {
        &*self.pool
    }

    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), PoolFailure> {
        let first = self.asked.lock().expect("asked").insert(at);
        match at.is_multiple_of(self.segment) || !first {
            true => self.pool.read(at, into),
            false => Err(PoolFailure(String::from("the pool does not answer"))),
        }
    }

    fn read_then(&self, at: u64, len: usize, done: ReadDone) {
        let mut into = vec![0; len];
        done(Through::read(self, at, &mut into).map(|()| into));
    }
}

through!(FailsAtFirst);

/// How far the pool goes cannot be read: the loss is noted all the same.
#[test]
fn a_log_that_lacks_what_was_answered_is_refused_though_the_pool_does_not_answer() {
    let place = Place::small();
    after_a_loss_of_what_the_pool_has(&place, LostFrom::TheMiddle, false);
    let pool = Arc::new(ReadsFail {
        pool: place.base(),
        segment: place.segment,
    });
    let server = Server::boots_on(&place, pool, "b", Some("a"));
    let why = refused(&server).expect("two are missing");
    assert!(
        why.contains("2 are missing. How many the pool has"),
        "{why}"
    );
    assert!(why.contains("the pool does not answer"), "{why}");
    let server = switched_off(&place, server);
    assert_eq!(refused(&server), Ok(why));
    server.ends();
}

/// What the server's drive does not give for a moment, all of it sound.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Unread {
    Folder,
    Record,
    FirstSegment,
    LastSegment,
}

/// Where [`unreadable`] has what was at `path` meanwhile.
fn aside(place: &Place, path: &Path) -> std::path::PathBuf {
    let name = path.file_name().and_then(|name| name.to_str());
    place
        .dir
        .path()
        .join(format!("sound-{}", name.expect("a name")))
}

/// Whatever is at `path` cannot be read, nor said to be there or not.
fn unreadable(place: &Place, path: &Path) {
    std::fs::rename(path, aside(place, path)).expect("put aside");
    std::os::unix::fs::symlink(path, path).expect("a link to itself");
    path.try_exists().expect_err("a link to itself");
}

fn reads_again(place: &Place, path: &Path) {
    std::fs::remove_file(path).expect("the link");
    std::fs::rename(aside(place, path), path).expect("put back");
}

/// Does `opens` while the files in `folder` can be read, but not which there
/// are.
fn unlisted<T>(place: &Place, folder: &Path, opens: impl FnOnce() -> T) -> T {
    with_rights(place, folder, 0o333, || {
        std::fs::read_dir(folder).expect_err("not listed");
        opens()
    })
}

/// Does `opens` while nothing in `folder` can be read or looked for.
fn unsearched<T>(place: &Place, folder: &Path, opens: impl FnOnce() -> T) -> T {
    with_rights(place, folder, 0o666, || {
        let looked = folder.join("layer").try_exists();
        looked.expect_err("not looked for");
        opens()
    })
}

/// Does `opens` while `folder` has these rights, which hold for root too, as
/// this thread is another user for the drive meanwhile.
fn with_rights<T>(place: &Place, folder: &Path, mode: u32, opens: impl FnOnce() -> T) -> T {
    use std::os::unix::fs::PermissionsExt as _;
    fn all_may(at: &Path) {
        let is = std::fs::symlink_metadata(at).expect("there");
        if is.is_symlink() {
            return;
        }
        std::fs::set_permissions(at, std::fs::Permissions::from_mode(0o777)).expect("rights");
        if is.is_dir() {
            for entry in std::fs::read_dir(at).expect("a folder") {
                all_may(&entry.expect("an entry").path());
            }
        }
    }
    /// The user again that the thread was, also when the test fails.
    struct Again(libc::uid_t);
    impl Drop for Again {
        fn drop(&mut self) {
            // SAFETY: it changes nothing but whose rights this thread has.
            unsafe { libc::setfsuid(self.0) };
        }
    }
    all_may(place.dir.path());
    let rights = |mode| std::fs::set_permissions(folder, std::fs::Permissions::from_mode(mode));
    rights(mode).expect("rights");
    // SAFETY: as above.
    let again = Again(unsafe { libc::geteuid() });
    if again.0 == 0 {
        // SAFETY: as above.
        unsafe { libc::setfsuid(65534) };
    }
    let opened = opens();
    drop(again);
    if folder.exists() {
        rights(0o777).expect("rights");
    }
    opened
}

/// A server that keeps no disks opens a disk as before: with the log on its
/// drive, also when which files that has cannot be read for a moment. What it
/// did not push yet is nowhere else.
#[test]
fn a_server_that_keeps_no_disks_reads_a_log_whose_files_it_cannot_list() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = place.worker(HERE);
    place.set_broken(true);
    let disk = first.warm(&volume).expect("a volume warms");
    for at in 0..6 {
        model.write(&disk, at * MIB, &pattern(at + 1, MIB as usize));
    }
    disk.flush().expect("a flush");
    drop(disk);
    let _ = first.stop();
    place.set_broken(false);

    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    let second = place.worker(HERE);
    let disk = unlisted(&place, &layer, || second.warm(&volume));
    model.check(&disk.expect("served"));
    assert!(second.stop());
}

/// Such a server does not put a closed log aside either when it cannot look
/// for it for a moment: the pool does not have all of it, and it is nowhere
/// else.
#[test]
fn a_server_that_keeps_no_disks_leaves_a_closed_log_that_it_cannot_look_for() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = place.worker(HERE);
    place.set_broken(true);
    let disk = first.warm(&volume).expect("a volume warms");
    for at in 0..6 {
        model.write(&disk, at * MIB, &pattern(at + 1, MIB as usize));
    }
    disk.flush().expect("a flush");
    let frozen = first.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("frozen");
    recorded(&place, Lost::TheEndOfAFrozenOne, Some(HERE));
    drop(disk);
    let _ = first.stop();
    place.set_broken(false);

    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    let had = on_the_drive(&layer);
    let second = place.worker(HERE);
    let opened = unsearched(&place, &layer, || second.warm(&volume).map(drop));
    opened.expect_err("the pool does not have it");
    assert!(layer.exists(), "it was put aside");
    let has = on_the_drive(&layer);
    let same = |file: &str| had.get(file) == has.get(file);
    assert!(same("layer") && same("0"), "it was changed");
    let disk = second.warm(&volume).expect("served");
    model.check(&disk);
    assert!(second.stop());
}

/// A store that is new to its server refuses a disk that the cluster has open
/// on that server. A server that keeps no disks does so too when it cannot look
/// into the store for a moment.
#[test]
fn a_server_that_keeps_no_disks_refuses_one_that_its_new_store_cannot_be_asked_for() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let local = place.dir.path().join(HERE);
    std::fs::create_dir_all(&local).expect("a new store");
    let (identity, _) = virtax_storage::identity::Identity::open(&local).expect("the store");
    let id = identity.id();
    let engine = place.worker(HERE);
    engine.keep_identity(Arc::new(identity));
    let known = unsearched(&place, &local.join("layers"), || {
        engine.known_store(&id, std::slice::from_ref(&volume))
    });
    assert!(known.expect("known"));
    match engine.warm(&volume) {
        Err(EngineError::Behind { .. }) => {}
        other => panic!("{:?}", other.map(|_| "served")),
    }
    let _ = engine.stop();
}

/// A server that keeps disks looks again instead, and its store stays new until
/// then.
#[test]
fn a_server_that_keeps_disks_asks_its_new_store_again() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let local = place.dir.path().join(HERE);
    std::fs::create_dir_all(&local).expect("a new store");
    virtax_storage::identity::Identity::open(&local).expect("the store");
    let server = Server::boots_unknown(&place, place.base(), "a", None);
    let id = server.identity.id();
    let volumes = std::slice::from_ref(&volume);
    let layers = local.join("layers");
    match unsearched(&place, &layers, || server.engine.known_store(&id, volumes)) {
        Err(EngineError::Io { .. }) => {}
        other => panic!("{other:?}"),
    }
    match unsearched(&place, &layers, || server.engine.warm(&volume)) {
        Err(EngineError::Io { .. }) => {}
        other => panic!("{:?}", other.map(|_| "served")),
    }
    assert!(server.identity.fresh(), "still new");
    assert!(server.engine.known_store(&id, volumes).expect("known"));
    match server.engine.warm(&volume) {
        Err(EngineError::Behind { .. }) => {}
        other => panic!("{:?}", other.map(|_| "served")),
    }
    server.ends();
}

/// A read of the drive that fails says nothing of what is there: the disk is
/// not served, and it is once the drive reads again, by the next opening, also
/// when how much was answered is not known any more. It is at once where the
/// pool has all that was answered.
#[test]
fn a_sound_disk_is_served_once_its_drive_reads_again() {
    let mut wrong = Vec::new();
    for what in [
        Unread::Folder,
        Unread::Record,
        Unread::FirstSegment,
        Unread::LastSegment,
    ] {
        for (pooled, frozen, off) in [
            (false, false, false),
            (true, false, false),
            (false, true, false),
            (true, true, false),
            (false, false, true),
            (false, true, true),
        ] {
            let case =
                format!("{what:?}, in the pool {pooled}, frozen {frozen}, switched off {off}");
            let at_once = match what {
                // The log is read from a checkpoint, behind that segment.
                Unread::Record | Unread::FirstSegment => pooled,
                Unread::Folder | Unread::LastSegment => pooled && frozen,
            };
            let place = Place::small();
            let volume = VolumeName::from("v");
            let mut model = Model::new(SIZE);
            opened_by(&place, Some(HERE));
            let first = Server::boots(&place, "a", None);
            let disk = first.engine.warm(&volume).expect("a volume warms");
            place.set_broken(!pooled);
            for at in 0..6 {
                model.write(&disk, at * MIB, &pattern(at + 1, MIB as usize));
            }
            if frozen {
                let frozen = first.engine.freeze(&volume, LayerName::from("v-1"));
                frozen.expect("frozen");
                recorded(&place, Lost::TheEndOfAFrozenOne, Some(HERE));
            }
            disk.flush().expect("a flush");
            drop(disk);
            assert!(!pooled || first.engine.settle(Duration::from_secs(60)));
            first.ends();
            place.set_broken(false);
            if off {
                std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
            }

            let layer = place.dir.path().join(HERE).join("layers").join("v-0");
            let mut segments: Vec<u32> = on_the_drive(&layer)
                .keys()
                .filter_map(|file| file.parse().ok())
                .collect();
            segments.sort_unstable();
            assert!(segments.len() > 1, "{case}: {segments:?}");
            let unread = match what {
                Unread::Folder => layer.clone(),
                Unread::Record => layer.join("layer"),
                Unread::FirstSegment => layer.join(segments[0].to_string()),
                Unread::LastSegment => layer.join(segments[segments.len() - 1].to_string()),
            };
            unreadable(&place, &unread);
            let second = Server::boots(&place, "b", (!off).then_some("a"));
            for _ in 0..2 {
                match second.engine.warm(&volume) {
                    Err(EngineError::Io { .. }) if !at_once => {}
                    Ok(_) if at_once => {}
                    other => wrong.push(format!("{case}: {:?}", other.map(|_| "served"))),
                }
            }
            if listed(&place).contains("lacking") {
                wrong.push(format!("{case}: listed"));
            }
            // Not where the layer was read from the pool in its place.
            if unread.is_symlink() {
                reads_again(&place, &unread);
            }
            match second.engine.warm(&volume) {
                Ok(disk) => model.check(&disk),
                Err(why) => wrong.push(format!("{case}, the drive reads again: {why}")),
            }
            if told_why(&place, "") {
                wrong.push(format!("{case}: a worker is told"));
            }
            second.ends();
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
}

/// The log on the drive has all that was answered and the pool has a part of
/// it. When it cannot be read which files the drive has of the log, it is not
/// taken for one that has none, which would be a short one.
#[test]
fn a_sound_disk_whose_files_cannot_be_listed_after_a_crash_is_not_a_short_one() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    for at in 0..6 {
        if at == 3 {
            assert!(first.engine.settle(Duration::from_secs(60)), "in the pool");
            place.set_broken(true);
        }
        model.write(&disk, at * MIB, &pattern(at + 1, MIB as usize));
    }
    disk.flush().expect("a flush");
    drop(disk);
    first.ends();
    place.set_broken(false);

    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    let second = Server::boots(&place, "b", Some("a"));
    let reads = format!("reading {}", layer.display());
    match unlisted(&place, &layer, || second.engine.warm(&volume)) {
        Err(EngineError::Io { what, .. }) => assert_eq!(what, reads),
        other => panic!("{:?}", other.map(|_| "served")),
    }
    assert!(!listed(&place).contains("lacking"), "{}", listed(&place));
    let disk = second.engine.warm(&volume).expect("served");
    model.check(&disk);
    drop(disk);
    second.ends();
}

/// A closed layer whose log is all in the pool, and of which the drive has no
/// more than what a crash leaves of a folder that was being made, lacks
/// nothing: the disk is served, and it is on no list. It waits when it cannot
/// be read what is in the folder.
#[test]
fn a_closed_layer_that_the_pool_has_is_served_when_its_folder_was_being_made() {
    let volume = VolumeName::from("v");
    for half_made in [false, true] {
        for listed_at_once in [true, false] {
            let case = format!("half made {half_made}, listed at once {listed_at_once}");
            let place = Place::small();
            let mut model = Model::new(SIZE);
            opened_by(&place, Some(HERE));
            let first = Server::boots(&place, "a", None);
            let disk = first.engine.warm(&volume).expect("a volume warms");
            for block in 0..8 {
                model.write(&disk, block * 4096, &pattern(block + 1, 4096));
            }
            disk.flush().expect("a flush");
            assert!(first.engine.settle(Duration::from_secs(60)));
            place.set_broken(true);
            let frozen = first.engine.freeze(&volume, LayerName::from("v-1"));
            frozen.expect("frozen");
            recorded(&place, Lost::TheEndOfAFrozenOne, Some(HERE));
            drop(disk);
            first.ends();
            place.set_broken(false);
            let layer = place.dir.path().join(HERE).join("layers").join("v-0");
            std::fs::remove_dir_all(&layer).expect("the layer");
            std::fs::create_dir(&layer).expect("the folder");
            if half_made {
                std::fs::write(layer.join("layer.new"), [1, 2, 3]).expect("half a record");
            }
            let second = Server::boots(&place, "b", Some("a"));
            if !listed_at_once {
                let reads = format!("reading {}", layer.display());
                match unlisted(&place, &layer, || second.engine.warm(&volume)) {
                    Err(EngineError::Io { what, .. }) => assert_eq!(what, reads, "{case}"),
                    other => panic!("{case}: {:?}", other.map(|_| "served")),
                }
                let left = std::fs::read_dir(&layer).expect("the folder is left");
                assert_eq!(left.count(), usize::from(half_made), "{case}");
            }
            match second.engine.warm(&volume) {
                Ok(disk) => model.check(&disk),
                Err(why) => panic!("{case}: {why}"),
            }
            assert!(!listed(&place).contains("lacking"), "{case}");
            second.ends();
        }
    }
}

/// What the drive gives of the checkpoints of a log.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Drive {
    Reads,
    Fails,
    /// Nor of anything else of that log.
    HasNothing,
}

/// The first segments of the log are cleaned away: without a checkpoint
/// nothing of it is read. The drive's is enough, or the pool's. Where neither
/// can be read for a moment the disk waits for one of them, also when how much
/// was answered is not known any more. With nothing of it on the drive it
/// waits for the pool's.
#[test]
fn a_checkpoint_that_cannot_be_read_is_not_a_short_log() {
    let mut wrong = Vec::new();
    for (off, drive, pool_fails) in [
        (false, Drive::Reads, true),
        (false, Drive::Fails, false),
        (false, Drive::Fails, true),
        (false, Drive::HasNothing, false),
        (false, Drive::HasNothing, true),
        (true, Drive::Fails, false),
        (true, Drive::Fails, true),
    ] {
        let case = format!("switched off {off}, drive {drive:?}, pool fails {pool_fails}");
        let drive_fails = drive == Drive::Fails;
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        overwrite(&mut model, &disk, 24, MIB);
        disk.flush().expect("a flush");
        drop(disk);
        checkpointed(&first);
        first.ends();
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        assert!(!layer.join("0").exists(), "nothing was cleaned away");
        if off {
            std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
        }
        let slots: Vec<_> = (0..2)
            .map(|slot| layer.join(format!("checkpoint-{slot}")))
            .filter(|slot| drive_fails && slot.exists())
            .collect();
        assert_eq!(slots.is_empty(), !drive_fails);
        slots.iter().for_each(|slot| unreadable(&place, slot));
        if drive == Drive::HasNothing {
            std::fs::remove_dir_all(&layer).expect("lost");
        }
        let pool: Arc<dyn PoolIo> = match pool_fails {
            true => Arc::new(ReadsFail {
                pool: place.base(),
                segment: place.segment,
            }),
            false => place.base(),
        };
        let server = Server::boots_on(&place, pool, "b", (!off).then_some("a"));
        let waits = drive != Drive::Reads && pool_fails;
        for _ in 0..2 {
            match server.engine.warm(&volume) {
                Ok(disk) if !waits => model.check(&disk),
                Err(EngineError::Io { .. }) if waits && drive_fails => {}
                Err(EngineError::Pool(_)) if waits && !drive_fails => {}
                other => wrong.push(format!("{case}: {:?}", other.map(|_| "served"))),
            }
        }
        if listed(&place).contains("lacking") {
            wrong.push(format!("{case}: listed"));
        }
        slots.iter().for_each(|slot| reads_again(&place, slot));
        // Without a count the ends are compared, which reads the pool.
        let needs_the_pool = off || drive == Drive::HasNothing;
        match server.engine.warm(&volume) {
            Ok(_) if !wrong.is_empty() => {}
            Ok(disk) if !(needs_the_pool && pool_fails) => model.check(&disk),
            Err(EngineError::Pool(_)) if needs_the_pool && pool_fails => {}
            other => wrong.push(format!("{case}, again: {:?}", other.map(|_| "served"))),
        }
        server.ends();
        let server = Server::boots(&place, "b", (!off).then_some("a"));
        match server.engine.warm(&volume) {
            Ok(_) if !wrong.is_empty() => {}
            Ok(disk) => model.check(&disk),
            Err(why) => wrong.push(format!("{case}, both read: {why}")),
        }
        server.ends();
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
}

/// The drive has no checkpoint of a log whose first segments are cleaned away,
/// or nothing at all of it, and how much was answered is not known. The pool's
/// checkpoint does not read at the first asking, and does at the next. The log
/// is not taken for the little that is read without it.
#[test]
fn a_checkpoint_that_reads_at_the_second_asking_does_not_make_a_log_short() {
    for drive in [Drive::Reads, Drive::HasNothing] {
        a_checkpoint_read_at_the_second_asking(drive);
    }
}

fn a_checkpoint_read_at_the_second_asking(drive: Drive) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    overwrite(&mut model, &disk, 24, MIB);
    disk.flush().expect("a flush");
    drop(disk);
    checkpointed(&first);
    first.ends();
    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    assert!(!layer.join("0").exists(), "nothing was cleaned away");
    std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
    let mut lost = 0;
    for slot in 0..2 {
        lost += u32::from(std::fs::remove_file(layer.join(format!("checkpoint-{slot}"))).is_ok());
    }
    assert!(lost > 0, "the drive had no checkpoint");
    if drive == Drive::HasNothing {
        std::fs::remove_dir_all(&layer).expect("lost");
    }
    let pool = Arc::new(FailsAtFirst {
        pool: place.base(),
        segment: place.segment,
        asked: std::sync::Mutex::default(),
    });
    let server = Server::boots_on(&place, pool, "b", None);
    // Each opening comes to places that were not asked for before.
    let mut refused = 0;
    let disk = loop {
        match server.engine.warm(&volume) {
            Ok(disk) => break disk,
            Err(EngineError::Pool(_)) if refused < 100 => refused += 1,
            Err(other) => panic!("{drive:?}, after {refused}: {other:?}"),
        }
        assert!(!listed(&place).contains("lacking"));
    };
    model.check(&disk);
    assert!(refused > 0, "the pool did not answer at first");
    drop(disk);
    server.ends();
}

/// An older release left the newer checkpoint of a log and an older one in two
/// places for the same, and the one that opens the disk gives one of them back.
/// A pool that does not read at the first asking does not have it give back
/// the newer one: the disk waits.
#[test]
fn of_two_checkpoints_none_is_given_back_while_one_does_not_read() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    written_through_checkpoints(&first.engine, &mut model, &disk, 2, 10);
    let (older, newer) = first
        .engine
        .checkpoint_slot_twice(&volume, virtax_storage::engine::Twice::Newer)
        .expect("a second place");
    written_through_checkpoints(&first.engine, &mut model, &disk, 1, 40);
    settle(&first.engine);
    drop(disk);
    first.ends();
    let told = place.record.told().len();
    let pool = Arc::new(FailsAtFirst {
        pool: place.base(),
        segment: place.segment,
        asked: std::sync::Mutex::default(),
    });
    let server = Server::boots_on(&place, pool, "b", Some("a"));
    let mut waited = 0;
    let disk = loop {
        match server.engine.warm(&volume) {
            Ok(disk) => break disk,
            Err(EngineError::Pool(_)) if waited < 100 => waited += 1,
            Err(other) => panic!("after {waited}: {other:?}"),
        }
        assert_eq!(given_back_since(&place, told), Vec::new(), "it waits");
        assert!(!listed(&place).contains("lacking"));
    };
    model.check(&disk);
    assert!(server.engine.agree(&volume).expect("a word"));
    let given = given_back_since(&place, told);
    assert!(!given.contains(&newer), "the newer one: {given:?}");
    assert!(given.contains(&older), "the older one stays: {given:?}");
    assert!(waited > 0, "the pool did not read at first");
    drop(disk);
    server.ends();
}

/// The pool gives nothing at all after the crash. What the drive has is not
/// held against the disk, which is served as soon as the pool answers.
#[test]
fn a_pool_that_gives_nothing_after_a_crash_has_no_sound_disk_listed() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    overwrite(&mut model, &disk, 24, MIB);
    disk.flush().expect("a flush");
    drop(disk);
    checkpointed(&first);
    first.ends();
    place.set_broken(true);
    let server = Server::boots(&place, "b", Some("a"));
    // virtax reads the header of each place of a disk that it opens.
    match server.engine.warm(&volume) {
        Err(EngineError::Pool(_)) => {}
        other => panic!("{:?}", other.map(|_| "served")),
    }
    assert!(
        !listed(&place).contains("lacking"),
        "the pool gives nothing"
    );
    assert!(!told_why(&place, ""), "the pool gives nothing");
    place.set_broken(false);
    model.check(&server.engine.warm(&volume).expect("the pool answers"));
    server.ends();
}

/// Of a machine's two disks one lacks something. The other is served, and a
/// stop brings all of it to the pool, for whichever server opens it then.
#[test]
fn a_sound_disk_beside_one_that_lacks_something_loses_nothing() {
    let place = Place::small();
    let (short, sound) = (VolumeName::from("v"), VolumeName::from("x"));
    opened_by(&place, Some(HERE));
    place.record.put("x", SIZE, &[], Some("x-0"), Some(HERE));
    let first = Server::boots(&place, "a", None);
    place.set_broken(true);
    let mut has = Model::new(SIZE);
    let lacks = first.engine.warm(&short).expect("a volume warms");
    let disk = first.engine.warm(&sound).expect("a volume warms");
    for block in 0..8 {
        let data = pattern(block + 1, 4096);
        lacks.write(block * 4096, &data).expect("a write");
        has.write(&disk, block * 4096, &data);
    }
    lacks.flush().expect("a flush");
    disk.flush().expect("a flush");
    drop((lacks, disk));
    first.ends();
    place.set_broken(false);
    cut_log(&place.dir.path().join(HERE).join("layers").join("v-0"), 4);

    let server = Server::boots(&place, "b", Some("a"));
    has.check(&server.engine.warm(&sound).expect("the sound one"));
    refused(&server).expect("two are missing");
    server.keep.worker_is_back().expect("told");
    let stopped = server.engine.drop_volume(&short);
    stopped.expect_err("the short one stays here");
    server.engine.drop_volume(&sound).expect("a stop");
    assert!(told_dropped(&place, &sound) && !told_dropped(&place, &short));
    let told = place.record.told();
    let frozen = told.iter().find_map(|told| match told {
        Told::Frozen { volume, live } if *volume == sound => Some(live.clone()),
        _ => None,
    });
    let live = frozen.expect("what it has is frozen");
    let (chain, live) = (["x-0"], Some(live.as_str()));
    place.record.put("x", SIZE, &chain, live, Some("worker-1"));
    refused(&server).expect("two are missing");
    server.ends();
    let other = place.worker("worker-1");
    has.check(&other.warm(&sound).expect("on another server"));
}

/// While this storage server did not run, another server had the disk, without
/// what this one had not yet brought to the pool, and made the layer whole. Its
/// machine went on there: an order opens it as it was left, and nothing else.
#[test]
fn a_disk_with_a_layer_made_whole_elsewhere_is_opened_by_an_order_alone() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    for block in 0..8 {
        if block == 3 {
            assert!(first.engine.settle(Duration::from_secs(60)));
            place.set_broken(true);
        }
        let block = block * 4096;
        disk.write(block, &pattern(1, 4096)).expect("a write");
    }
    disk.flush().expect("a flush");
    first.ends();
    place.set_broken(false);

    opened_by(&place, Some("worker-1"));
    let other = place.worker("worker-1");
    other.warm(&volume).expect("the other server has it");
    let frozen = other.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a snapshot");
    assert!(other.settle(Duration::from_secs(60)));
    assert!(other.stop());

    let before = &["v-0"][..];
    place.record.put("v", SIZE, before, Some("v-1"), Some(HERE));
    let second = Server::boots(&place, "a", None);
    let why = second.engine.warm(&volume).map(|_| "served").unwrap_err();
    assert!(why.to_string().contains("another server had it"), "{why}");
    assert!(second.engine.agree_or_old(&volume).expect("a word"));
    let within = Duration::from_secs(30);
    let forgotten = second.engine.forget_old(&volume, within);
    forgotten.expect("forgotten");
    let disk = second.engine.warm(&volume).expect("opened by an order");
    let mut read = vec![0; 4 * 4096];
    disk.read(0, &mut read).expect("a read");
    assert_eq!(read[..4096], pattern(1, 4096));
    assert_eq!(read[3 * 4096..], [0; 4096], "never in the pool");
    drop(disk);
    second.ends();
}

/// The storage server closes the newest part of a disk's log, the cluster never
/// hears of it, and the machine writes on. The storage server ends then, and
/// the one of boot `now` opens the disk, from what was kept or, once the worker
/// is `back`, as the worker says. Answers what it reads where the machine wrote
/// after that. What was written before is there in each case.
fn what_was_written_after_an_unheard_freeze(
    now: &str,
    crashed: Option<&str>,
    back: bool,
) -> Vec<u8> {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    disk.write(0, &pattern(1, 4096)).expect("a write");
    disk.flush().expect("a flush");
    let frozen = first.engine.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze");
    disk.write(4096, &pattern(2, 4096)).expect("a write");
    disk.flush().expect("a flush");
    drop(disk);
    first.ends();

    let next = Server::boots(&place, now, crashed);
    if back {
        next.keep.worker_is_back().expect("told");
    }
    let disk = next.engine.warm(&volume).expect("the disk is served");
    let mut read = vec![0; 2 * 4096];
    disk.read(0, &mut read).expect("a read");
    assert_eq!(read[..4096], pattern(1, 4096));
    drop(disk);
    next.ends();
    read.split_off(4096)
}

#[test]
fn a_write_after_a_freeze_that_the_cluster_did_not_hear_of_is_there_after_a_crash_of_linux() {
    let read = what_was_written_after_an_unheard_freeze("b", Some("a"), false);
    assert_eq!(read, pattern(2, 4096));
}

#[test]
fn a_write_after_a_freeze_that_the_cluster_did_not_hear_of_is_there_when_the_storage_server_alone_starts_again()
 {
    let read = what_was_written_after_an_unheard_freeze("a", None, false);
    assert_eq!(read, pattern(2, 4096));
}

/// One file that says which layer follows another cannot be read. It can be of any
/// disk. What was kept names each disk's layers, so none stays closed for it.
#[test]
fn after_a_crash_a_link_that_cannot_be_read_keeps_no_disk_closed() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    disk.write(0, &pattern(1, 4096)).expect("a write");
    drop(disk);
    first.ends();
    let other = place.dir.path().join(HERE).join("layers").join("w-1");
    std::fs::create_dir_all(&other).expect("a folder");
    std::os::unix::fs::symlink("follows", other.join("follows")).expect("a link to itself");

    let next = Server::boots(&place, "b", Some("a"));
    let disk = next.engine.warm(&volume).expect("the disk is served");
    let mut read = vec![0; 4096];
    disk.read(0, &mut read).expect("a read");
    assert_eq!(read, pattern(1, 4096));
    drop(disk);
    next.ends();
}

/// What was kept for a crash is put aside then.
#[test]
fn a_write_after_a_freeze_that_the_cluster_did_not_hear_of_is_there_after_a_usual_restart() {
    let read = what_was_written_after_an_unheard_freeze("c", None, false);
    assert_eq!(read, pattern(2, 4096));
}

/// Linux crashed, and nothing opened the disk from what was kept before the
/// worker was back.
#[test]
fn a_write_after_a_freeze_that_the_cluster_did_not_hear_of_is_there_when_a_comeback_did_not_open_the_disk()
 {
    let read = what_was_written_after_an_unheard_freeze("b", Some("a"), true);
    assert_eq!(read, pattern(2, 4096));
}

/// A gap that is known and open: docs/LIMITS.md, "a disk can be refused with a
/// reason that is not true". A live move had brought the disk here before a
/// freeze that the cluster did not hear of. The storage server alone starts
/// again, or Linux crashed and the disk was not opened before the worker was
/// back. The refusal is wrong. An opening that is ordered after it has the write.
#[test]
fn known_gap_a_disk_that_a_move_brought_here_is_called_anothers_after_an_unheard_freeze() {
    for (now, crashed, stopped) in [
        ("a", None, false),
        ("a", None, true),
        ("b", Some("a"), false),
        ("b", Some("a"), true),
    ] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        for block in [0, 2, 3] {
            disk.write(block * 4096, &pattern(1, 4096))
                .expect("a write");
        }
        disk.flush().expect("a flush");
        // The server before this one had left it here with that much.
        super::follow::left_at(&place, "v-0", 3 * 4096, 3);
        let frozen = first.engine.freeze(&volume, LayerName::from("v-1"));
        frozen.expect("a freeze");
        disk.write(4096, &pattern(2, 4096)).expect("a write");
        disk.flush().expect("a flush");
        drop(disk);
        first.ends();

        let next = Server::boots(&place, now, crashed);
        next.keep.worker_is_back().expect("told");
        let opened = next.engine.warm(&volume).map(|disk| {
            let mut read = vec![0; 4096];
            disk.read(4096, &mut read).expect("a read");
            read == pattern(2, 4096)
        });
        let why = opened.expect_err("true: with the write, false: without it");
        assert!(why.to_string().contains("another server had it"), "{why}");
        assert!(next.engine.agree_or_old(&volume).expect("a word"));
        // Its machine is stopped and started, or the worker orders it again.
        if stopped {
            next.engine.drop_volume(&volume).expect("let go");
            opened_by(&place, None);
        }
        let forgotten = next.engine.forget_old(&volume, Duration::from_secs(30));
        forgotten.expect("forgotten");
        let disk = next.engine.warm(&volume).expect("opened by an order");
        let mut read = vec![0; 4096];
        disk.read(4096, &mut read).expect("a read");
        assert_eq!(read, pattern(2, 4096));
        drop(disk);
        next.ends();
    }
}

/// An opening whose last step failed left this server's copy of a log held
/// aside, and it has more than the pool. While it cannot be told whether there
/// is such a copy, the disk is not opened from the pool, and nothing says that
/// its log is short. The next start puts the copy back.
#[test]
fn a_copy_held_aside_that_cannot_be_looked_for_is_not_taken_for_none() {
    let mut wrong = Vec::new();
    for crashed in [true, false] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = Model::new(SIZE);
        opened_by(&place, Some(HERE));
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        for block in 0..8 {
            if block == 3 {
                assert!(first.engine.settle(Duration::from_secs(60)));
                place.set_broken(true);
            }
            model.write(&disk, block * 4096, &pattern(block + 1, 4096));
        }
        disk.flush().expect("a flush");
        drop(disk);
        first.ends();
        place.set_broken(false);
        let (boot, before) = match crashed {
            true => ("b", Some("a")),
            false => {
                std::fs::remove_dir_all(place.dir.path().join("kept")).expect("kept in memory");
                ("c", None)
            }
        };

        let server = Server::boots(&place, boot, before);
        let layers = place.dir.path().join(HERE).join("layers");
        let held = layers.join("%held").join("v-0");
        std::fs::create_dir_all(layers.join("%held")).expect("a folder");
        std::fs::rename(layers.join("v-0"), &held).expect("held aside");
        unreadable(&place, &held);
        match refused(&server) {
            Ok(why) if why.contains(&format!("looking for {}", held.display())) => {}
            other => wrong.push(format!("crashed {crashed}, not looked for: {other:?}")),
        }
        if listed(&place).contains("v-0") {
            wrong.push(format!("crashed {crashed}: {}", listed(&place)));
        }
        reads_again(&place, &held);
        match refused(&server) {
            Ok(why) if why.contains("is held aside by an open that did not finish") => {}
            other => wrong.push(format!("crashed {crashed}, looked for: {other:?}")),
        }
        server.ends();

        let again = Server::boots(&place, boot, before);
        match again.engine.warm(&volume) {
            Ok(disk) => {
                let mut read = vec![0; 8 * 4096];
                disk.read(0, &mut read).expect("a read");
                if read != model.bytes[..8 * 4096] {
                    wrong.push(format!("crashed {crashed}: opened without all"));
                }
            }
            Err(why) => wrong.push(format!("crashed {crashed}, started again: {why}")),
        }
        again.ends();
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
}

/// How the storage server went away once the unplug of a disk was asked for.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Went {
    LinuxCrashed,
    /// The pool does not answer while the next Linux opens the disks.
    LinuxCrashedPoolAway,
    KilledAlone,
}

/// A block is flushed, the pool has nothing of it yet, and the disk is
/// unplugged. The storage server goes away, and the next one lets the disk go.
/// Whether another server then reads the block. `open`: where the storage
/// server is told that the disk is open. From the ask for the unplug on the
/// cluster's record has it open nowhere, and this server as the one that still
/// holds it. The worker answers with that one (`State::volume` in
/// worker/bin/src/state.rs), so it is this server until the disk is let go.
/// `frozen`: a copy of the disk was asked for after the flush.
fn the_next_server_has_what_was_flushed(went: Went, frozen: bool, open: Option<&str>) -> bool {
    let place = Place::small();
    let volume = VolumeName::from("v");
    opened_by(&place, Some(HERE));
    let first = Server::boots(&place, "a", None);
    let disk = first.engine.warm(&volume).expect("a volume warms");
    if went == Went::LinuxCrashedPoolAway {
        // A disk of which the pool has nothing opens without the pool.
        disk.write(4096, &pattern(2, 4096)).expect("a write");
        disk.flush().expect("a flush");
        assert!(first.engine.settle(Duration::from_secs(60)));
    }
    place.set_broken(true);
    let before = place.pool.written_bytes();
    disk.write(0, &pattern(1, 4096)).expect("a write");
    disk.flush().expect("a flush");
    let mut chain = vec!["v-0".to_owned()];
    if frozen {
        let copied = first.engine.freeze(&volume, LayerName::from("v-1"));
        copied.expect("a copy freezes the live layer");
        chain.push("v-1".to_owned());
    }
    drop(disk);
    let recorded = |chain: &[String], open: Option<&str>| {
        let (live, frozen) = chain.split_last().expect("a live layer");
        let frozen: Vec<&str> = frozen.iter().map(String::as_str).collect();
        place.record.put("v", SIZE, &frozen, Some(live), open);
    };
    recorded(&chain, open);
    first.ends();
    let written = place.pool.written_bytes();
    assert_eq!(written, before, "the pool has nothing of the block yet");

    place.set_broken(went == Went::LinuxCrashedPoolAway);
    let next = match went {
        Went::KilledAlone => Server::boots(&place, "a", None),
        _ => Server::boots(&place, "b", Some("a")),
    };
    if next.keep.raised() {
        next.engine.warm_kept();
        let until = Instant::now() + Duration::from_secs(2);
        while next.engine.disk(&volume).is_none() && Instant::now() < until {
            thread::sleep(Duration::from_millis(5));
        }
    }
    for asked in next.keep.worker_is_back().expect("told") {
        next.engine.agree(&asked).expect("a word");
    }
    place.set_broken(false);
    let told_before = place.record.told().len();
    next.engine.drop_volume(&volume).expect("let go");
    for told in &place.record.told()[told_before..] {
        if let Told::Frozen { live, .. } = told {
            chain.push(live.as_str().to_owned());
        }
    }
    next.ends();

    // The cluster records a frozen layer without a place in the pool as empty.
    let live = chain.pop().expect("a live layer");
    chain.retain(|layer| {
        let layer = AnyLayer::Disk(LayerName::from(layer.as_str()));
        !place.record.places_of(&layer).is_empty()
    });
    chain.push(live);
    recorded(&chain, Some("worker-1"));
    let other = place.worker("worker-1");
    let disk = other.warm(&volume).expect("the next server has it");
    let mut read = vec![0; 4096];
    disk.read(0, &mut read).expect("a read");
    read == pattern(1, 4096)
}

/// The same with the record as an unplug leaves it.
fn what_was_flushed_before_an_unplug_is_on_the_next_server(went: Went, frozen: bool) {
    assert!(
        the_next_server_has_what_was_flushed(went, frozen, Some(HERE)),
        "what was flushed is not on the next server"
    );
}

#[test]
fn an_unplugged_disk_keeps_what_was_flushed_through_a_crash_of_linux() {
    what_was_flushed_before_an_unplug_is_on_the_next_server(Went::LinuxCrashed, false);
}

#[test]
fn an_unplugged_disk_with_a_copy_keeps_what_was_flushed_through_a_crash_of_linux() {
    what_was_flushed_before_an_unplug_is_on_the_next_server(Went::LinuxCrashed, true);
}

#[test]
fn an_unplugged_disk_keeps_what_was_flushed_when_the_storage_server_alone_is_killed() {
    what_was_flushed_before_an_unplug_is_on_the_next_server(Went::KilledAlone, false);
}

#[test]
fn an_unplugged_disk_with_a_copy_keeps_what_was_flushed_when_the_storage_server_alone_is_killed() {
    what_was_flushed_before_an_unplug_is_on_the_next_server(Went::KilledAlone, true);
}

#[test]
fn an_unplugged_disk_keeps_what_was_flushed_when_the_pool_is_away_after_a_crash_of_linux() {
    what_was_flushed_before_an_unplug_is_on_the_next_server(Went::LinuxCrashedPoolAway, false);
}

/// A storage server that is told that a disk is open nowhere lets it go as it
/// is, without what the pool does not have yet. An unplug alone does not lead
/// there: the worker says that the disk is open here until it is let go.
#[test]
fn a_disk_said_to_be_open_nowhere_is_let_go_without_what_the_pool_lacks() {
    let went = Went::KilledAlone;
    assert!(!the_next_server_has_what_was_flushed(went, false, None));
}
