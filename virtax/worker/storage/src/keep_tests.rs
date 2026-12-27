use std::sync::mpsc::{Receiver, Sender, channel};

use super::*;

const DISK: &str = "vm/data";

fn disk(name: &str) -> AnyLayer {
    AnyLayer::Disk(LayerName::from(name))
}

fn held(at: u64, layer: &str) -> Segment {
    Segment {
        on: PoolName::from("pool"),
        at,
        usage: Use::Held {
            by: NodeName::from("here"),
            layer: disk(layer),
        },
    }
}

fn sealed(at: u64, layer: &str) -> Segment {
    Segment {
        on: PoolName::from("pool"),
        at,
        usage: Use::Sealed { layer: disk(layer) },
    }
}

fn volume(frozen: &[&str], live: &str) -> Volume {
    Volume {
        name: VolumeName::from(DISK),
        size: 1 << 30,
        chain: Chain {
            frozen: frozen.iter().map(|name| LayerName::from(*name)).collect(),
            live: Some(LayerName::from(live)),
        },
        open: Some(NodeName::from("here")),
        left: None,
    }
}

type Waits = (Mutex<Sender<()>>, Mutex<Receiver<()>>);

/// A worker that has one disk and grants the places from 100 on; it says when
/// it is asked about the disk and waits to answer, if `asked` is there.
struct Worker {
    answer: Mutex<(Volume, Vec<Segment>)>,
    next: Mutex<u64>,
    told: Mutex<Vec<Told>>,
    asked: Option<Waits>,
}

impl Worker {
    fn with(volume: Volume, segments: Vec<Segment>) -> Self {
        Self {
            answer: Mutex::new((volume, segments)),
            next: Mutex::new(100),
            told: Mutex::default(),
            asked: None,
        }
    }
}

impl Cluster for Worker {
    fn volume(&self, _: &VolumeName) -> Result<(Volume, Vec<Segment>), Asking<NoSuchVolume>> {
        let answer = self.answer.lock().unwrap().clone();
        if let Some((asked, go)) = &self.asked {
            asked.lock().unwrap().send(()).unwrap();
            go.lock().unwrap().recv().unwrap();
        }
        Ok(answer)
    }
    fn segment(&self, layer: AnyLayer) -> Result<Segment, Asking<PoolFull>> {
        let mut next = self.next.lock().unwrap();
        *next += 1;
        Ok(held(*next - 1, layer.as_str()))
    }
    fn layer(&self, _: &MemoryLayerName) -> Result<Vec<Segment>, Asking<NoSuchLayer>> {
        unreachable!()
    }
    fn state(&self, _: &PointId) -> Result<Vec<Segment>, Asking<NoSuchPoint>> {
        unreachable!()
    }
    fn place(&self, _: &PoolName, _: u64) -> Result<Vec<Segment>, String> {
        unreachable!()
    }
    fn tell(&self, told: Told) {
        self.told.lock().unwrap().push(told);
    }
}

struct Server {
    dir: tempfile::TempDir,
}

/// The id of the boot that a test calls `name`.
fn boot(name: &str) -> String {
    format!("{name:0>8}-0000-4000-8000-000000000000")
}

impl Server {
    fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
        for part in ["kept", "local"] {
            fs::create_dir(dir.path().join(part)).unwrap();
        }
        Self { dir }
    }

    /// This server's own drive.
    fn local(&self) -> PathBuf {
        self.dir.path().join("local")
    }

    fn root(&self) -> PathBuf {
        self.dir.path().join("kept")
    }

    /// Starts the storage server in the Linux of boot `now`, which `crashed`
    /// started if it says so.
    fn boots(&self, now: &str, crashed: Option<&str>) -> Arc<Keep> {
        self.boots_as(now, crashed, "here", "store")
    }

    fn boots_as(&self, now: &str, crashed: Option<&str>, node: &str, store: &str) -> Arc<Keep> {
        let raised = self.dir.path().join("raised");
        let _ = fs::remove_file(&raised);
        if let Some(crashed) = crashed {
            fs::write(&raised, format!("{}\n", boot(crashed))).unwrap();
        }
        let keep = Keep::open(&self.root(), &raised, node, &boot(now)).unwrap();
        keep.with_store(store.into(), &self.local()).unwrap();
        Arc::new(keep)
    }

    fn answer(&self) -> PathBuf {
        crate::kept_disk(&self.root(), DISK).join(ANSWER)
    }
}

fn name() -> VolumeName {
    VolumeName::from(DISK)
}

/// Opens the disk with a worker's answer, as a normal life of the server does.
fn opens(keep: &Arc<Keep>, worker: Worker) -> Kept {
    let kept = asking(keep, worker);
    keep_open(&kept);
    kept
}

/// The keeping with a worker that has just come to the link.
fn asking(keep: &Arc<Keep>, worker: Worker) -> Kept {
    Kept {
        keep: keep.clone(),
        link: Arc::new(worker),
    }
}

fn why(answer: Result<(Volume, Vec<Segment>), EngineError>) -> Refusal {
    match answer {
        Err(EngineError::Refused { why, .. }) => why,
        other => panic!("not refused: {other:?}"),
    }
}

#[test]
fn a_crash_finds_the_disk_as_it_was_last_open_and_so_does_the_next_crash() {
    let server = Server::new();
    let first = server.boots("a", None);
    let kept = opens(
        &first,
        Worker::with(volume(&["l0"], "l1"), vec![sealed(1, "l0"), held(2, "l1")]),
    );
    let live = disk("l1");
    let granted = kept.segment(live.clone()).unwrap();
    kept.tell(Told::GivenBack {
        layer: live,
        segments: vec![(PoolName::from("pool"), 2)],
    });
    first.grows(&name(), 2 << 30).unwrap();
    first.freezes(&name(), &"l2".into()).unwrap();
    let next = kept.segment(disk("l2")).unwrap();
    // Another disk's places are none of this one's.
    kept.segment(disk("other")).unwrap();
    let mut wanted = volume(&["l0", "l1"], "l2");
    wanted.size = 2 << 30;
    let wanted = (wanted, vec![sealed(1, "l0"), granted, next]);
    drop(first);

    let second = server.boots("b", Some("a"));
    assert_eq!(second.saved(&name()).expect("raised").unwrap(), wanted);
    second.opened(&wanted.0, By::Kept, false).unwrap();
    assert_eq!(second.unheard_freeze(&name()), Some("l2".into()));
    drop(second);
    let third = server.boots("c", Some("b"));
    assert_eq!(third.saved(&name()).expect("raised").unwrap(), wanted);
}

#[test]
fn a_whole_layer_keeps_the_places_it_is_made_of_alone() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let kept = opens(
        &keep,
        Worker::with(
            volume(&["l0"], "l1"),
            vec![held(1, "l0"), held(2, "l0"), held(3, "l1")],
        ),
    );
    kept.tell(Told::Whole {
        layer: disk("l0"),
        of: Some(vec![(PoolName::from("pool"), 2)]),
    });
    let after = server.boots("b", Some("a"));
    assert_eq!(
        after.saved(&name()).expect("raised").unwrap().1,
        [held(2, "l0"), held(3, "l1")]
    );
}

/// The answer is one file, written again with each place that is granted: less
/// than a page for a new disk, and hundreds of them for one with 1 TiB in the
/// pool.
#[test]
fn an_answer_of_any_size_is_kept_whole() {
    for (count, bytes) in [
        (1, 0..4096),
        (16 << 10, 200 * 4096..crate::keep::RESERVE / 2),
    ] {
        let server = Server::new();
        let first = server.boots("a", None);
        let live = "3f1c9a52-7d0e-4c1b-9a53-0a6f2f6f7a11";
        let places = (1000..1000 + count)
            .map(|at| held(at, live))
            .collect::<Vec<_>>();
        let kept = opens(&first, Worker::with(volume(&[], live), places.clone()));
        let before = std::time::Instant::now();
        let granted = kept.segment(disk(live)).unwrap();
        println!(
            "{count} places: one more was kept in {:?}",
            before.elapsed()
        );
        drop(first);
        let size = fs::metadata(server.answer()).unwrap().len();
        assert!(bytes.contains(&size), "{count} places are {size} bytes");
        let after = server.boots("b", Some("a"));
        let (_, found) = after.saved(&name()).expect("raised").unwrap();
        assert_eq!(found, [vec![granted], places].concat());
    }
}

/// The answer was written down before the grant, and comes after it.
#[test]
fn a_place_granted_while_the_answer_is_on_its_way_is_kept() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let (asked, was_asked) = channel();
    let (go, may_go) = channel();
    let mut worker = Worker::with(volume(&[], "l1"), vec![held(1, "l1")]);
    worker.asked = Some((Mutex::new(asked), Mutex::new(may_go)));
    let kept = Arc::new(Kept {
        keep: keep.clone(),
        link: Arc::new(worker),
    });
    let asking = {
        let kept = kept.clone();
        std::thread::spawn(move || kept.volume(&name()).unwrap())
    };
    was_asked.recv().unwrap();
    let granted = kept.segment(disk("l1")).unwrap();
    go.send(()).unwrap();
    let (volume, segments) = asking.join().unwrap();
    assert_eq!(segments, [held(1, "l1")]);
    keep.opened(&volume, By::Worker, false).unwrap();
    let after = server.boots("b", Some("a"));
    assert_eq!(
        after.saved(&name()).expect("raised").unwrap().1,
        [held(1, "l1"), granted]
    );
}

#[test]
fn what_is_not_of_this_crash_this_server_and_this_store_is_refused() {
    let server = Server::new();
    let keep = server.boots("a", None);
    opens(&keep, Worker::with(volume(&[], "l1"), Vec::new()));
    let other = |node, store| {
        why(server
            .boots_as("a", Some("a"), node, store)
            .saved(&name())
            .expect("raised"))
    };
    assert_eq!(other("there", "store"), Refusal::OtherNode("here".into()));
    assert_eq!(other("here", "new"), Refusal::OtherStore("store".into()));
    assert_eq!(
        why(server
            .boots("a", Some("a"))
            .saved(&"none".into())
            .expect("raised")),
        Refusal::Missing
    );
    let whole = fs::read(server.answer()).unwrap();
    for at in [0, 20, whole.len() - 1] {
        let mut damaged = whole.clone();
        damaged[at] ^= 1;
        fs::write(server.answer(), damaged).unwrap();
        assert_eq!(
            why(server.boots("a", Some("a")).saved(&name()).expect("raised")),
            Refusal::Damaged
        );
    }
    fs::write(server.answer(), &whole[..whole.len() - 1]).unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).expect("raised")),
        Refusal::Damaged
    );
    fs::write(server.answer(), &whole).unwrap();
    server
        .boots("a", Some("a"))
        .saved(&name())
        .expect("raised")
        .unwrap();
    // Another boot crashed than the one that kept this.
    assert_eq!(
        why(server.boots("c", Some("b")).saved(&name()).expect("raised")),
        Refusal::OtherLife {
            kept: boot("a"),
            crashed: boot("b")
        }
    );
    assert!(!server.answer().exists());
}

#[test]
fn a_start_without_a_crash_uses_nothing_and_puts_it_aside() {
    let server = Server::new();
    opens(
        &server.boots("a", None),
        Worker::with(volume(&[], "l1"), Vec::new()),
    );
    // The storage server alone started again: what it kept stays.
    assert!(!server.boots("a", None).raised());
    assert!(server.answer().exists());
    assert!(!server.boots("b", None).raised());
    assert!(!server.answer().exists());
    assert_eq!(
        why(server.boots("c", Some("b")).saved(&name()).expect("raised")),
        Refusal::Missing
    );
    let aside = crate::kept_disk(&server.root().join(BEFORE), DISK);
    assert!(aside.join(ANSWER).exists());
}

#[test]
fn a_disk_on_its_way_to_another_server_is_refused_until_it_goes_on_here() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let kept = opens(&keep, Worker::with(volume(&[], "l1"), vec![held(1, "l1")]));
    keep.released(&name()).unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).expect("raised")),
        Refusal::Moving
    );
    keep.resumed(&name()).unwrap();
    server
        .boots("a", Some("a"))
        .saved(&name())
        .expect("raised")
        .unwrap();
    drops(&kept);
    // Taken over from another server: it is this one's once it is resumed.
    taken_over(&keep);
    waits(&server.boots("a", Some("a")));
    keep.released(&name()).unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).expect("raised")),
        Refusal::Moving
    );
    keep.resumed(&name()).unwrap();
    let (ours, places) = server
        .boots("a", Some("a"))
        .saved(&name())
        .expect("raised")
        .unwrap();
    assert_eq!(ours.open, Some("here".into()));
    assert_eq!(ours.chain, volume(&[], "l1").chain);
    assert_eq!(places, [held(1, "l1")]);
}

/// Takes the disk over from server `there` for a machine that a move brings
/// here, the live layer let go of with 5 batches. The cluster has agreed to the
/// move before that, and has the disk open here.
fn taken_over(keep: &Arc<Keep>) {
    let kept = asking(keep, left_with(5, Some("here")));
    let (ours, _) = kept.volume(&name()).unwrap();
    keep.mark(&"l1".into(), 5).unwrap();
    keep.opened(&ours, By::Worker, true).unwrap();
}

/// The disk is neither served nor refused, and what is said of it has why.
fn waits(keep: &Keep) {
    match keep.saved(&name()).expect("raised") {
        Err(EngineError::Unanswered(why)) => assert!(why.contains("a move"), "{why}"),
        other => panic!("it does not wait: {other:?}"),
    }
    assert_eq!(keep.is_old(&name()), None);
}

/// The cluster's record of the disk with it open on `on`, where the last
/// server that let go of it left its live layer with `batches`.
fn left_with(batches: u64, on: Option<&str>) -> Worker {
    let mut said = volume(&[], "l1");
    said.open = on.map(NodeName::from);
    said.left = Some(LiveLeft {
        layer: "l1".into(),
        end: 4096,
        sequence: batches,
    });
    Worker::with(said, vec![held(1, "l1")])
}

/// A move had brought the disk here, and its machine did not write yet, when
/// Linux crashed. It opens by the cluster's record alone, and only if that has
/// it here as the move left it. Any other word shuts it for good to the machine
/// from before the crash, also when the disk comes here later.
#[test]
fn a_disk_brought_here_by_a_move_waits_after_a_crash_for_the_record_that_has_it_here() {
    let elsewhere = Refusal::Elsewhere("there".into());
    for (word, shut) in [
        (left_with(5, Some("here")), None),
        (left_with(6, Some("here")), Some(Refusal::Old)),
        (left_with(5, Some("there")), Some(elsewhere)),
        (left_with(5, None), Some(Refusal::Gone)),
    ] {
        let server = Server::new();
        taken_over(&server.boots("a", None));
        waits(&server.boots("b", Some("a")));
        // A crash while it waits leaves it as it was.
        let next = server.boots("c", Some("b"));
        waits(&next);
        assert_eq!(next.worker_is_back().unwrap(), [name()]);
        assert!(next.unsure(&name()));

        let (said, _) = asking(&next, word).volume(&name()).unwrap();
        assert!(!next.unsure(&name()));
        assert_eq!(next.is_old(&name()), shut);
        if shut.is_none() {
            next.opened(&said, By::Worker, false).unwrap();
            let after = server.boots("d", Some("c"));
            after.saved(&name()).expect("raised").unwrap();
            continue;
        }
        let after = server.boots("d", Some("c")).saved(&name());
        let refused = why(after.expect("raised"));
        match &shut {
            Some(Refusal::Elsewhere(_)) => assert_eq!(Some(refused), shut),
            _ => assert_eq!(refused, Refusal::Missing),
        }
        let again = asking(&next, left_with(5, Some("here")));
        again.volume(&name()).unwrap();
        assert_eq!(next.is_old(&name()), shut, "it is here again");
        // Only an order opens it, which forgets first what is here of it.
        next.forget_old(&name());
        let (said, _) = again.volume(&name()).unwrap();
        next.opened(&said, By::Worker, false).unwrap();
        assert_eq!(next.is_old(&name()), None);
    }
}

/// The storage server alone starts again: without a crash, or after one, once
/// the worker is back and before its word was kept. The word counts as before.
#[test]
fn a_disk_brought_here_by_a_move_goes_by_the_word_after_a_restart_of_the_storage_server() {
    for crashed in [false, true] {
        for (word, shut) in [
            (left_with(5, Some("here")), None),
            (left_with(6, Some("here")), Some(Refusal::Old)),
            (left_with(6, None), Some(Refusal::Old)),
            (left_with(5, None), Some(Refusal::Gone)),
        ] {
            let server = Server::new();
            taken_over(&server.boots("a", None));
            let now = if crashed { "b" } else { "a" };
            if crashed {
                let since = server.boots(now, Some("a"));
                waits(&since);
                assert_eq!(since.worker_is_back().unwrap(), [name()]);
            }
            let again = server.boots(now, None);
            assert!(again.saved(&name()).is_none(), "the worker is asked");
            assert_eq!(again.worker_is_back().unwrap(), [name()]);
            asking(&again, word).volume(&name()).unwrap();
            assert_eq!(again.is_old(&name()), shut, "{crashed}");
        }
    }
}

#[test]
fn a_dropped_disk_leaves_nothing() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let kept = opens(&keep, Worker::with(volume(&[], "l1"), Vec::new()));
    drops(&kept);
    assert!(!server.answer().parent().unwrap().exists());
    assert_eq!(
        why(server.boots("b", Some("a")).saved(&name()).expect("raised")),
        Refusal::Missing
    );
}

/// The file cannot be written for a while: the disk goes on as it was kept,
/// and a place it does not name takes no writes. One that it still names is
/// another disk's by the time of the crash.
#[test]
fn a_place_that_cannot_be_kept_is_not_used_and_one_given_back_is_not_kept() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let kept = opens(&keep, Worker::with(volume(&[], "l1"), vec![held(1, "l1")]));
    let blocker = server.answer().with_extension("next");
    fs::create_dir(&blocker).unwrap();
    assert!(keep.grows(&name(), 2 << 30).is_err());
    assert_eq!(
        server
            .boots("a", Some("a"))
            .saved(&name())
            .expect("raised")
            .unwrap()
            .0
            .size,
        1 << 30
    );
    assert!(kept.segment(disk("l1")).is_err());
    let after = server.boots("a", Some("a")).saved(&name());
    assert_eq!(after.expect("raised").unwrap().1, [held(1, "l1")]);
    // The next change that can be written keeps all that the cluster has as
    // this disk's.
    fs::remove_dir(&blocker).unwrap();
    kept.segment(disk("l1")).unwrap();
    assert_eq!(
        server
            .boots("a", Some("a"))
            .saved(&name())
            .expect("raised")
            .unwrap()
            .1,
        [held(1, "l1"), held(100, "l1"), held(101, "l1")]
    );
    fs::create_dir(&blocker).unwrap();
    kept.tell(Told::GivenBack {
        layer: disk("l1"),
        segments: vec![(PoolName::from("pool"), 1)],
    });
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).expect("raised")),
        Refusal::Missing
    );
}

#[test]
fn a_disk_is_refused_when_the_folder_has_no_room_for_it() {
    let server = Server::new();
    let raised = server.dir.path().join("raised");
    let mut keep = Keep::open(&server.root(), &raised, "here", &boot("a")).unwrap();
    keep.reserve = u64::MAX;
    let kept = Kept {
        keep: Arc::new(keep),
        link: Arc::new(Worker::with(volume(&[], "l1"), Vec::new())),
    };
    let (volume, _) = kept.volume(&name()).unwrap();
    let opened = kept.keep.opened(&volume, By::Worker, false);
    assert!(matches!(
        opened,
        Err(EngineError::Refused {
            why: Refusal::NoRoom { .. },
            ..
        })
    ));
}

#[test]
fn until_the_worker_agrees_a_disk_s_places_wait_and_then_it_is_asked_itself() {
    let server = Server::new();
    let layers = ["l0", "l1"].map(LayerName::from);
    let waits = |keep: &Keep| layers.clone().map(|layer| keep.waits_for_word(&layer));
    let first = server.boots("a", None);
    opens(
        &first,
        Worker::with(volume(&["l0"], "l1"), vec![held(1, "l1")]),
    );
    assert_eq!(waits(&first), [false, false]);
    let second = server.boots("b", Some("a"));
    let (volume, _) = second.saved(&name()).unwrap().unwrap();
    assert_eq!(waits(&second), [true, true]);
    second.opened(&volume, By::Kept, false).unwrap();
    assert_eq!(second.worker_is_back().unwrap(), [name()]);
    assert!(second.saved(&name()).is_none());
    assert!(!server.dir.path().join("raised").exists());
    assert_eq!(waits(&second), [true, true]);
    let mut answer = volume.clone();
    answer.open = None;
    let nobodys = asking(&second, Worker::with(answer, Vec::new()));
    nobodys.volume(&name()).unwrap();
    assert_eq!(waits(&second), [true, true]);
    let ours = asking(&second, Worker::with(volume, vec![held(1, "l1")]));
    ours.volume(&name()).unwrap();
    assert_eq!(waits(&second), [false, false]);
    assert_eq!(second.worker_is_back().unwrap(), []);
    // The next crash has it all again.
    let third = server.boots("c", Some("b"));
    assert_eq!(third.saved(&name()).unwrap().unwrap().1, [held(1, "l1")]);
}

/// A cluster that lost its last changes in the crash has places of the disk as
/// free, and can grant them to another one.
#[test]
fn a_disk_writes_no_place_that_the_cluster_does_not_have_as_its_own() {
    let theirs = |at| Segment {
        on: PoolName::from("other pool"),
        ..held(at, "l1")
    };
    for (froze, frozen, live, places, agrees) in [
        (false, &[][..], "l1", vec![], false),
        (false, &[], "l1", vec![held(1, "l1")], false),
        (false, &[], "l1", vec![held(1, "l1"), theirs(2)], false),
        (false, &[], "l1", vec![held(1, "l1"), held(2, "l0")], false),
        (false, &[], "l0", vec![held(1, "l1"), held(2, "l1")], false),
        (false, &[], "l1", vec![held(1, "l1"), held(2, "l1")], true),
        // It was granted while the crash came.
        (
            false,
            &[],
            "l1",
            (1..4).map(|at| held(at, "l1")).collect(),
            true,
        ),
        // The cluster froze it since. Once it is whole, another server had it.
        (
            false,
            &["l1"],
            "l2",
            vec![held(1, "l1"), held(2, "l1")],
            true,
        ),
        // This server froze it, and the cluster has not heard of it.
        (true, &[], "l1", vec![held(1, "l1"), held(2, "l1")], true),
        (true, &[], "l1", vec![held(1, "l1")], false),
        // It knows none of the layers that were kept here.
        (true, &[], "l9", vec![], false),
        (true, &["l9"], "l10", vec![held(5, "l10")], false),
    ] {
        let server = Server::new();
        let first = server.boots("a", None);
        let kept = opens(
            &first,
            Worker::with(volume(&[], "l1"), vec![held(1, "l1"), held(2, "l1")]),
        );
        if froze {
            first.freezes(&name(), &"l2".into()).unwrap();
            kept.segment(disk("l2")).unwrap();
        }
        let answer = server.answer();
        let before = fs::read(&answer).unwrap();
        // The word comes once the disk is open, or while it is opened.
        for open in [true, false] {
            fs::write(&answer, &before).unwrap();
            let second = server.boots("b", Some("a"));
            let (saved, _) = second.saved(&name()).unwrap().unwrap();
            let opens = || second.opened(&saved, By::Kept, false);
            if open {
                opens().unwrap();
            }
            second.worker_is_back().unwrap();
            let case = format!("{froze} {frozen:?} {live} {places:?} open: {open}");
            let asked = asking(&second, Worker::with(volume(frozen, live), places.clone()));
            let word = asked.volume(&name());
            assert_eq!(word.is_ok(), agrees || !open, "{case}");
            assert_eq!(second.waits_for_word(&"l1".into()), !agrees, "{case}");
            assert_eq!(second.unsure(&name()), open && !agrees, "{case}");
            assert!(second.still_ours(&name()).is_ok(), "{case}");
            if !open {
                // A second question changes nothing.
                asked.volume(&name()).unwrap();
                assert_eq!(opens().is_ok(), agrees, "{case}");
                keep_open(&asked);
                let gone = live != "l1" && !frozen.contains(&"l1");
                assert_eq!(second.waits_for_word(&"l1".into()), gone, "{case}");
            }
        }
    }
}

/// All it wrote was in the pool already when a worker, just back, has it let
/// go for a move, and then has it go on here.
#[test]
fn a_move_that_does_not_happen_is_no_word_on_the_places_of_a_disk_served_since_a_crash() {
    for places in [vec![held(1, "l1")], vec![]] {
        let server = Server::new();
        let ours = Worker::with(volume(&[], "l1"), vec![held(1, "l1")]);
        opens(&server.boots("a", None), ours);
        let second = server.boots("b", Some("a"));
        opens_as_kept(&second);
        second.worker_is_back().unwrap();
        second.released(&name()).unwrap();
        let agrees = !places.is_empty();
        let kept = asking(&second, Worker::with(volume(&[], "l1"), places));
        kept.volume(&name()).unwrap();
        second.resumed(&name()).unwrap();
        assert!(second.waits_for_word(&"l1".into()) && second.unsure(&name()));
        assert_eq!(kept.volume(&name()).is_ok(), agrees);
        assert_eq!(second.waits_for_word(&"l1".into()), !agrees);
    }
}

/// What an emptied local store had before is no reason to refuse a new pool.
#[test]
fn only_disks_of_this_very_store_bind_a_start_to_its_pools() {
    use crate::pools::After;
    let server = Server::new();
    let after = |raised, store| after(&server.root(), raised, store).unwrap();
    assert_eq!(after(true, "store"), After::Crash { disks: false });
    assert_eq!(after(false, "store"), After::Nothing);
    let one = || Worker::with(volume(&[], "l1"), vec![held(1, "l1")]);
    let kept = opens(&server.boots("a", None), one());
    assert_eq!(after(false, "store"), After::Restart);
    assert_eq!(after(false, "emptied since"), After::Nothing);
    assert_eq!(after(true, "store"), After::Crash { disks: true });
    fs::write(server.answer(), b"ayw-ans1 torn").unwrap();
    assert_eq!(after(true, "store"), After::Crash { disks: true });
    drops(&kept);
    assert_eq!(after(false, "store"), After::Nothing);
}

/// Two files that a full or torn write left with the same rest name no life.
#[test]
fn a_life_is_the_one_that_crashed_only_by_its_whole_id() {
    let life = format!("{}\n", boot("a")).into_bytes();
    let whole = life.len() - 1;
    let noise = vec![0xff; life.len()];
    for bytes in 0..=whole {
        let server = Server::new();
        let (raised, kept) = (server.dir.path().join("raised"), server.root().join(LIFE));
        let one = Worker::with(volume(&[], "l1"), vec![held(1, "l1")]);
        opens(&server.boots("a", None), one);
        let opened = || Keep::open(&server.root(), &raised, "here", &boot("b"));

        fs::write(&raised, &life[..bytes]).unwrap();
        fs::write(&kept, &life[..bytes]).unwrap();
        if bytes < whole {
            let why = opened().err().expect("no boot is named").to_string();
            assert!(why.contains("raised"), "{bytes} bytes: {why}");
            assert!(server.answer().exists(), "{bytes} bytes: put aside");
        }
        // What is damaged on the kept side is some other life's.
        fs::write(&raised, &life).unwrap();
        let ours = opened().unwrap().adopted;
        assert_eq!(ours, bytes == whole, "{bytes} bytes");
        assert_eq!(server.answer().exists(), ours, "{bytes} bytes");
        fs::write(&kept, &noise).unwrap();
        assert!(!opened().unwrap().adopted);
    }
}

/// Opens the disk as it was kept, as a vmm that goes on after a crash does.
fn opens_as_kept(keep: &Keep) {
    let (volume, _) = keep.saved(&name()).unwrap().unwrap();
    keep.opened(&volume, By::Kept, false).unwrap();
}

/// The engine takes the disk out of what it has open, and tells of it.
fn drops(kept: &Kept) {
    kept.keep.closed(&name());
    kept.tell(Told::Dropped(name()));
}

/// The worker's answer that server `on` has the disk open.
fn elsewhere(on: &str) -> Worker {
    let mut answer = volume(&["l0"], "l1");
    answer.open = Some(NodeName::from(on));
    Worker::with(answer, Vec::new())
}

#[test]
fn a_disk_that_went_to_another_server_is_refused_after_the_next_crash() {
    // It was opened again after the crash, or its machine had not come yet.
    for opened in [true, false] {
        let server = Server::new();
        opens(
            &server.boots("a", None),
            Worker::with(volume(&["l0"], "l1"), vec![held(1, "l1")]),
        );
        let second = server.boots("b", Some("a"));
        if opened {
            opens_as_kept(&second);
        }
        assert_eq!(
            second.worker_is_back().unwrap(),
            [name()],
            "each is asked about"
        );
        let kept = asking(&second, elsewhere("w2"));
        assert_eq!(
            kept.volume(&name()).unwrap().0.open,
            Some(NodeName::from("w2"))
        );
        // Nothing that comes later makes it this server's again.
        second
            .note(
                &Change::Granted(disk("l1"), vec![held(7, "l1")]),
                false,
                || {},
            )
            .unwrap();
        let third = server.boots("c", Some("b"));
        assert_eq!(
            why(third.saved(&name()).unwrap()).to_string(),
            "server w2 has it open"
        );
    }
}

/// Makes the answer in the folder one that can be neither written nor removed.
fn sticks(server: &Server) {
    fs::create_dir(server.answer().with_extension("next")).unwrap();
    fs::remove_file(server.answer()).unwrap();
    fs::create_dir(server.answer()).unwrap();
}

fn comes_loose(server: &Server) {
    fs::remove_dir(server.answer().with_extension("next")).unwrap();
    fs::remove_dir(server.answer()).unwrap();
}

#[test]
fn a_word_that_cannot_be_kept_is_no_answer() {
    let server = Server::new();
    let keep = server.boots("a", None);
    opens(&keep, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    let kept = asking(&keep, elsewhere("w2"));
    sticks(&server);
    assert!(matches!(
        kept.volume(&name()),
        Err(Asking::Unanswered(why)) if why.contains("cannot be kept")
    ));
    comes_loose(&server);
    kept.volume(&name()).unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).unwrap()).to_string(),
        "server w2 has it open"
    );
}

/// The word that a disk is gone comes between the answer that has it open here
/// and its opening; it can be one that cannot be kept.
#[test]
fn an_answer_opens_nothing_once_the_worker_said_that_the_disk_is_gone() {
    let gone = Err(Asking::No(NoSuchVolume { volume: name() }));
    for kept in [true, false] {
        let server = Server::new();
        let keep = server.boots("a", None);
        let ours = volume(&["l0"], "l1");
        opens(&keep, Worker::with(ours.clone(), Vec::new()));
        keep.closed(&name());
        if !kept {
            sticks(&server);
        }
        let question = keep.asks(&name());
        assert_eq!(keep.heard(question, &name(), &gone).is_ok(), kept);
        if !kept {
            comes_loose(&server);
        }
        match keep.opened(&ours, By::Worker, false) {
            Err(EngineError::Refused { why, .. }) => assert_eq!(why, Refusal::Missing),
            other => panic!("opened by an answer taken back: {other:?}"),
        }
    }
}

/// The disk goes from server to server while questions about it are under way.
/// Each is answered with what was true at some moment since it was asked, and
/// the answers come in any order.
#[test]
fn no_answer_that_can_be_older_than_a_word_against_it_lets_a_disk_be_opened() {
    let mut seed = 0x9e37_79b9_7f4a_7c15u64;
    let mut any = |below: usize| {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        (seed >> 32) as usize % below
    };
    let answer = |on: usize| {
        let mut found = volume(&["l0"], "l1");
        found.open = ["here", "w2"].get(on).map(|on| NodeName::from(*on));
        match on {
            3 => Err(Asking::No(NoSuchVolume { volume: name() })),
            _ => Ok((found, Vec::new())),
        }
    };
    let (mut opened, mut asked_again, mut other_orders) = (0, 0, 0);
    for round in 0..60 {
        let server = Server::new();
        let mut keep = server.boots("a", None);
        // It was open here before a crash, or this server never had it.
        if round % 2 == 0 {
            opens(&keep, Worker::with(volume(&["l0"], "l1"), Vec::new()));
            keep = server.boots("b", Some("a"));
            keep.worker_is_back().unwrap();
        }
        let mut under_way: Vec<(u64, Option<(usize, usize)>)> = Vec::new();
        // When the newest word that it is not open here was true.
        let mut against = 0;
        let mut on = any(4);
        for now in 1..60 {
            match any(4) {
                0 => on = any(4),
                1 => under_way.push((keep.asks(&name()), None)),
                2 if !under_way.is_empty() => {
                    let at = any(under_way.len());
                    under_way[at].1.get_or_insert((now, on));
                }
                3 if !under_way.is_empty() => {
                    let at = any(under_way.len());
                    let (question, said) = under_way.remove(at);
                    let (when, on) = said.unwrap_or((now, on));
                    other_orders += usize::from(at > 0);
                    if !keep.heard(question, &name(), &answer(on)).unwrap() {
                        asked_again += 1;
                        continue;
                    }
                    if on > 0 {
                        against = against.max(when);
                    }
                    // Open here or nowhere: this server may have it.
                    if [0, 2].contains(&on)
                        && keep
                            .opened(&volume(&["l0"], "l1"), By::Worker, false)
                            .is_ok()
                    {
                        assert!(
                            when >= against,
                            "opened by an answer from {when}, and a word from {against} was against it"
                        );
                        opened += 1;
                        keep.closed(&name());
                    }
                }
                _ => {}
            }
        }
    }
    assert!(opened > 50 && asked_again > 50 && other_orders > 50);
}

#[test]
fn a_question_whose_answer_does_not_count_is_asked_again() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let (asked, was_asked) = channel();
    let (go, may_go) = channel();
    let mut worker = Worker::with(volume(&["l0"], "l1"), Vec::new());
    worker.asked = Some((Mutex::new(asked), Mutex::new(may_go)));
    let kept = asking(&keep, worker);
    let answer = std::thread::spawn(move || kept.volume(&name()));
    was_asked.recv().unwrap();
    asking(&keep, elsewhere("w2")).volume(&name()).unwrap();
    go.send(()).unwrap();
    was_asked.recv().unwrap();
    go.send(()).unwrap();
    answer.join().unwrap().unwrap();
    keep.opened(&volume(&["l0"], "l1"), By::Worker, false)
        .unwrap();
}

/// The vmm of a machine that went on may be asked for its table again after
/// the worker is back; the one of a machine started anew has none to give.
#[test]
fn only_the_vmm_of_a_machine_that_went_on_owes_the_requests_of_a_crash() {
    let server = Server::new();
    let keep = server.boots("a", None);
    opens(&keep, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    let owed = |keep: &Keep, pid| *keep.table(&name(), pid).owed.lock().unwrap();
    assert_eq!(owed(&keep, 7), Owed::Nothing);
    keep.has_table(&name()).unwrap();
    let table = keep.disk(&name()).join("inflight");
    fs::write(&table, "").unwrap();
    assert_eq!(owed(&keep, 8), Owed::Nothing);

    fs::rename(&table, table.with_extension("lost")).unwrap();
    let keep = server.boots("b", Some("a"));
    assert_eq!(owed(&keep, 7), Owed::Open, "nobody knows what was open");
    let refused = keep.has_table(&name());
    assert!(matches!(
        refused,
        Err(EngineError::Refused {
            why: Refusal::NoTable,
            ..
        })
    ));
    fs::rename(table.with_extension("lost"), &table).unwrap();
    keep.has_table(&name()).unwrap();

    let keep = server.boots("b", Some("b"));
    assert_eq!(owed(&keep, 7), Owed::Open);
    assert_eq!(owed(&keep, 8), Owed::Open, "no worker started another");
    keep.worker_is_back().unwrap();
    assert_eq!(owed(&keep, 8), Owed::Open);
    assert_eq!(owed(&keep, 9), Owed::Unsaid);
    *keep.table(&name(), 9).owed.lock().unwrap() = Owed::Nothing;
    assert_eq!(owed(&keep, 9), Owed::Nothing);
}

/// Told dropped, the cluster gives the disk to any other server.
#[test]
fn the_worker_is_told_of_a_drop_once_the_answer_is_gone() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let worker = Arc::new(Worker::with(volume(&[], "l1"), Vec::new()));
    let kept = Kept {
        keep: keep.clone(),
        link: worker.clone(),
    };
    keep_open(&kept);
    let told = || worker.told.lock().unwrap().len();
    sticks(&server);
    std::thread::scope(|threads| {
        // The volume's next order waits until this one is told.
        let dropping = threads.spawn(|| drops(&kept));
        std::thread::sleep(super::AGAIN / 2);
        assert!(!dropping.is_finished());
        assert_eq!(told(), 0, "a stale answer is still there");
        comes_loose(&server);
        dropping.join().unwrap();
    });
    assert_eq!(told(), 1);
    assert!(!server.answer().exists());
}

/// Told of it, the cluster grants the place to any other disk.
#[test]
fn the_worker_is_told_of_a_place_given_back_once_no_kept_answer_names_it() {
    let server = Server::new();
    let worker = Arc::new(Worker::with(
        volume(&[], "l1"),
        vec![held(1, "l1"), held(2, "l1")],
    ));
    let kept = Kept {
        keep: server.boots("a", None),
        link: worker.clone(),
    };
    keep_open(&kept);
    let told = || worker.told.lock().unwrap().len();
    sticks(&server);
    kept.tell(Told::GivenBack {
        layer: disk("l1"),
        segments: vec![(PoolName::from("pool"), 1)],
    });
    // Longer than it takes to try again.
    std::thread::sleep(super::AGAIN * 3 / 2);
    assert_eq!(told(), 0, "a stale answer is still there");
    comes_loose(&server);
    until(|| told() == 1);
    let (_, places) = server
        .boots("a", Some("a"))
        .saved(&name())
        .unwrap()
        .unwrap();
    assert_eq!(places, [held(2, "l1")]);
}

/// A storage server since a crash. The worker, once it is asked, says that
/// another server has the disk.
pub(crate) struct Lost {
    server: Server,
    pub(crate) engine: Arc<crate::engine::Engine>,
    pub(crate) volume: VolumeName,
}

impl Lost {
    pub(crate) fn since_a_crash() -> Self {
        let server = Server::new();
        let answer = volume(&[], "l1");
        let first = Self::engine_of(&server, &server.boots("a", None), answer.clone());
        first.warm(&name()).unwrap();
        assert!(first.stop());
        fs::write(server.answer().with_file_name("inflight"), []).unwrap();
        let gone = Volume {
            open: Some("w2".into()),
            ..answer
        };
        let engine = Self::engine_of(&server, &server.boots("b", Some("a")), gone);
        Self {
            server,
            engine,
            volume: name(),
        }
    }

    /// The crash came while a move was bringing the disk here.
    pub(crate) fn since_a_crash_in_a_move() -> Self {
        let server = Server::new();
        taken_over(&server.boots("a", None));
        let mut gone = volume(&[], "l1");
        gone.open = Some("there".into());
        let engine = Self::engine_of(&server, &server.boots("b", Some("a")), gone);
        Self {
            server,
            engine,
            volume: name(),
        }
    }

    fn engine_of(server: &Server, keep: &Arc<Keep>, answer: Volume) -> Arc<crate::engine::Engine> {
        let file = crate::config::PoolSource::File {
            path: server.dir.path().join("pool"),
            size: 4 * crate::engine::CHUNK,
        };
        let engine = crate::engine::Engine::new(crate::engine::EngineConfig {
            node: "here".into(),
            local: server.local(),
            pools: crate::pools::open(&[("pool".to_owned(), file)].into()).unwrap(),
            chunk: crate::engine::CHUNK,
            segment: crate::engine::SEGMENT,
            cluster: Arc::new(asking(keep, Worker::with(answer, Vec::new()))),
            pieces: 4,
        })
        .unwrap();
        engine.keep_through_crash(keep.clone());
        engine
    }

    /// The worker comes and is asked, as the link has it done.
    pub(crate) fn word_comes(&self) {
        let keep = self.engine.kept().unwrap();
        assert_eq!(keep.worker_is_back().unwrap(), [name()]);
        assert!(self.engine.agree(&name()).is_err());
    }

    pub(crate) fn lose_table(&self) {
        fs::remove_file(self.server.answer().with_file_name("inflight")).unwrap();
    }

    pub(crate) fn folder(&self) -> &Path {
        self.server.dir.path()
    }
}

fn until(done: impl Fn() -> bool) {
    let began = std::time::Instant::now();
    while !done() {
        assert!(began.elapsed() < std::time::Duration::from_secs(20));
        std::thread::sleep(std::time::Duration::from_millis(10));
    }
}

fn keep_open(kept: &Kept) {
    let (volume, _) = kept.volume(&name()).unwrap();
    kept.keep.opened(&volume, By::Worker, false).unwrap();
}

#[test]
fn a_disk_dropped_before_the_worker_s_word_waits_until_the_worker_has_it_opened_again() {
    let server = Server::new();
    opens(
        &server.boots("a", None),
        Worker::with(volume(&["l0"], "l1"), Vec::new()),
    );
    let second = server.boots("b", Some("a"));
    second.saved(&name()).unwrap().unwrap();
    second.worker_is_back().unwrap();
    let kept = asking(&second, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    let waits = || ["l0", "l1"].map(|layer| second.waits_for_word(&layer.into()));
    assert_eq!(waits(), [true, true]);
    drops(&kept);
    assert_eq!(waits(), [true, true]);
    keep_open(&kept);
    assert_eq!(waits(), [false, false]);
}

#[test]
fn a_disk_that_is_lost_while_it_is_opened_stays_closed_until_it_is_ours_again() {
    let server = Server::new();
    let answer = volume(&["l0"], "l1");
    opens(
        &server.boots("a", None),
        Worker::with(answer.clone(), Vec::new()),
    );
    let second = server.boots("b", Some("a"));
    let opens_as_saved = || second.opened(&answer, By::Kept, false);
    let saved = second.saved(&name()).unwrap().unwrap();
    assert_eq!(saved.0, answer);
    second.worker_is_back().unwrap();
    asking(&second, elsewhere("w2")).volume(&name()).unwrap();
    match opens_as_saved() {
        Err(EngineError::Refused { why, .. }) => {
            assert_eq!(why.to_string(), "server w2 has it open");
        }
        other => panic!("not refused: {other:?}"),
    }
    let waits = || ["l0", "l1"].map(|layer| second.waits_for_word(&layer.into()));
    assert_eq!(waits(), [true, true], "they are another server's");
    // It came back by the cluster's own ways.
    let kept = asking(&second, Worker::with(answer.clone(), Vec::new()));
    kept.volume(&name()).unwrap();
    assert!(opens_as_saved().is_err(), "what was kept is old by now");
    second.opened(&answer, By::Worker, false).unwrap();
    assert_eq!(waits(), [false, false]);
    let third = server.boots("c", Some("b"));
    assert_eq!(third.saved(&name()).unwrap().unwrap().0, answer);
}

/// The storage server alone starts again: what is kept is of the one before,
/// and the cluster can have given the disk away in between.
#[test]
fn a_server_that_starts_again_asks_about_the_disks_kept_before_it() {
    let server = Server::new();
    opens(
        &server.boots("a", None),
        Worker::with(volume(&[], "l1"), Vec::new()),
    );
    let again = server.boots("a", None);
    assert_eq!(again.worker_is_back().unwrap(), [name()]);
    asking(&again, elsewhere("w2")).volume(&name()).unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).unwrap()).to_string(),
        "server w2 has it open"
    );
}

/// The storage server that starts again finds a place to give back before the
/// disk is open.
#[test]
fn a_place_given_back_before_the_disk_is_open_again_leaves_the_file_too() {
    let server = Server::new();
    let ours = || Worker::with(volume(&[], "l1"), vec![held(1, "l1"), held(2, "l1")]);
    opens(&server.boots("a", None), ours());
    let kept = asking(&server.boots("a", None), ours());
    kept.volume(&name()).unwrap();
    kept.tell(Told::GivenBack {
        layer: disk("l1"),
        segments: vec![(PoolName::from("pool"), 1)],
    });
    let after = server.boots("a", Some("a")).saved(&name()).unwrap();
    assert_eq!(after.unwrap().1, [held(2, "l1")]);
}

#[test]
fn a_disk_deleted_while_it_is_served_is_not_kept_again_by_what_comes_later() {
    let server = Server::new();
    let keep = server.boots("a", None);
    opens(&keep, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    keep.word(&mut keep.records(), &name(), None).unwrap();
    keep.note(
        &Change::Granted(disk("l0"), vec![held(7, "l0")]),
        false,
        || {},
    )
    .unwrap();
    assert_eq!(
        why(server.boots("a", Some("a")).saved(&name()).unwrap()),
        Refusal::Missing
    );
}

/// The worker says that the disk is another server's, which cannot be kept,
/// and then that it is ours: the machine was ended on the word before.
#[test]
fn a_disk_once_lost_is_kept_as_lost_whatever_the_worker_says_next() {
    let server = Server::new();
    let ours = || Worker::with(volume(&["l0"], "l1"), Vec::new());
    opens(&server.boots("a", None), ours());
    let second = server.boots("b", Some("a"));
    opens_as_kept(&second);
    second.worker_is_back().unwrap();
    let stale = fs::read(server.answer()).unwrap();
    sticks(&server);
    assert!(asking(&second, elsewhere("w2")).volume(&name()).is_err());
    assert!(second.still_ours(&name()).is_err());
    comes_loose(&server);
    fs::write(server.answer(), stale).unwrap();
    asking(&second, ours()).volume(&name()).unwrap();
    assert!(second.still_ours(&name()).is_err());
    assert_eq!(
        why(server.boots("c", Some("b")).saved(&name()).unwrap()).to_string(),
        "server w2 has it open"
    );
}

/// The folder can be neither written nor cleared when the worker says that the
/// disk is another server's, or nobody's, and the next crash comes before the
/// next try: what is there still says that it is served here.
#[test]
fn a_disk_lost_is_refused_after_a_crash_that_came_before_it_could_be_kept_as_lost() {
    for on in [Some("w2"), None] {
        let server = Server::new();
        let ours = || Worker::with(volume(&["l0"], "l1"), Vec::new());
        opens(&server.boots("a", None), ours());
        let second = server.boots("b", Some("a"));
        opens_as_kept(&second);
        second.worker_is_back().unwrap();
        let stale = fs::read(server.answer()).unwrap();
        sticks(&server);
        match on {
            Some(on) => assert!(asking(&second, elsewhere(on)).volume(&name()).is_err()),
            None => assert!(second.word(&mut second.records(), &name(), None).is_err()),
        }
        comes_loose(&server);
        fs::write(server.answer(), stale).unwrap();
        let third = server.boots("c", Some("b"));
        assert_eq!(why(third.saved(&name()).unwrap()), Refusal::Lost);

        // A worker that opens it here again says something newer.
        opens(&server.boots("c", None), ours());
        let next = server.boots("d", Some("c"));
        assert!(next.saved(&name()).unwrap().is_ok());
    }
}

/// The disk is opened again between the decision to tell of its drop once more
/// and the telling.
#[test]
fn a_drop_told_late_leaves_a_disk_opened_again_alone() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let worker = Arc::new(Worker::with(volume(&[], "l1"), vec![held(1, "l1")]));
    let kept = Kept {
        keep: keep.clone(),
        link: worker.clone(),
    };
    keep_open(&kept);
    sticks(&server);
    let (again, tells_again) = channel();
    let (go, may_go) = channel();
    *keep.before_again.lock().unwrap() = Some(Box::new(move || {
        again.send(()).unwrap();
        may_go.recv().unwrap();
    }));
    let telling = {
        let kept = kept.clone();
        std::thread::spawn(move || drops(&kept))
    };
    tells_again.recv().unwrap();
    comes_loose(&server);
    keep_open(&kept);
    go.send(()).unwrap();
    telling.join().unwrap();
    assert!(worker.told.lock().unwrap().is_empty());
    assert!(server.answer().exists());
    // Let go again it is told of, once.
    *keep.before_again.lock().unwrap() = None;
    drops(&kept);
    assert_eq!(worker.told.lock().unwrap().len(), 1);
    assert!(!server.answer().exists());
}

/// A storage server started again in the same Linux would take the kept
/// answers for new ones as long as that file is there.
#[test]
fn a_worker_is_back_only_once_what_allows_the_kept_answers_is_gone() {
    let server = Server::new();
    let first = server.boots("a", None);
    opens(
        &first,
        Worker::with(volume(&["l0"], "l1"), vec![held(1, "l1")]),
    );
    let second = server.boots("b", Some("a"));
    let permission = server.dir.path().join("raised");
    fs::remove_file(&permission).unwrap();
    fs::create_dir(&permission).unwrap();
    assert!(second.worker_is_back().is_err(), "it cannot be removed");
    assert!(second.raised());
    assert!(second.saved(&name()).is_some(), "served from what was kept");
    fs::remove_dir(&permission).unwrap();
    assert_eq!(second.worker_is_back().unwrap(), [name()]);
    assert!(!second.raised());
    assert_eq!(second.worker_is_back().unwrap(), []);
}

#[test]
fn how_far_a_log_was_answered_is_known_after_a_crash_or_the_disk_is_refused() {
    let server = Server::new();
    let first = server.boots("a", None);
    let mark = first.mark(&"l1".into(), 3).unwrap();
    opens(&first, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    mark.reached(7);
    let second = server.boots("b", Some("a"));
    let answered = |layer: &str| {
        let answered = second.answered(&layer.into(), false);
        answered.map_err(|refused| refused.to_string())
    };
    assert_eq!(answered("l1"), Ok(Some(7)));
    assert_eq!(answered("of no kept disk"), Ok(None));
    let missing = answered("l0").unwrap_err();
    assert!(missing.contains("layer l0") && missing.contains("its mark is missing"));
    let path = second.mark_of(&"l1".into());
    let whole = fs::read(&path).unwrap();
    for damaged in [&whole[..100], &[&whole[..99], &[1], &whole[100..]].concat()] {
        fs::write(&path, damaged).unwrap();
        assert!(answered("l1").unwrap_err().contains("its mark is damaged"));
    }
}

/// Without the answers nothing would say that its marks count.
#[test]
fn a_server_that_cannot_read_what_it_kept_does_not_start() {
    let server = Server::new();
    let first = server.boots("a", None);
    opens(&first, Worker::with(volume(&[], "l1"), Vec::new()));
    fs::remove_file(server.answer()).unwrap();
    fs::create_dir(server.answer()).unwrap();
    let raised = server.dir.path().join("raised");
    let again = Keep::open(&server.root(), &raised, "here", &boot("a")).unwrap();
    let why = again.with_store("store".into(), &server.local());
    let why = why.unwrap_err().to_string();
    assert!(why.contains("answer cannot be read"), "{why}");
}

/// A damaged answer names no disk, and the marks of its layers are all that
/// says what was answered.
#[test]
fn the_mark_of_a_disk_whose_answer_is_damaged_counts_until_the_disk_was_another_server_s() {
    for answer in [Some("here"), Some("there"), None] {
        let server = Server::new();
        let first = server.boots("a", None);
        first.mark(&"l1".into(), 7).unwrap();
        opens(&first, Worker::with(volume(&["l0"], "l1"), Vec::new()));
        fs::write(server.answer(), b"ayw-ans1 torn").unwrap();
        let second = server.boots("b", Some("a"));
        assert_eq!(why(second.saved(&name()).unwrap()), Refusal::Damaged);
        second.worker_is_back().unwrap();
        if let Some(on) = answer {
            asking(&second, elsewhere(on)).volume(&name()).unwrap();
        }
        let counts = (answer != Some("there")).then_some(7);
        assert_eq!(
            second.answered(&"l1".into(), false).unwrap(),
            counts,
            "{answer:?}"
        );
    }
}

/// It is written down, but the server that reads it next has it as no disk of
/// its own.
#[test]
fn the_marks_of_a_disk_that_was_another_server_s_do_not_count_after_a_restart_either() {
    let server = Server::new();
    let first = server.boots("a", None);
    first.mark(&"l1".into(), 7).unwrap();
    opens(&first, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    first.closed(&name());
    asking(&first, elsewhere("there")).volume(&name()).unwrap();
    let again = server.boots("a", None);
    assert_eq!(again.answered(&"l1".into(), false).unwrap(), None);
}

/// The other server can have gone on from what the pool had.
#[test]
fn a_disk_that_was_another_server_s_since_is_not_held_against_its_marks() {
    let server = Server::new();
    let first = server.boots("a", None);
    first.mark(&"l1".into(), 7).unwrap();
    opens(&first, Worker::with(volume(&["l0"], "l1"), Vec::new()));
    let second = server.boots("b", Some("a"));
    second.worker_is_back().unwrap();
    let kept = asking(&second, elsewhere("there"));
    kept.volume(&name()).unwrap();
    assert_eq!(second.answered(&"l1".into(), false).unwrap(), None);
}

#[test]
fn a_mark_goes_with_the_last_disk_that_has_the_layer() {
    let server = Server::new();
    let keep = server.boots("a", None);
    let kept = opens(&keep, Worker::with(volume(&["l0", "l1"], "l2"), Vec::new()));
    // A copy of the disk, which has the first layer too.
    let copy = VolumeName::from("vm/copy");
    let of_copy = Volume {
        name: copy.clone(),
        ..volume(&["l0"], "l3")
    };
    let asked = asking(&keep, Worker::with(of_copy, Vec::new()));
    let (found, _) = asked.volume(&copy).unwrap();
    keep.opened(&found, By::Worker, false).unwrap();
    let marked = || ["l0", "l1", "l2"].map(|layer| keep.mark_of(&layer.into()).exists());
    for layer in ["l0", "l1", "l2"] {
        keep.mark(&layer.into(), 1).unwrap();
    }
    kept.tell(Told::Whole {
        layer: disk("l1"),
        of: None,
    });
    assert_eq!(marked(), [true, false, true]);
    drops(&kept);
    assert_eq!(marked(), [true, false, false]);
    keep.closed(&copy);
    kept.tell(Told::Dropped(copy));
    assert_eq!(marked(), [false, false, false]);
}
