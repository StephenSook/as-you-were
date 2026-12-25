//! Disks kept through a crash of the server's Linux: what the engine does with
//! them until, and once, the worker says whose they are.

use super::*;

use virtax_storage::keep::{Keep, Kept};

pub(super) const SIZE: u64 = 64 * MIB;
pub(super) const HERE: &str = "worker-0";

pub(super) struct Server {
    pub(super) keep: Arc<Keep>,
    pub(super) engine: Arc<Engine>,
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
        identity.known(&identity.id()).expect("the store is known");
        engine.keep_identity(Arc::new(identity));
        engine.keep_through_crash(keep.clone());
        Self {
            keep,
            engine,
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

/// The rest of a chunk comes from the pool after a machine's read of it is
/// answered, and is kept on the drive by threads of their own. The sleep of
/// the thread above used to give them the time for it.
#[test]
fn nothing_is_written_to_the_local_store_once_the_engine_has_stopped() {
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
/// lost earlier: that is not guessed.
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

        // As the refusal says it.
        let word = why.rsplit('\'').nth(1).expect(&why);
        std::fs::File::create(word).expect(&why);
        for life in ["c", "d"] {
            let next = Server::boots(&place, life, None);
            let disk = next.engine.warm(&volume).expect("the drive's end counts");
            left.check(&disk);
            left.write(&disk, 0, &pattern(9, 4096));
            assert!(next.engine.settle(Duration::from_secs(60)));
            drop(disk);
            next.ends();
        }
    }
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
}

impl Lost {
    const EACH: [Self; 4] = [
        Self::TheEnd,
        Self::All,
        Self::TheEndOfAFrozenOne,
        Self::TheRecordOfAFrozenOne,
    ];

    fn is_of_a_frozen_one(self) -> bool {
        matches!(self, Self::TheEndOfAFrozenOne | Self::TheRecordOfAFrozenOne)
    }

    /// How many of the eight there are still.
    fn left(self) -> u64 {
        match self {
            Self::TheEnd | Self::TheEndOfAFrozenOne => 6,
            Self::All => 0,
            Self::TheRecordOfAFrozenOne => 3,
        }
    }

    /// What the refusal says of it.
    fn says(self) -> &'static str {
        match self {
            Self::TheEnd | Self::TheEndOfAFrozenOne => {
                "its log ends after 6 batches, and 8 were answered: 2 are missing"
            }
            Self::All => "its log ends after 0 batches, and 8 were answered: 8 are missing",
            Self::TheRecordOfAFrozenOne => "its record does not name this layer",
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
    place.set_broken(lost != Lost::TheRecordOfAFrozenOne);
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
fn listed(place: &Place) -> String {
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

/// The refusal names a file. With it there when the storage server starts, the
/// disk is served as its log is, once, and what is answered from then on counts.
#[test]
fn a_person_can_take_what_is_left_of_a_log_that_lacks_what_was_answered() {
    for lost in Lost::EACH {
        for off in [false, true] {
            let place = Place::small();
            let volume = VolumeName::from("v");
            let case = format!("{lost:?}, switched off: {off}");
            let (mut server, mut left) = after_a_loss(&place, lost);
            // One from before is not a word on this loss.
            let word = place.dir.path().join(HERE).join("layers").join("v-0");
            std::fs::create_dir_all(&word).expect("a folder");
            let word = word.join("own-end");
            std::fs::File::create(&word).expect("a word");
            let why = refused(&server).expect("right after the crash");
            assert!(
                why.contains(&format!("'{}'", word.display())),
                "{case}: {why}"
            );
            assert!(!word.exists(), "{case}");
            server.keep.worker_is_back().expect("told");
            if off {
                server = switched_off(&place, server);
            }

            std::fs::create_dir_all(word.parent().expect("a folder")).expect("a folder");
            std::fs::File::create(&word).expect("a word");
            refused(&server).expect("the storage server is not started again yet");
            server.ends();
            let now = if off { "c" } else { "b" };
            server = Server::boots(&place, now, None);
            let disk = server.engine.warm(&volume).expect(&case);
            left.check(&disk);
            assert!(!word.exists(), "{case}: it counts once");
            assert!(server.engine.settle(Duration::from_secs(60)));
            place.set_broken(true);
            for block in 20..24 {
                left.write(&disk, block * 4096, &pattern(block, 4096));
            }
            disk.flush().expect("a flush");
            drop(disk);
            server.ends();

            let live = match lost.is_of_a_frozen_one() {
                true => "v-1",
                false => "v-0",
            };
            cut_log(&place.dir.path().join(HERE).join("layers").join(live), 2);
            place.set_broken(false);
            let again = Server::boots(&place, now, None);
            let why = refused(&again).expect("another loss");
            assert!(why.contains(": 1 are missing"), "{case}: {why}");
            again.ends();
        }
    }
}

/// What a machine is answered after a person took what was left is counted from
/// there, not from what it had been answered before the loss: with one more
/// the log can still be shorter than that, and is whole.
#[test]
fn after_a_persons_word_a_log_is_held_against_what_was_answered_since() {
    for lost in Lost::EACH {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let (server, mut left) = after_a_loss(&place, lost);
        refused(&server).expect("right after the crash");
        server.keep.worker_is_back().expect("told");
        let layers = place.dir.path().join(HERE).join("layers");
        std::fs::create_dir_all(layers.join("v-0")).expect("a folder");
        std::fs::File::create(layers.join("v-0").join("own-end")).expect("a word");
        server.ends();
        // The word is taken by the Linux that has the counts of before.
        let mut server = Server::boots(&place, "b", Some("a"));
        for (now, before) in [("c", "b"), ("d", "c")] {
            let disk = server.engine.warm(&volume);
            let disk = disk.unwrap_or_else(|why| panic!("{lost:?}, before {now}: {why}"));
            left.check(&disk);
            place.set_broken(true);
            let more: &[u64] = match now {
                "c" => &[120],
                _ => &[121, 122],
            };
            for block in more {
                left.write(&disk, block * 4096, &pattern(*block, 4096));
            }
            disk.flush().expect("a flush");
            drop(disk);
            server.ends();
            if now == "d" {
                let live = match lost.is_of_a_frozen_one() {
                    true => "v-1",
                    false => "v-0",
                };
                cut_log(&layers.join(live), 2);
            }
            place.set_broken(false);
            server = Server::boots(&place, now, Some(before));
        }
        let why = refused(&server).expect("the second one is lost");
        assert!(why.contains(": 1 are missing"), "{lost:?}: {why}");
        server.ends();
    }
}

/// Eight answered writes, all in the pool, and the drive lost the last two:
/// all of them, and what the drive has. Before them, if it says so, as much
/// `more` as has the last checkpoint in the middle of a segment.
fn after_a_loss_of_what_the_pool_has(place: &Place, frozen: bool, more: bool) -> (Model, Model) {
    let volume = VolumeName::from("v");
    let (mut all, mut left) = (Model::new(SIZE), Model::new(SIZE));
    opened_by(place, Some(HERE));
    let server = Server::boots(place, "a", None);
    let disk = server.engine.warm(&volume).expect("a volume warms");
    if more {
        for at in 8..13 {
            let data = pattern(at, MIB as usize);
            all.write(&disk, at * MIB, &data);
            left.wrote(at * MIB, &data);
        }
        disk.flush().expect("a flush");
        assert!(server.engine.settle(Duration::from_secs(60)));
        let checkpoint = stats(&server.engine, "v-0").checkpoint;
        assert!(checkpoint > place.segment && checkpoint % place.segment > 4096);
    }
    for block in 0..8 {
        let data = pattern(block + 1, 4096);
        all.write(&disk, block * 4096, &data);
        if block < 6 {
            left.wrote(block * 4096, &data);
        }
    }
    disk.flush().expect("a flush");
    drop(disk);
    assert!(server.engine.settle(Duration::from_secs(60)));
    if frozen {
        place.set_broken(true);
        let frozen = server.engine.freeze(&volume, LayerName::from("v-1"));
        frozen.expect("frozen");
        place
            .record
            .put("v", SIZE, &["v-0"], Some("v-1"), Some(HERE));
    }
    server.ends();
    place.set_broken(false);
    cut_log(&place.dir.path().join(HERE).join("layers").join("v-0"), 4);
    (all, left)
}

/// The refusal says how far the pool goes, and a person can take either: with
/// the layer's folder moved away the pool's end, with all that was answered,
/// or else the drive's.
#[test]
fn a_log_that_lacks_what_the_pool_has_can_be_taken_from_either() {
    for (frozen, off, the_pools) in [false, true]
        .into_iter()
        .flat_map(|frozen| [(frozen, false), (frozen, true)])
        .flat_map(|(frozen, off)| [(frozen, off, false), (frozen, off, true)])
    {
        let place = Place::small();
        let case = format!("frozen {frozen}, switched off {off}, the pool's {the_pools}");
        let (all, left) = after_a_loss_of_what_the_pool_has(&place, frozen, false);
        let mut server = Server::boots(&place, "b", Some("a"));
        let why = refused(&server).expect("two are missing");
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        let pool = format!(
            "{}. The pool has 8: to take those, move the folder '{}' away",
            Lost::TheEnd.says(),
            layer.display()
        );
        assert!(why.contains(&pool), "{case}: {why}");
        server.keep.worker_is_back().expect("told");
        if off {
            server = switched_off(&place, server);
            assert_eq!(refused(&server).as_ref(), Ok(&why), "{case}");
        }
        if the_pools {
            std::fs::rename(&layer, place.dir.path().join("away")).expect("moved away");
            std::fs::create_dir(&layer).expect("a folder");
        }
        std::fs::File::create(layer.join("own-end")).expect("a word");
        server.ends();
        let server = Server::boots(&place, if off { "c" } else { "b" }, None);
        let disk = server.engine.warm(&VolumeName::from("v")).expect(&case);
        match the_pools {
            true => all.check(&disk),
            false => left.check(&disk),
        }
        assert!(!listed(&place).contains("v-0"), "{case}");
        drop(disk);
        server.ends();
    }
}

/// What is written after a person took the drive's end is in the pool for
/// another server, with a stop here and without one, also where the pool had
/// more than the drive.
#[test]
fn what_is_written_after_the_drives_end_was_taken_is_there_for_another_server() {
    let mut said = Vec::new();
    for (pool_has_more, more, frozen, stopped) in [
        (false, false, false, false),
        (false, false, false, true),
        (true, false, false, false),
        (true, false, false, true),
        (true, true, false, false),
        (true, true, false, true),
        (true, false, true, false),
        (true, false, true, true),
        (true, true, true, false),
        (true, true, true, true),
    ] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let case = format!(
            "the pool has more {pool_has_more}, {more}, frozen {frozen}, stopped {stopped}"
        );
        let (server, mut left) = match pool_has_more {
            true => {
                let left = after_a_loss_of_what_the_pool_has(&place, frozen, more).1;
                (Server::boots(&place, "b", Some("a")), left)
            }
            false => after_a_loss(&place, Lost::TheEnd),
        };
        refused(&server).expect("two are missing");
        server.keep.worker_is_back().expect("told");
        let layer = place.dir.path().join(HERE).join("layers").join("v-0");
        std::fs::File::create(layer.join("own-end")).expect("a word");
        server.ends();
        let server = Server::boots(&place, "b", None);
        server.keep.worker_is_back().expect("told");
        let disk = server.engine.warm(&volume).expect(&case);
        for block in [200, 201, 202] {
            left.write(&disk, block * 4096, &pattern(block, 4096));
        }
        disk.flush().expect("a flush");
        drop(disk);
        assert!(server.engine.settle(Duration::from_secs(60)));
        if stopped {
            server.engine.drop_volume(&volume).expect("a stop");
            let told = place.record.told();
            let live = told.iter().rev().find_map(|told| match told {
                Told::Frozen { live, .. } => Some(live.clone()),
                _ => None,
            });
            let live = live.expect("frozen");
            let chain: &[&str] = if frozen { &["v-0", "v-1"] } else { &["v-0"] };
            let live = Some(live.as_str());
            place.record.put("v", SIZE, chain, live, Some("worker-1"));
        } else if frozen {
            recorded(&place, Lost::TheEndOfAFrozenOne, Some("worker-1"));
        } else {
            opened_by(&place, Some("worker-1"));
        }
        server.ends();
        let other = place.worker("worker-1");
        let disk = other.warm(&volume).expect(&case);
        let lacks: Vec<u64> = (0..SIZE / 4096)
            .filter(|block| {
                let mut has = vec![0; 4096];
                disk.read(block * 4096, &mut has).expect("a read");
                has != left.bytes[*block as usize * 4096..][..4096]
            })
            .collect();
        said.push(format!("{case}: {lacks:?}"));
    }
    assert!(said.iter().all(|case| case.ends_with(": []")), "{said:?}");
}

/// A person took the drive's end of a frozen layer, and this server is lost
/// before the pool has that layer whole. Another server does not serve what
/// the person gave up: it opens the disk not at all.
#[test]
fn a_frozen_one_whose_drives_end_was_taken_is_opened_nowhere_else_until_it_is_whole() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    after_a_loss_of_what_the_pool_has(&place, true, true);
    let server = Server::boots(&place, "b", Some("a"));
    refused(&server).expect("two are missing");
    server.keep.worker_is_back().expect("told");
    let layer = place.dir.path().join(HERE).join("layers").join("v-0");
    std::fs::File::create(layer.join("own-end")).expect("a word");
    server.ends();
    let held = Arc::new(WritesHeld::new(place.base()));
    held.fail();
    let server = Server::boots_on(&place, held, "b", None);
    drop(server.engine.warm(&volume).expect("the drive's end"));
    server.ends();
    assert!(!place.record.whole(&AnyLayer::Disk(LayerName::from("v-0"))));
    recorded(&place, Lost::TheEndOfAFrozenOne, Some("worker-1"));
    let other = place.worker("worker-1");
    let why = other
        .warm(&volume)
        .map(|_| "served")
        .expect_err("not whole");
    assert!(matches!(why, EngineError::NotWhole(_)), "{why}");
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
}

through!(ReadsFail);

/// How far the pool goes cannot be read: the loss is noted all the same.
#[test]
fn a_log_that_lacks_what_was_answered_is_refused_though_the_pool_does_not_answer() {
    let place = Place::small();
    after_a_loss_of_what_the_pool_has(&place, false, false);
    let pool = Arc::new(ReadsFail {
        pool: place.base(),
        segment: place.segment,
    });
    let server = Server::boots_on(&place, pool, "b", Some("a"));
    let why = refused(&server).expect("two are missing");
    assert!(why.contains(Lost::TheEnd.says()), "{why}");
    assert!(why.contains("the pool does not answer"), "{why}");
    let server = switched_off(&place, server);
    assert_eq!(refused(&server), Ok(why));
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

/// A crash while a person's word is taken: what is on the drive then has the
/// disk refused again, or the word is still there and is taken once more.
#[test]
fn a_crash_while_a_persons_word_is_taken_has_the_disk_served_short_by_no_other_word() {
    for lost in Lost::EACH {
        for word_is_gone in [false, true] {
            let place = Place::small();
            let volume = VolumeName::from("v");
            let case = format!("{lost:?}, the word is gone: {word_is_gone}");
            let (server, left) = after_a_loss(&place, lost);
            refused(&server).expect("right after the crash");
            server.keep.worker_is_back().expect("told");
            let word = place.dir.path().join(HERE).join("layers").join("v-0");
            std::fs::create_dir_all(&word).expect("a folder");
            let word = word.join("own-end");
            std::fs::File::create(&word).expect("a word");
            server.ends();
            let before = listed(&place);
            let server = Server::boots(&place, "b", Some("a"));
            left.check(&server.engine.warm(&volume).expect(&case));
            server.ends();
            assert!(!listed(&place).contains("v-0") && !word.exists(), "{case}");

            // The crash came before the list had it.
            let store = place.dir.path().join(HERE).join("store");
            std::fs::write(&store, &before).expect("the list of before");
            if !word_is_gone {
                std::fs::File::create(&word).expect("the word is still there");
            }
            let server = Server::boots(&place, "c", Some("b"));
            match (server.engine.warm(&volume), word_is_gone) {
                (Ok(disk), false) => left.check(&disk),
                (Err(why), true) => {
                    assert!(why.to_string().contains(lost.says()), "{case}: {why}");
                }
                (Ok(_), true) => panic!("{case}: served"),
                (Err(why), false) => panic!("{case}: {why}"),
            }
            assert!(!word.exists(), "{case}");
            server.ends();
        }
    }
}

/// A person's word that cannot be taken away would count for the next loss too:
/// the disk is not served before it is gone.
#[test]
fn a_persons_word_that_stays_has_the_disk_not_served() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let (server, left) = after_a_loss(&place, Lost::TheEnd);
    refused(&server).expect("right after the crash");
    server.keep.worker_is_back().expect("told");
    let word = place.dir.path().join(HERE).join("layers").join("v-0");
    let word = word.join("own-end");
    // No file, so nothing takes it away as one.
    std::fs::create_dir(&word).expect("a word");
    server.ends();
    let server = Server::boots(&place, "b", None);
    for _ in 0..2 {
        let why = refused(&server).expect("the word is still there");
        assert!(why.contains("a person's word"), "{why}");
    }
    std::fs::remove_dir(&word).expect("the word");
    left.check(&server.engine.warm(&volume).expect("a volume warms"));
    assert!(!listed(&place).contains("v-0"));
    server.ends();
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
