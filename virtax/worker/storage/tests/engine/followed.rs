//! A storage server that starts again goes on with each disk in the layer that
//! its own freeze made, whatever the cluster heard of the freeze. The tests are
//! virtax's own, of its version 0.1.21, but for those that say otherwise.

use super::*;

const SIZE: u64 = 16 * MIB;

/// How the storage server went away.
#[derive(Clone, Copy)]
enum Away {
    /// Stopped, its threads waited for.
    Stopped,
    /// Killed: halted at once, its work cut where it was. Its threads are let
    /// end before the next one starts, as a killed program's are gone: in one
    /// test program a halted engine's threads would else go on beside the
    /// next one's on the same disk and pool.
    Killed,
}

fn away(engine: &Engine, how: Away) {
    let _ = match how {
        Away::Stopped => engine.stop(),
        Away::Killed => {
            let _ = engine.stop_within(Duration::ZERO);
            let ended = engine.stop();
            assert!(ended, "the halted engine's threads have ended");
            ended
        }
    };
}

/// The record of `v` once its storage server let it go: a let-go freezes
/// the live layer `live` too, into the layer its last Frozen names, and the
/// disk is then open on `open`.
fn let_go_in_the_record(place: &Place, frozen: &[&str], live: &str, open: &str) {
    let named = place
        .record
        .told()
        .into_iter()
        .filter_map(|told| match told {
            Told::Frozen { volume, live, .. } if volume == VolumeName::from("v") => Some(live),
            _ => None,
        })
        .next_back()
        .expect("the let-go told its freeze");
    // As the worker answers its storage server: a frozen layer whole with
    // nothing in the pool (frozen with nothing written to it) is left out.
    let chain: Vec<&str> = frozen
        .iter()
        .copied()
        // A live layer with nothing in it is not frozen again at a let-go.
        .chain((named.as_str() != live).then_some(live))
        .filter(|layer| {
            !place
                .record
                .wholes_of(&AnyLayer::Disk(LayerName::from(*layer)))
                .iter()
                .any(|of| of.as_ref().is_some_and(BTreeSet::is_empty))
        })
        .collect();
    place
        .record
        .put("v", SIZE, &chain, Some(named.as_str()), Some(open));
}

/// The record's view for worker-0, deaf to every Frozen once `deaf` is set:
/// a freeze the cluster never hears of.
struct DeafToFrozen {
    inner: Arc<View>,
    deaf: Arc<AtomicBool>,
}

impl Cluster for DeafToFrozen {
    fn volume(&self, volume: &VolumeName) -> Result<(Volume, Vec<Segment>), Asking<NoSuchVolume>> {
        self.inner.volume(volume)
    }
    fn segment(&self, layer: AnyLayer) -> Result<Segment, Asking<PoolFull>> {
        self.inner.segment(layer)
    }
    fn lend(&self, layer: AnyLayer, count: u32, returns: u32) -> Vec<Segment> {
        self.inner.lend(layer, count, returns)
    }
    fn layer(&self, layer: &MemoryLayerName) -> Result<Vec<Segment>, Asking<NoSuchLayer>> {
        self.inner.layer(layer)
    }
    fn state(&self, point: &PointId) -> Result<Vec<Segment>, Asking<NoSuchPoint>> {
        self.inner.state(point)
    }
    fn place(&self, on: &PoolName, at: u64) -> Result<Vec<Segment>, String> {
        self.inner.place(on, at)
    }
    fn tell(&self, told: Told) {
        if matches!(told, Told::Frozen { .. }) && self.deaf.load(Ordering::SeqCst) {
            return;
        }
        self.inner.tell(told);
    }
}

/// worker-0's storage server over `pool`, its cluster deaf to Frozen while
/// `deaf` is set.
fn deaf_server(place: &Place, pool: Arc<dyn PoolIo>, deaf: &Arc<AtomicBool>) -> Arc<Engine> {
    Engine::new(EngineConfig {
        node: NodeName::from("worker-0"),
        local: place.dir.path().join("worker-0"),
        pools: HashMap::from([(PoolName::from("pool-a"), pool)]),
        chunk: place.chunk,
        segment: place.segment,
        cluster: Arc::new(DeafToFrozen {
            inner: place.record.view("worker-0"),
            deaf: Arc::clone(deaf),
        }),
        pieces: virtax_storage::engine::PIECES,
    })
    .expect("an engine")
}

/// The storage server freezes the disk's live layer and the cluster never
/// hears of it; the machine writes on and flushes; the storage server goes
/// away and starts again. Every flushed write reads back, on the disk had
/// again and, once it is let go, on another worker. `pushed`: the frozen
/// layer was all in the pool before the server went away, or not (its
/// pushes held).
fn a_freeze_the_cluster_missed(how: Away, pushed: bool) {
    a_freeze_the_cluster_missed_then(how, pushed, true, Some("worker-0"));
}

/// As [`a_freeze_the_cluster_missed`]; `warm`: the disk is had again on
/// the storage server started again, or let go there without it. The disk is
/// `open` there still, or nobody holds it any more.
fn a_freeze_the_cluster_missed_then(how: Away, pushed: bool, warm: bool, open: Option<&str>) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    place
        .record
        .put("v", SIZE, &[], Some("v-0"), Some("worker-0"));
    let deaf = Arc::new(AtomicBool::new(false));
    // Not pushed: the pool holds every push of this storage server.
    let gated = Arc::new(WritesHeld::new(place.base()));
    if pushed {
        gated.let_go();
    }
    let first = deaf_server(&place, Arc::clone(&gated) as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    let mut model = Model::new(SIZE);
    // Few writes while nothing is pushed: each waits at the layer's bound.
    let writes = if pushed { 100 } else { 6 };
    scribble(&mut model, &disk, 71, writes);
    disk.flush().expect("a flush");
    deaf.store(true, Ordering::SeqCst);
    first
        .freeze(&volume, LayerName::from("v-1"))
        .expect("a freeze the cluster does not hear of");
    scribble(&mut model, &disk, 73, writes);
    disk.flush()
        .expect("a flush: the writes after the freeze are answered");
    if pushed {
        settle(&first);
    }
    drop(disk);
    match pushed {
        true => away(&first, how),
        false => {
            let _ = first.stop_within(Duration::ZERO);
            gated.fail();
            assert!(first.stop(), "the halted engine's threads have ended");
        }
    }
    drop(first);
    deaf.store(false, Ordering::SeqCst);
    place.record.put("v", SIZE, &[], Some("v-0"), open);
    let again = place.worker("worker-0");
    if warm {
        let disk = again
            .warm(&volume)
            .expect("the disk is had again after its storage server started again");
        model.check(&disk);
        scribble(&mut model, &disk, 74, 50);
        disk.flush().expect("a flush");
        model.check(&disk);
        drop(disk);
    }
    again.drop_volume(&volume).expect("the disk is let go");
    let _ = again.stop();
    // The record as the told-again freeze has it: v-0 frozen, v-1 live.
    let_go_in_the_record(&place, &["v-0"], "v-1", "worker-2");
    let elsewhere = place.worker("worker-2");
    let disk = elsewhere
        .warm(&volume)
        .expect("the disk opens on another worker");
    model.check(&disk);
    drop(disk);
    let _ = elsewhere.stop();
}

#[test]
fn a_write_flushed_after_a_freeze_the_cluster_missed_reads_back_after_a_stop() {
    a_freeze_the_cluster_missed(Away::Stopped, true);
}

#[test]
fn a_write_flushed_after_a_freeze_the_cluster_missed_reads_back_after_a_kill() {
    a_freeze_the_cluster_missed(Away::Killed, true);
}

#[test]
fn a_write_flushed_after_a_freeze_the_cluster_missed_reads_back_with_the_frozen_layer_not_yet_pushed()
 {
    a_freeze_the_cluster_missed(Away::Killed, false);
}

#[test]
fn a_write_flushed_after_a_freeze_the_cluster_missed_reads_back_after_a_let_go_with_no_warm() {
    a_freeze_the_cluster_missed_then(Away::Stopped, true, false, Some("worker-0"));
}

/// Not virtax's: nobody holds the disk when it is had here again. A server that
/// refused it as another one's lets it go unopened, and then it starts here.
#[test]
fn a_write_flushed_after_a_freeze_the_cluster_missed_reads_back_when_nobody_holds_the_disk() {
    for pushed in [true, false] {
        a_freeze_the_cluster_missed_then(Away::Stopped, pushed, true, None);
    }
}

/// Not virtax's: an order to let the disk go comes when nobody holds it any
/// more, and another server can be about to open it. It is not opened here and
/// no freeze of it is told. If it starts here after all, all of it is there.
#[test]
fn a_disk_that_nobody_holds_is_let_go_unopened_and_keeps_what_the_cluster_missed() {
    for pushed in [true, false] {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let ours = Some("worker-0");
        place.record.put("v", SIZE, &[], Some("v-0"), ours);
        let deaf = Arc::new(AtomicBool::new(true));
        let mut model = Model::new(SIZE);
        let first = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
        let disk = first.warm(&volume).expect("warm");
        scribble(&mut model, &disk, 21, 30);
        let frozen = first.freeze(&volume, LayerName::from("v-1"));
        frozen.expect("a freeze the cluster does not hear of");
        scribble(&mut model, &disk, 22, 30);
        disk.flush().expect("a flush");
        if pushed {
            settle(&first);
        }
        drop(disk);
        away(&first, Away::Killed);
        place.record.put("v", SIZE, &[], Some("v-0"), None);
        let before = place.record.told().len();
        let again = place.worker("worker-0");
        again.drop_volume(&volume).expect("the disk is let go");
        let told = place.record.told().split_off(before);
        assert!(
            !told.iter().any(|told| matches!(told, Told::Frozen { .. })),
            "a freeze is told of a disk that nobody holds: {told:?}"
        );
        assert!(
            told.iter().any(|told| matches!(told, Told::Dropped(_))),
            "it is not told let go: {told:?}"
        );
        let disk = again.warm(&volume).expect("the disk starts here");
        model.check(&disk);
        drop(disk);
        let _ = again.stop();
    }
}

/// Not virtax's: another server took the frozen layer over, wrote nothing, and
/// closed it. Only its map says so in the pool, and the cluster did not hear of
/// that either. What is here of an older life is not laid over it.
#[test]
fn a_layer_that_another_worker_closed_unwritten_is_not_followed_by_ours() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let gated = Arc::new(WritesHeld::new(place.base()));
    let mut lost = Model::new(SIZE);
    let first = deaf_server(&place, Arc::clone(&gated) as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    gated.let_go();
    scribble(&mut lost, &disk, 23, 60);
    disk.flush().expect("a flush");
    settle(&first);
    gated.hold();
    scribble(&mut lost, &disk, 24, 4);
    let frozen = first.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    scribble(&mut lost, &disk, 25, 4);
    drop(disk);
    let _ = first.stop_within(Duration::ZERO);
    gated.fail();
    assert!(first.stop(), "the halted engine's threads have ended");

    let theirs = Some("worker-1");
    place.record.put("v", SIZE, &[], Some("v-0"), theirs);
    let other = place.worker("worker-1");
    let disk = other.warm(&volume).expect("taken over on worker-1");
    drop(disk);
    let frozen = other.freeze(&volume, LayerName::from("v-w"));
    frozen.expect("a freeze that the record does not get");
    settle(&other);
    away(&other, Away::Stopped);

    place.record.put("v", SIZE, &[], Some("v-0"), None);
    let before = place.record.told().len();
    let again = place.worker("worker-0");
    let refused = again.warm(&volume).err().expect("the disk is refused");
    assert!(
        matches!(&refused, EngineError::FrozenInPool { by, .. } if by == "worker-1"),
        "{refused}"
    );
    let told = place.record.told().split_off(before);
    assert!(
        !told.iter().any(|told| matches!(told, Told::Frozen { .. })),
        "a freeze is told of a layer that worker-1 closed: {told:?}"
    );
    let _ = again.stop();
}

/// A gap that is known and open: docs/LIMITS.md, "A third one was there too".
/// The cluster agrees to a snapshot after it missed a freeze, while the storage
/// server is away. Its record goes on behind the old layer without the one that
/// the freeze made, and nothing says so.
#[test]
fn known_gap_a_snapshot_agreed_after_a_missed_freeze_leaves_out_what_was_written_since() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let mut model = Model::new(SIZE);
    let first = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    scribble(&mut model, &disk, 26, 30);
    let frozen = first.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    let mut older = vec![0; 4096];
    disk.read(0, &mut older).expect("a read");
    let since: Vec<u8> = older.iter().map(|byte| byte ^ 255).collect();
    disk.write(0, &since).expect("a write");
    disk.flush().expect("a flush");
    settle(&first);
    drop(disk);
    away(&first, Away::Stopped);
    place.record.put("v", SIZE, &["v-0"], Some("v-p"), ours);
    let again = place.worker("worker-0");
    let disk = again.warm(&volume).expect("nothing refuses it");
    let mut read = vec![0; 4096];
    disk.read(0, &mut read).expect("a read");
    assert!(read == older, "closed now? Then the line goes too");
    drop(disk);
    let _ = again.stop();
}

/// Two layers on the worker's disk say they follow the record's live layer
/// (a refused freeze's dir left behind, and a missed freeze's): which a
/// freeze made is not known, so the disk is refused in words naming both,
/// never opened at either.
#[test]
fn a_disk_two_layers_here_say_they_follow_is_refused_naming_both() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    place
        .record
        .put("v", SIZE, &[], Some("v-0"), Some("worker-0"));
    let deaf = Arc::new(AtomicBool::new(false));
    let first = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    let mut model = Model::new(SIZE);
    scribble(&mut model, &disk, 81, 50);
    deaf.store(true, Ordering::SeqCst);
    first
        .freeze(&volume, LayerName::from("v-1"))
        .expect("a freeze the cluster does not hear of");
    scribble(&mut model, &disk, 82, 50);
    drop(disk);
    let _ = first.stop();
    drop(first);
    // A second layer's dir that says it follows v-0, as one a refused
    // freeze could not remove would have. (Its last line is not virtax's: how
    // far this server had v-0.)
    let layers = place.dir.path().join("worker-0").join("layers");
    let left = layers.join("v-9");
    std::fs::create_dir_all(&left).expect("a left dir");
    std::fs::write(left.join("follows"), "v-0\nv-9\n0 99\n").expect("its record");
    let again = place.worker("worker-0");
    let refused = again.warm(&volume).err().expect("the disk is refused");
    let said = refused.to_string();
    assert!(
        said.contains("v-1") && said.contains("v-9") && said.contains("v-0"),
        "the refusal names both layers and the one they follow: {said}"
    );
    let _ = again.stop();
}

/// A freeze the cluster never hears of, and the program ended between its
/// link's making and its write, inside the hold: the new layer's `follows`
/// is empty, and it holds no write. It reads as no link, and the disk opens
/// with every flushed write, on the disk had again and on another worker.
#[test]
fn a_disk_whose_link_was_left_empty_opens_with_every_flushed_write() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    place
        .record
        .put("v", SIZE, &[], Some("v-0"), Some("worker-0"));
    let deaf = Arc::new(AtomicBool::new(false));
    let first = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    let mut model = Model::new(SIZE);
    scribble(&mut model, &disk, 91, 50);
    disk.flush().expect("a flush");
    deaf.store(true, Ordering::SeqCst);
    first
        .freeze(&volume, LayerName::from("v-1"))
        .expect("a freeze the cluster does not hear of");
    drop(disk);
    let _ = first.stop();
    drop(first);
    let link = place
        .dir
        .path()
        .join("worker-0")
        .join("layers")
        .join("v-1")
        .join("follows");
    std::fs::write(&link, "").expect("the link left empty");
    let before = place.record.told().len();
    let again = place.worker("worker-0");
    let disk = again
        .warm(&volume)
        .expect("the disk is had again after its storage server started again");
    model.check(&disk);
    drop(disk);
    again.drop_volume(&volume).expect("the disk is let go");
    let _ = again.stop();
    // As the record would have it: v-0 frozen under the layer that the restart
    // told of.
    let told = place.record.told();
    let live = told[before..].iter().find_map(|told| match told {
        Told::Frozen { live, .. } => Some(live.clone()),
        _ => None,
    });
    let live = live.expect("v-0 told frozen again");
    let_go_in_the_record(&place, &["v-0"], live.as_str(), "worker-2");
    let elsewhere = place.worker("worker-2");
    let disk = elsewhere
        .warm(&volume)
        .expect("the disk opens on another worker");
    model.check(&disk);
    drop(disk);
    let _ = elsewhere.stop();
}

/// This worker froze its disk's live layer into another the cluster never
/// heard of, and went away before the layer was whole; another worker took
/// the layer over and wrote it, and the disk is then open nowhere. Back
/// here, nothing of the layer the freeze made is told frozen over the one
/// another worker wrote last.
#[test]
fn a_layer_another_worker_took_over_is_never_told_frozen_under_this_workers_follower() {
    for open in [None, Some("worker-0")] {
        taken_over_then(&[open]);
    }
    taken_over_then(&[None, Some("worker-0")]);
}

fn taken_over_then(opens: &[Option<&str>]) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    place
        .record
        .put("v", SIZE, &[], Some("v-0"), Some("worker-0"));
    let deaf = Arc::new(AtomicBool::new(false));
    let gated = Arc::new(WritesHeld::new(place.base()));
    let first = deaf_server(&place, Arc::clone(&gated) as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    let mut lost = Model::new(SIZE);
    scribble(&mut lost, &disk, 97, 4);
    deaf.store(true, Ordering::SeqCst);
    first
        .freeze(&volume, LayerName::from("v-1"))
        .expect("a freeze the cluster does not hear of");
    // Flushed into v-1, never pushed: lost when worker-1 takes v-0 over, as
    // a take-over loses what was not pushed.
    scribble(&mut lost, &disk, 98, 4);
    drop(disk);
    let _ = first.stop_within(Duration::ZERO);
    gated.fail();
    assert!(first.stop(), "the halted engine's threads have ended");
    drop(first);
    place
        .record
        .put("v", SIZE, &[], Some("v-0"), Some("worker-1"));
    let other = place.worker("worker-1");
    let disk = other.warm(&volume).expect("taken over on worker-1");
    // What worker-1 has of the disk, and its writes: the newest answered.
    let mut model = Model::new(SIZE);
    disk.read(0, &mut model.bytes).expect("what worker-1 has");
    scribble(&mut model, &disk, 99, 30);
    disk.flush().expect("a flush");
    drop(disk);
    settle(&other);
    away(&other, Away::Killed);
    drop(other);
    for open in opens.iter().copied() {
        place.record.put("v", SIZE, &[], Some("v-0"), open);
        let before = place.record.told().len();
        let again = place.worker("worker-0");
        // Refused in words, or read as worker-1 wrote it: never older
        // over newer.
        if let Ok(disk) = again.warm(&volume) {
            model.check(&disk);
        }
        assert!(
            !place.record.told()[before..].iter().any(|told| matches!(
                told,
                Told::Frozen { live, .. } if live.as_str() == "v-1"
            )),
            "open {open:?}: the layer this worker's freeze made is not told frozen over one another worker wrote last"
        );
        let _ = again.stop();
    }
}

/// Not virtax's: the cluster does not hear of the freeze from the next storage
/// server either. The one after that goes on in the same layer all the same.
#[test]
fn a_freeze_that_the_cluster_missed_twice_is_gone_on_in_all_the_same() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let mut model = Model::new(SIZE);
    for life in 0..3 {
        let server = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
        let disk = server.warm(&volume).expect("the disk is served");
        model.check(&disk);
        scribble(&mut model, &disk, 61 + life, 30);
        if life == 0 {
            let frozen = server.freeze(&volume, LayerName::from("v-1"));
            frozen.expect("a freeze the cluster does not hear of");
            scribble(&mut model, &disk, 71, 30);
        }
        disk.flush().expect("a flush");
        settle(&server);
        drop(disk);
        away(&server, Away::Stopped);
    }
}

/// Not virtax's: which layer follows cannot be read for a moment. The disk is
/// not opened without the writes in it, and with them after that.
#[test]
fn a_link_that_cannot_be_read_does_not_open_a_disk_without_its_writes() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let mut model = Model::new(SIZE);
    let first = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    scribble(&mut model, &disk, 51, 30);
    let frozen = first.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    scribble(&mut model, &disk, 52, 30);
    disk.flush().expect("a flush");
    drop(disk);
    away(&first, Away::Stopped);

    let layers = place.dir.path().join("worker-0").join("layers");
    let (link, aside) = (layers.join("v-1").join("follows"), layers.join("aside"));
    std::fs::rename(&link, &aside).expect("the link");
    std::os::unix::fs::symlink("follows", &link).expect("a link to itself");
    let again = place.worker("worker-0");
    let refused = again.warm(&volume).err().expect("the disk is refused");
    let said = refused.to_string();
    assert!(
        said.contains(&format!("reading {}", link.display())),
        "{said}"
    );
    std::fs::remove_file(&link).expect("the link to itself");
    std::fs::rename(&aside, &link).expect("the link");
    let disk = again.warm(&volume).expect("the disk is served");
    model.check(&disk);
    drop(disk);
    let _ = again.stop();
}

/// The disk `v` leaves `from` for `to` at the switch of a live move, with what
/// the cluster's record says after it. `to` has not taken it over yet.
fn switched_to(
    place: &Place,
    from: (&Engine, &str),
    to: (&Engine, &str),
) -> virtax_storage::engine::Tail {
    let volume = VolumeName::from("v");
    to.0.follow(&volume, None).expect("a follow");
    let within = Duration::from_secs(30);
    let tail = from.0.release(&volume, within).expect("a release").tail;
    super::follow::switched(place, "v-0", from.1, to.1);
    super::follow::left_at(place, "v-0", tail.end, tail.seq);
    tail
}

/// The disk `v` moves from `from` to `to`, as a live move brings it.
fn moved(place: &Place, from: (&Engine, &str), to: (&Engine, &str)) {
    let volume = VolumeName::from("v");
    let tail = switched_to(place, from, to);
    let taken = to.0.take_over(&volume, &tail, false);
    taken.expect("a take-over");
    from.0.give_up_volume(&volume).expect("given up");
}

/// The storage server `here` of worker-0 has `v` with live layer v-0, and the
/// cluster does not hear what it tells. It freezes the disk, the machine writes
/// on, and the next storage server has all of it.
fn goes_on_after_a_missed_freeze(place: &Place, here: &Engine, model: &mut Model) {
    let volume = VolumeName::from("v");
    let disk = here.warm(&volume).expect("the disk is here");
    scribble(model, &disk, 32, 30);
    let frozen = here.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    scribble(model, &disk, 33, 90);
    disk.flush().expect("a flush");
    settle(here);
    drop(disk);
    away(here, Away::Stopped);

    let again = place.worker("worker-0");
    let disk = again.warm(&volume).expect("the disk is served");
    model.check(&disk);
    drop(disk);
    let _ = again.stop();
}

/// Worker-1 has the disk `v` and writes it.
fn written_on_worker_1(place: &Place, model: &mut Model) -> Arc<Engine> {
    let volume = VolumeName::from("v");
    let theirs = Some("worker-1");
    place.record.put("v", SIZE, &[], Some("v-0"), theirs);
    let source = place.worker("worker-1");
    let disk = source.warm(&volume).expect("warm");
    scribble(model, &disk, 31, 60);
    disk.flush().expect("a flush");
    source
}

/// Not virtax's, which goes on in no layer of a disk that came by a live move:
/// the record says where the disk was left at the switch for as long as its
/// live layer is that one.
#[test]
fn a_disk_that_a_live_move_brought_goes_on_in_the_layer_of_a_missed_freeze() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let source = written_on_worker_1(&place, &mut model);
    let deaf = Arc::new(AtomicBool::new(true));
    let here = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    moved(&place, (&source, "worker-1"), (&here, "worker-0"));
    let _ = source.stop();
    goes_on_after_a_missed_freeze(&place, &here, &mut model);
}

/// Not virtax's: the worker that let the disk go here wrote nothing to it since
/// it had it itself.
#[test]
fn a_disk_that_two_live_moves_brought_goes_on_in_the_layer_of_a_missed_freeze() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let source = written_on_worker_1(&place, &mut model);
    let between = place.worker("worker-2");
    moved(&place, (&source, "worker-1"), (&between, "worker-2"));
    let _ = source.stop();
    let deaf = Arc::new(AtomicBool::new(true));
    let here = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    moved(&place, (&between, "worker-2"), (&here, "worker-0"));
    let _ = between.stop();
    goes_on_after_a_missed_freeze(&place, &here, &mut model);
}

/// Not virtax's: a live move is undone after its switch, and the disk is taken
/// back. Its worker still answers where it let the disk go.
#[test]
fn a_disk_that_was_taken_back_goes_on_in_the_layer_of_a_missed_freeze() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let mut model = Model::new(SIZE);
    let here = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    let disk = here.warm(&volume).expect("warm");
    scribble(&mut model, &disk, 31, 60);
    disk.flush().expect("a flush");
    drop(disk);
    let released = here.release(&volume, Duration::from_secs(30));
    let tail = released.expect("a release").tail;
    super::follow::left_at(&place, "v-0", tail.end, tail.seq);
    here.resume(&volume).expect("taken back");
    goes_on_after_a_missed_freeze(&place, &here, &mut model);
}

/// What a freeze here made of the disk is left over from before another worker
/// took it and wrote it so often. A live move brings the disk back. Its
/// take-over here is done or not `taken`. The next storage server does not lay
/// the old layer over what the disk is now.
fn went_and_came_back(writes: usize, taken: bool) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let gated = Arc::new(WritesHeld::new(place.base()));
    let first = deaf_server(&place, Arc::clone(&gated) as Arc<dyn PoolIo>, &deaf);
    let disk = first.warm(&volume).expect("warm");
    let mut lost = Model::new(SIZE);
    scribble(&mut lost, &disk, 41, 4);
    let frozen = first.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    scribble(&mut lost, &disk, 42, 4);
    drop(disk);
    let _ = first.stop_within(Duration::ZERO);
    gated.fail();
    assert!(first.stop(), "the halted engine's threads have ended");

    let theirs = Some("worker-1");
    place.record.put("v", SIZE, &[], Some("v-0"), theirs);
    let other = place.worker("worker-1");
    let disk = other.warm(&volume).expect("taken over on worker-1");
    let mut model = Model::new(SIZE);
    disk.read(0, &mut model.bytes).expect("what worker-1 has");
    scribble(&mut model, &disk, 43, writes);
    disk.flush().expect("a flush");
    drop(disk);
    let back = place.worker("worker-0");
    let (from, to) = ((&*other, "worker-1"), (&*back, "worker-0"));
    if taken {
        moved(&place, from, to);
        let disk = back.warm(&volume).expect("the disk came back");
        scribble(&mut model, &disk, 44, 30);
        disk.flush().expect("a flush");
        settle(&back);
    } else {
        switched_to(&place, from, to);
    }
    away(&back, Away::Stopped);
    let _ = other.stop();

    let again = place.worker("worker-0");
    let disk = again.warm(&volume).expect("the disk is served");
    model.check(&disk);
    drop(disk);
    let _ = again.stop();
}

/// Not virtax's.
#[test]
fn a_layer_from_before_a_disk_went_and_came_back_is_not_gone_on_in() {
    went_and_came_back(30, true);
}

/// Not virtax's.
#[test]
fn a_layer_from_before_a_disk_went_and_was_let_go_to_here_is_not_gone_on_in() {
    went_and_came_back(30, false);
}

/// Not virtax's: nothing in the pool says that another worker had the disk.
#[test]
fn a_layer_from_before_a_disk_went_unwritten_and_was_let_go_to_here_is_not_gone_on_in() {
    went_and_came_back(0, false);
}

/// Not virtax's: a folder that a refused freeze could not take away says that it
/// follows the live layer. The next freeze takes that record away.
#[test]
fn a_record_that_a_refused_freeze_left_does_not_close_the_disk() {
    let place = Place::small();
    let mut model = Model::new(SIZE);
    let source = written_on_worker_1(&place, &mut model);
    let deaf = Arc::new(AtomicBool::new(true));
    let here = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    moved(&place, (&source, "worker-1"), (&here, "worker-0"));
    let _ = source.stop();
    let layers = place.dir.path().join("worker-0").join("layers");
    std::fs::create_dir(layers.join("refused")).expect("a folder");
    let left = layers.join("refused").join("follows");
    std::fs::write(left, "v-0\nrefused\n0 99\n").expect("its record");
    goes_on_after_a_missed_freeze(&place, &here, &mut model);
}

/// Not virtax's: a disk that a live move brought has no layer to go on in, and
/// nothing of the frozen one is left here either. The layer that the opening
/// makes is gone on in all the same, whether or not the record says where the
/// disk was `left`.
fn made_at_an_opening_with_no_folder(left: bool) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let mut model = Model::new(SIZE);
    let source = written_on_worker_1(&place, &mut model);
    let deaf = Arc::new(AtomicBool::new(true));
    let here = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
    moved(&place, (&source, "worker-1"), (&here, "worker-0"));
    let _ = source.stop();
    let disk = here.warm(&volume).expect("the disk came");
    scribble(&mut model, &disk, 91, 30);
    disk.flush().expect("a flush");
    let frozen = here.freeze(&volume, LayerName::from("v-1"));
    frozen.expect("a freeze the cluster does not hear of");
    settle(&here);
    drop(disk);
    away(&here, Away::Stopped);
    let layers = place.dir.path().join("worker-0").join("layers");
    for gone in ["v-0", "v-1"] {
        std::fs::remove_dir_all(layers.join(gone)).expect("its folder");
    }
    if !left {
        let mut state = place.record.state.lock().expect("record");
        state.volumes.get_mut(&volume).expect("the volume").left = None;
    }
    for life in 0..2 {
        let server = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
        let disk = server.warm(&volume).expect("the disk is served");
        model.check(&disk);
        scribble(&mut model, &disk, 92 + life, 30);
        disk.flush().expect("a flush");
        settle(&server);
        drop(disk);
        away(&server, Away::Stopped);
    }
}

#[test]
fn a_layer_made_at_an_opening_with_no_folder_of_the_frozen_one_is_gone_on_in() {
    made_at_an_opening_with_no_folder(true);
}

#[test]
fn a_layer_made_at_an_opening_does_not_close_a_disk_that_another_worker_had_before() {
    made_at_an_opening_with_no_folder(false);
}

/// Not virtax's: there is no layer to go on in, so the storage server makes a new
/// one and tells of it, and the cluster does not hear that either. What is written
/// to it is there at the next start.
#[test]
fn a_layer_made_when_a_disk_is_opened_is_gone_on_in_too() {
    let place = Place::small();
    let volume = VolumeName::from("v");
    let ours = Some("worker-0");
    place.record.put("v", SIZE, &[], Some("v-0"), ours);
    let deaf = Arc::new(AtomicBool::new(true));
    let mut model = Model::new(SIZE);
    for life in 0..3 {
        let server = deaf_server(&place, place.base() as Arc<dyn PoolIo>, &deaf);
        let disk = server.warm(&volume).expect("the disk is served");
        model.check(&disk);
        scribble(&mut model, &disk, 81 + life, 30);
        if life == 0 {
            let frozen = server.freeze(&volume, LayerName::from("v-1"));
            frozen.expect("a freeze the cluster does not hear of");
        }
        disk.flush().expect("a flush");
        settle(&server);
        drop(disk);
        away(&server, Away::Stopped);
        if life == 0 {
            // As a storage server without this record leaves it.
            let layers = place.dir.path().join("worker-0").join("layers");
            std::fs::remove_dir_all(layers.join("v-1")).expect("nothing in it");
        }
    }
}
