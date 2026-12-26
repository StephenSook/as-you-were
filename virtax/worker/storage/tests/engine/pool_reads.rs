//! A pool that does not answer every read while a disk is opened. What a read
//! did not give is never taken for nothing there: the opening fails with that
//! read's error, or the disk has every block as it was flushed.

use super::kept::{HERE, LostFrom, Server, after_a_loss_of_what_the_pool_has, listed, lost_from};
use super::*;
use virtax_storage::engine::{LogStats, SegmentHeader, SegmentKind};

const SMALL: u64 = 16 * MIB;
const FAILED: &str = "of the opening is not answered";

/// Which of an opening's reads of the pool fail, counted from one.
#[derive(Clone, Copy, Debug)]
enum Fails {
    Only(usize),
    From(usize),
    /// Every one but those of a segment's header.
    PastHeaders,
    /// Those of the pool's segment at this place, but not of its header.
    PastHeaderOf(u64),
    /// Those that begin at this place.
    At(u64),
    /// The first one that is of this kind of segment, and of its header or not.
    OnlyOf(SegmentKind, bool),
    /// That one and all after it.
    FromOf(SegmentKind, bool),
}

/// What a read is of: the kind of its segment, and whether it is the segment's
/// header. A place without a header is of no kind.
type Kind = (String, bool);

fn kind_of(pool: &dyn PoolIo, segment: u64, at: u64) -> Kind {
    let head = at / segment * segment;
    let mut header = vec![0; 4096];
    let read = pool.read(head, &mut header);
    let header = read.ok().and_then(|()| SegmentHeader::decode(&header).ok());
    let kind = header.map(|header| format!("{:?}", header.kind));
    (kind.unwrap_or_default(), at == head)
}

/// A read of an opening: where, how much, whether it failed, and what it was of
/// when it was asked for. An opening that goes well has a closed layer made
/// whole behind it, and a place that had no header then has one soon after.
type Asked = (u64, usize, bool, Kind);

/// A pool that counts the reads of an opening and fails those it is told to.
struct Counted {
    pool: Arc<dyn PoolIo>,
    segment: u64,
    /// The reads of the opening under way, and which of them fail.
    opening: Mutex<Option<(Fails, Vec<Asked>)>>,
}

impl Counted {
    fn answers(&self, at: u64, len: usize) -> Result<(), PoolFailure> {
        let mut opening = self.opening.lock().expect("the opening");
        let Some((fails, asked)) = opening.as_mut() else {
            return Ok(());
        };
        let now = asked.len() + 1;
        let past_header = !at.is_multiple_of(self.segment);
        let has_failed = asked.iter().any(|asked| asked.2);
        let kind = kind_of(&*self.pool, self.segment, at);
        let is_one = |of: SegmentKind, is_head| kind == (format!("{of:?}"), is_head);
        let fails = match *fails {
            Fails::Only(one) => now == one,
            Fails::From(first) => now >= first,
            Fails::PastHeaders => past_header,
            Fails::PastHeaderOf(of) => past_header && at / self.segment == of / self.segment,
            Fails::At(place) => at == place,
            Fails::OnlyOf(of, is_head) => !has_failed && is_one(of, is_head),
            Fails::FromOf(of, is_head) => has_failed || is_one(of, is_head),
        };
        asked.push((at, len, fails, kind));
        match fails {
            true => Err(PoolFailure(format!("read {now} {FAILED}"))),
            false => Ok(()),
        }
    }

    /// Opens the disk while those reads fail, and with it the reads it asked
    /// for.
    fn opens(&self, engine: &Arc<Engine>, fails: Fails) -> (Opened, Vec<Asked>) {
        *self.opening.lock().expect("the opening") = Some((fails, Vec::new()));
        let opened = engine.warm(&VolumeName::from("v"));
        let was = self.opening.lock().expect("the opening").take();
        (opened, was.expect("the opening").1)
    }
}

type Opened = Result<Arc<Disk>, EngineError>;

impl Through for Counted {
    fn inner(&self) -> &dyn PoolIo {
        &*self.pool
    }

    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), PoolFailure> {
        self.answers(at, into.len())?;
        self.pool.read(at, into)
    }

    fn read_then(&self, at: u64, len: usize, done: ReadDone) {
        match self.answers(at, len) {
            Ok(()) => self.pool.read_then(at, len, done),
            Err(failure) => done(Err(failure)),
        }
    }
}

through!(Counted);

/// The segments of the log that the engine still has to give back, or has given
/// back while the cluster is not told of it yet. `log` is of after `places`.
///
/// Which segment is at a place says the engine: a place that was granted anew
/// has the header of before until it is written. This cluster frees a place for
/// the server that holds it only, so one of another server counts for nothing.
fn to_give_back(place: &Place, places: &[(u32, PoolName, u64)], log: &LogStats) -> Vec<String> {
    let layer = AnyLayer::Disk(LayerName::from("v-0"));
    let before = u32::try_from(log.checkpoint / place.segment).expect("a segment");
    let is_here = |one: &u32| !log.given_back.contains(one);
    let is_reached = |one: &u32| log.live.contains_key(one) || log.pinned.contains(one);
    let here = || places.iter().filter(|(one, ..)| is_here(one));
    let mut found: Vec<String> = here()
        .filter(|(one, ..)| *one < before && !is_reached(one))
        .map(|(one, ..)| format!("{one}"))
        .collect();
    let held: Vec<u64> = {
        let state = place.record.state.lock().expect("record");
        let volume = state.volumes.get(&VolumeName::from("v")).expect("v");
        let by = volume.open.clone().expect("a server has it open");
        let usage = Use::Held { by, layer };
        let segments = state.segments.iter().filter(|one| one.usage == usage);
        segments.map(|one| one.at).collect()
    };
    for at in held {
        if here().any(|(_, _, known)| *known == at) {
            continue;
        }
        let mut header = vec![0; 4096];
        place.pool_read(at, &mut header);
        if let Ok(header) = SegmentHeader::decode(&header)
            && header.kind == SegmentKind::Log
            && log.given_back.contains(&header.ordinal)
        {
            found.push(format!("{} at {at}, not told", header.ordinal));
        }
    }
    found
}

/// Waits until the engine has nothing on its way for the log, and answers
/// where the log is then. The engine says first that the pool has all of it,
/// then writes a checkpoint if one is due, then gives back what the map and
/// the newest checkpoint do not reach, and tells the cluster of it last. One
/// that is stopped in between leaves the rest undone. So the wait is until no
/// checkpoint is due and the cluster has no place of a segment to give back,
/// both by the engine's own rule and numbers.
fn nothing_on_its_way(place: &Place, engine: &Engine) -> LogStats {
    let begun = Instant::now();
    loop {
        settle(engine);
        let places = engine.log_places(&LayerName::from("v-0"));
        let now = stats(engine, "v-0");
        let since = now.end.saturating_sub(now.checkpoint);
        let at_once = now.throttled || now.short || now.owed > 0;
        // A write that ends with its segment leaves the log's end at the start
        // of the next one. A checkpoint of there is written with the next push.
        let is_at_a_start = now.end % place.segment == 4096;
        let is_due = (since >= place.segment && !is_at_a_start) || (at_once && since > 0);
        let left = to_give_back(place, &places, &now);
        if !is_due && left.is_empty() {
            return now;
        }
        assert!(
            begun.elapsed() < Duration::from_secs(60),
            "still to give back {left:?}, a checkpoint due {is_due}: {now:?}"
        );
        thread::sleep(Duration::from_millis(10));
    }
}

/// The log as the engine left it, with a write behind its newest checkpoint. An
/// engine that takes a failed read for the log's end opens the disk without
/// that write. With none behind it, such an engine and a sound one look alike.
fn left_with_a_write_behind(engine: &Engine) -> LogStats {
    let log = stats(engine, "v-0");
    let is_behind = log.checkpoint < log.pushed;
    assert!(is_behind, "this run could not have seen it: {log:?}");
    log
}

/// Waits until the pool has all of the log and nothing comes to it any more:
/// what the cleaner copies on is counted as answered too.
fn the_pool_has_all(place: &Place, engine: &Engine) {
    engine.hold_cleaning(true);
    let (mut end, mut since) = (0, Instant::now());
    while since.elapsed() < Duration::from_millis(300) {
        let now = nothing_on_its_way(place, engine).end;
        if now != end {
            (end, since) = (now, Instant::now());
        }
        thread::sleep(Duration::from_millis(10));
    }
}

/// Writes on until the log says that a segment of it from between its two
/// checkpoints is given back. The older checkpoint is not enough to open the
/// disk then: its map reaches that segment, or the log that is read on from it
/// ends there. The newer one is not enough either: a write is behind it, so an
/// engine that takes a failed read for the log's end opens the disk without.
fn written_until_a_segment_between_checkpoints_is_gone(
    place: &Place,
    engine: &Engine,
    model: &mut Model,
    disk: &Disk,
) {
    // A write a round, and nothing copied on: no checkpoint goes unseen.
    engine.hold_cleaning(true);
    let of = |at: u64| u32::try_from(at / place.segment).expect("a segment");
    let mut older = None;
    let mut newest = nothing_on_its_way(place, engine).checkpoint;
    for round in 0..200 {
        model.write(disk, 0, &pattern(1000 + round, MIB as usize));
        disk.flush().expect("a flush");
        let log = nothing_on_its_way(place, engine);
        if log.checkpoint != newest {
            older = Some(std::mem::replace(&mut newest, log.checkpoint));
        }
        let mut between = older.map_or(0..0, |older| of(older)..of(newest));
        let is_gone = between.any(|gone| log.given_back.contains(&gone));
        if is_gone && newest < log.end {
            return;
        }
    }
    panic!("a segment between the checkpoints is given back, and a write is behind them");
}

/// The disk that is opened, and what this server has of it.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Of {
    /// Another server wrote it, and nothing of it is on this drive.
    AnotherServer,
    /// Another server went on in the log that this drive has the start of.
    AnotherServerSince,
    /// The drive lost the end of the log that the pool has, and how much was
    /// answered is not known.
    AnEndLost,
    /// The same, and what is lost begins where the newest checkpoint was taken.
    AnEndLostSinceACheckpoint,
    /// Another server closed a layer of it, which is whole in the pool.
    ClosedElsewhere,
    /// This server closed a layer of it before it was whole in the pool, and
    /// the drive has nothing of that layer.
    ClosedHere,
    /// Linux crashed. The newest writes are on the drive alone.
    AfterACrash,
    /// Linux crashed and the drive has nothing of it: the pool has it all.
    AfterACrashThatLostIt,
}

impl Of {
    fn chain(self) -> (&'static [&'static str], &'static str) {
        match self {
            Self::ClosedElsewhere | Self::ClosedHere => (&["v-0"], "v-1"),
            _ => (&[], "v-0"),
        }
    }

    fn size(self) -> u64 {
        match self {
            Self::AnEndLost => super::kept::SIZE,
            _ => SMALL,
        }
    }

    fn opened_by(self, place: &Place, node: &str) {
        let (frozen, live) = self.chain();
        let live = Some(live);
        place.record.put("v", self.size(), frozen, live, Some(node));
    }

    /// Writes the disk, up to where it is opened again.
    fn written(self, place: &Place) -> Model {
        let volume = VolumeName::from("v");
        let mut model = Model::new(SMALL);
        let open_at = |node| {
            let live = Some("v-0");
            place.record.put("v", SMALL, &[], live, Some(node));
        };
        let elsewhere = |model: &mut Model, then: &dyn Fn(&Engine, &Disk)| {
            open_at("worker-1");
            let other = place.worker("worker-1");
            let disk = other.warm(&volume).expect("a volume warms");
            written_through_checkpoints(&other, model, &disk, 2, 10);
            scribble(model, &disk, 90, 40);
            written_until_a_segment_between_checkpoints_is_gone(place, &other, model, &disk);
            then(&other, &disk);
            drop(disk);
            assert!(other.stop());
            left_with_a_write_behind(&other);
        };
        let here = |model: &mut Model, then: &dyn Fn(&mut Model, &Engine, &Disk)| {
            open_at(HERE);
            let first = Server::boots(place, "a", None);
            let disk = first.engine.warm(&volume).expect("a volume warms");
            written_through_checkpoints(&first.engine, model, &disk, 2, 10);
            scribble(model, &disk, 90, 40);
            let engine = &first.engine;
            written_until_a_segment_between_checkpoints_is_gone(place, engine, model, &disk);
            the_pool_has_all(place, engine);
            then(model, &first.engine, &disk);
            drop(disk);
            let engine = first.engine.clone();
            first.ends();
            left_with_a_write_behind(&engine)
        };
        let freezes = |engine: &Engine| {
            let frozen = engine.freeze(&volume, LayerName::from("v-1"));
            frozen.expect("frozen");
        };
        let layers = place.dir.path().join(HERE).join("layers");
        let kept = place.dir.path().join("kept");
        match self {
            Self::AnotherServer => elsewhere(&mut model, &|_, _| ()),
            Self::AnotherServerSince => {
                open_at(HERE);
                let first = Server::boots(place, "a", None);
                let disk = first.engine.warm(&volume).expect("a volume warms");
                scribble(&mut model, &disk, 5, 40);
                disk.flush().expect("a flush");
                settle(&first.engine);
                drop(disk);
                first.ends();
                elsewhere(&mut model, &|_, _| ());
                assert!(layers.join("v-0").exists());
            }
            Self::AnEndLost => {
                model = after_a_loss_of_what_the_pool_has(place, LostFrom::TheMiddle, false);
                std::fs::remove_dir_all(&kept).expect("kept in memory");
            }
            Self::AnEndLostSinceACheckpoint => {
                let log = here(&mut model, &|model, engine, disk| {
                    for block in 0..4 {
                        model.write(disk, block * 4096, &pattern(91 + block, 4096));
                    }
                    disk.flush().expect("a flush");
                    settle(engine);
                });
                assert_eq!(log.pushed, log.end, "the pool has it all");
                lost_from(place, log.checkpoint);
                std::fs::remove_dir_all(&kept).expect("kept in memory");
            }
            Self::ClosedElsewhere => elsewhere(&mut model, &|engine, _| {
                freezes(engine);
                settle(engine);
                let whole = AnyLayer::Disk(LayerName::from("v-0"));
                let told = place.record.told();
                let is_whole =
                    |told: &Told| matches!(told, Told::Whole { layer, .. } if *layer == whole);
                assert!(told.iter().any(is_whole), "it is whole in the pool");
            }),
            Self::ClosedHere => {
                here(&mut model, &|_, engine, _| {
                    place.set_broken(true);
                    freezes(engine);
                });
                place.set_broken(false);
                std::fs::remove_dir_all(layers.join("v-0")).expect("lost");
                std::fs::remove_dir_all(&kept).expect("kept in memory");
            }
            Self::AfterACrash => {
                here(&mut model, &|model, _, disk| {
                    place.set_broken(true);
                    scribble(model, disk, 91, 40);
                    disk.flush().expect("a flush");
                });
                place.set_broken(false);
            }
            Self::AfterACrashThatLostIt => {
                let log = here(&mut model, &|_, _, _| ());
                assert_eq!(log.pushed, log.end, "the pool has it all");
                std::fs::remove_dir_all(layers.join("v-0")).expect("lost");
            }
        }
        model
    }

    /// Opens the disk on a new place while those reads fail, for each `read`
    /// from the given one on, until an opening does not end with the error of
    /// its read. The disk has every block then, and what is written on there
    /// is what the next server reads. Adds to `failed` of what the failed
    /// reads were, and answers of what all were once none is left to fail.
    fn opened(
        self,
        read: &mut usize,
        fails: &dyn Fn(&Place, usize) -> Fails,
        failed: &mut BTreeSet<(String, bool)>,
    ) -> Option<BTreeSet<(String, bool)>> {
        let place = Place::small();
        let volume = VolumeName::from("v");
        let mut model = self.written(&place);
        self.opened_by(&place, HERE);
        let pool = Arc::new(Counted {
            pool: place.base(),
            segment: place.segment,
            opening: Mutex::default(),
        });
        let (now, crashed) = match self {
            Self::AfterACrash | Self::AfterACrashThatLostIt => ("b", Some("a")),
            _ => ("a", None),
        };
        let server = Server::boots_on(&place, pool.clone(), now, crashed);
        let two_ends = |why: &EngineError| why.to_string().contains("which end is the true one");
        let (mut opened, all, case) = loop {
            let fails = fails(&place, *read);
            let (opened, asked) = pool.opens(&server.engine, fails);
            *read += 1;
            let those: Vec<_> = asked.iter().filter(|asked| asked.2).collect();
            failed.extend(those.iter().map(|asked| asked.3.clone()));
            let first = those.first().map(|asked| (&asked.3, asked.0, asked.1));
            let case = format!("{self:?}, {fails:?} of {}, first {first:?}", asked.len());
            let list = listed(&place);
            assert!(!list.contains("lacking"), "{case}: it is listed: {list}");
            match opened {
                Err(why) if first.is_some() && why.to_string().contains(FAILED) => {}
                Err(why) if first.is_some() && self.has_two_ends() && two_ends(&why) => {}
                opened => {
                    // One disk has a place without a header and the next has
                    // none, so no number has to have met it.
                    let kinds = asked.iter().map(|asked| asked.3.clone());
                    let all = kinds.filter(|(kind, _)| !kind.is_empty()).collect();
                    break (opened, first.is_none().then_some(all), case);
                }
            }
        };
        if self.has_two_ends() {
            let refused = matches!(&opened, Err(why) if two_ends(why));
            assert!(refused, "{case}: {:?}", opened.map(|_| "served"));
            // A person moves away what the drive has.
            let layer = place.dir.path().join(HERE).join("layers").join("v-0");
            std::fs::rename(&layer, place.dir.path().join("away")).expect("moved away");
            opened = server.engine.warm(&volume);
        }
        let disk = opened.unwrap_or_else(|why| panic!("{case}: not served: {why}"));
        is_as_flushed(&model, &disk, &case);
        if crashed.is_some() {
            server.keep.worker_is_back().expect("told");
            assert!(server.engine.agree(&volume).expect("a word"));
        }
        overwrite(&mut model, &disk, 6, MIB);
        disk.flush().expect("a flush");
        settle(&server.engine);
        drop(disk);
        server.ends();
        self.opened_by(&place, "worker-2");
        let next = place.worker("worker-2");
        let disk = next.warm(&volume);
        let disk = disk.unwrap_or_else(|why| panic!("{case}: not on the next server: {why}"));
        is_as_flushed(&model, &disk, &format!("{case}, on the next server"));
        drop(disk);
        assert!(next.stop());
        all
    }

    fn has_two_ends(self) -> bool {
        matches!(self, Self::AnEndLost | Self::AnEndLostSinceACheckpoint)
    }

    /// Whether the opening reads the checkpoints of the log: there are none of
    /// a log this short, and a layer that is whole in the pool has a map.
    fn reads_checkpoints(self) -> bool {
        !matches!(self, Self::AnEndLost | Self::ClosedElsewhere)
    }

    /// Each read of an opening fails once alone, once with all after it, and
    /// once every one fails that is not of a segment's header. By its number a
    /// read is not always the same one on the next disk, so of each of the two
    /// checkpoints its head and its map fail once alone too, and so does each
    /// kind of read that no number met.
    fn is_whole_or_not_opened(self) {
        for (which, part) in [(0, 1), (0, 2), (1, 1), (1, 2)] {
            let mut failed = BTreeSet::new();
            let one = |place: &Place, read| match checkpoints_of(place).get(which) {
                Some((_, at)) if read == 1 => Fails::At(at + part * 4096),
                _ => Fails::Only(usize::MAX),
            };
            self.opened(&mut 1, &one, &mut failed);
            let checkpoint = BTreeSet::from([("Checkpoint".to_owned(), false)]);
            let expected = match self.reads_checkpoints() {
                true => checkpoint,
                false => BTreeSet::new(),
            };
            assert_eq!(
                failed, expected,
                "{self:?}: checkpoint {which}, part {part}"
            );
        }
        type ByNumber = fn(usize) -> Fails;
        type ByKind = fn(SegmentKind, bool) -> Fails;
        let both: [(ByNumber, ByKind); 2] =
            [(Fails::Only, Fails::OnlyOf), (Fails::From, Fails::FromOf)];
        for (fails, fails_of) in both {
            let (mut read, mut failed) = (1, BTreeSet::new());
            let all = loop {
                if let Some(all) = self.opened(&mut read, &|_, read| fails(read), &mut failed) {
                    break all;
                }
            };
            let reads = read - 2;
            eprintln!("{self:?}, {:?}: {reads} reads", fails(reads));
            assert!(reads > 1, "{self:?}: {reads} reads");
            for (kind, is_head) in [SegmentKind::Log, SegmentKind::Map, SegmentKind::Checkpoint]
                .into_iter()
                .flat_map(|kind| [(kind, true), (kind, false)])
            {
                let of = (format!("{kind:?}"), is_head);
                if !all.contains(&of) || failed.contains(&of) {
                    continue;
                }
                let by_kind = |_: &Place, read| match read {
                    1 => fails_of(kind, is_head),
                    _ => Fails::Only(usize::MAX),
                };
                eprintln!("{self:?}: no number met {of:?}, so it fails on another disk");
                self.opened(&mut 1, &by_kind, &mut failed);
            }
            assert!(failed.is_superset(&all), "{failed:?} failed of {all:?}");
        }
        let past_headers = |_: &Place, read| match read {
            1 => Fails::PastHeaders,
            _ => Fails::Only(usize::MAX),
        };
        self.opened(&mut 1, &past_headers, &mut BTreeSet::new());
    }
}

/// How many blocks of the disk are not as they were flushed, and how many of
/// them are zeros.
fn not_as_flushed(model: &Model, disk: &Disk, case: &str) -> (usize, usize) {
    let mut has = vec![0; model.bytes.len()];
    let read = disk.read(0, &mut has);
    read.unwrap_or_else(|why| panic!("{case}: a read fails: {why}"));
    let blocks = has.chunks(4096).zip(model.bytes.chunks(4096));
    let others: Vec<_> = blocks.filter(|(has, was)| has != was).collect();
    let zeros = others.iter().filter(|(has, _)| *has == [0; 4096]).count();
    (others.len(), zeros)
}

/// Fails if a block of the disk is not as it was flushed.
fn is_as_flushed(model: &Model, disk: &Disk, case: &str) {
    let (others, zeros) = not_as_flushed(model, disk, case);
    assert!(
        others == 0,
        "{case}: {others} blocks are not as flushed, {zeros} of them zeros"
    );
}

#[test]
fn a_read_that_fails_does_not_open_a_disk_of_another_server_short() {
    Of::AnotherServer.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_does_not_have_an_old_log_here_taken_for_the_disk() {
    Of::AnotherServerSince.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_does_not_have_a_log_go_on_before_its_end() {
    Of::AnEndLost.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_does_not_have_a_log_go_on_from_an_older_checkpoint() {
    Of::AnEndLostSinceACheckpoint.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_does_not_open_a_closed_layer_short() {
    Of::ClosedElsewhere.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_does_not_open_a_layer_closed_here_short() {
    Of::ClosedHere.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_after_a_crash_does_not_cost_the_disk_a_write() {
    Of::AfterACrash.is_whole_or_not_opened();
}

#[test]
fn a_read_that_fails_after_a_crash_that_lost_the_log_does_not_make_the_disk_short() {
    Of::AfterACrashThatLostIt.is_whole_or_not_opened();
}

/// The checkpoints that the pool has of the disk's first layer, the older one
/// first: where in the log each was taken, and where it is. Each is of one
/// segment.
fn checkpoints_of(place: &Place) -> Vec<(u64, u64)> {
    let layer = AnyLayer::Disk(LayerName::from("v-0"));
    let places = place.record.places_of(&layer).into_iter();
    let mut checkpoints: Vec<(u64, u64)> = places
        .filter(|(_, at)| kind_of(&*place.base(), place.segment, *at).0 == "Checkpoint")
        .map(|(_, at)| {
            // Its first block says where in the log it was taken.
            let mut head = vec![0; 4096];
            place.pool_read(at + 4096, &mut head);
            let taken = head[16..24].try_into().expect("eight bytes");
            (u64::from_le_bytes(taken), at)
        })
        .collect();
    checkpoints.sort_unstable();
    checkpoints
}

/// Another server writes a disk of which every block stays that the older one
/// of its two checkpoints reaches, and a segment that was written after that
/// one is given back. Nothing but the length of the log says then that the
/// older one is not the end. Answers also where the pool has the two, the
/// older one before the newest. With `begun_here` this server had the disk
/// first, and it still has the start of the log and the count of what it
/// answered.
fn written_with_the_older_checkpoint_whole(place: &Place, begun_here: bool) -> (Model, [u64; 2]) {
    const FULL: u64 = 32 * MIB;
    let volume = VolumeName::from("v");
    let mut model = Model::new(FULL);
    let live = Some("v-0");
    if begun_here {
        place.record.put("v", FULL, &[], live, Some(HERE));
        let first = Server::boots(place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        scribble(&mut model, &disk, 5, 40);
        disk.flush().expect("a flush");
        settle(&first.engine);
        drop(disk);
        first.ends();
    }
    place.record.put("v", FULL, &[], live, Some("worker-1"));
    let other = place.worker("worker-1");
    other.hold_cleaning(true);
    let disk = other.warm(&volume).expect("a volume warms");
    for at in 4..FULL / MIB {
        model.write(&disk, at * MIB, &pattern(at, MIB as usize));
    }
    disk.flush().expect("a flush");
    let older = nothing_on_its_way(place, &other).checkpoint;
    // The pool gets the rest at once, and one checkpoint with it.
    place.set_broken(true);
    for round in 0..10 {
        model.write(&disk, 0, &pattern(100 + round, MIB as usize));
    }
    disk.flush().expect("a flush");
    place.set_broken(false);
    let of = |at: u64| u32::try_from(at / place.segment).expect("a segment");
    let now = nothing_on_its_way(place, &other);
    let newest = now.checkpoint;
    let gone = (of(older) + 1..of(newest)).any(|one| now.given_back.contains(&one));
    assert!(gone, "{older} to {newest}: {now:?}");
    drop(disk);
    assert!(other.stop());
    place.record.put("v", FULL, &[], live, Some(HERE));
    let checkpoints = checkpoints_of(place);
    let [first, second] = checkpoints[..] else {
        panic!("two checkpoints of one segment each: {checkpoints:?}");
    };
    assert_eq!([first.0, second.0], [older, newest]);
    (model, [first.1, second.1])
}

/// What this server has of a disk that another server went on with.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Has {
    Nothing,
    /// The start of the log, and the count of what it answered until then.
    TheStart,
    /// The count alone.
    TheCount,
}

/// The first layer of the disk is closed, and not whole in the pool. This
/// server has its places.
fn closed(place: &Place) {
    super::follow::switched(place, "v-0", "worker-1", HERE);
    let live = Some("v-1");
    place.record.put("v", 32 * MIB, &["v-0"], live, Some(HERE));
}

/// Opens that disk while the pool does not answer the reads of one checkpoint
/// of its log, first the older one and then the newest, on a server that
/// `keeps` disks or on one that keeps none. One that keeps them opens it again
/// and again, also once the storage server has started again. Answers for each
/// opening how many blocks are not as flushed, or why the disk is not opened.
fn with_one_checkpoint_unread(
    keeps: bool,
    has: Has,
    is_closed: bool,
) -> [Vec<Result<usize, String>>; 2] {
    [0, 1].map(|unread| {
        let place = Place::small();
        let begun_here = has != Has::Nothing;
        let (model, checkpoints) = written_with_the_older_checkpoint_whole(&place, begun_here);
        if has == Has::TheCount {
            let layers = place.dir.path().join(HERE).join("layers");
            std::fs::remove_dir_all(layers.join("v-0")).expect("lost");
        }
        if is_closed {
            closed(&place);
        }
        let pool = Arc::new(Counted {
            pool: place.base(),
            segment: place.segment,
            opening: Mutex::default(),
        });
        let fails = Fails::PastHeaderOf(checkpoints[unread]);
        let opened = |engine: &Arc<Engine>| -> Result<usize, String> {
            let (opened, asked) = pool.opens(engine, fails);
            assert!(asked.iter().any(|asked| asked.2), "a read failed");
            let disk = opened.map_err(|why| why.to_string())?;
            Ok(not_as_flushed(&model, &disk, "with one unread").0)
        };
        if !keeps {
            let engine = place.worker_on(HERE, pool.clone());
            let found = opened(&engine);
            let _ = engine.stop();
            return vec![found];
        }
        let mut found = Vec::new();
        for openings in [3, 2] {
            let server = Server::boots_on(&place, pool.clone(), "a", None);
            for _ in 0..openings {
                found.push(opened(&server.engine));
                if found.iter().any(Result::is_ok) {
                    server.ends();
                    return found;
                }
            }
            assert!(!listed(&place).contains("lacking"), "it is not listed");
            server.ends();
        }
        let server = Server::boots_on(&place, pool.clone(), "a", None);
        let disk = server.engine.warm(&VolumeName::from("v"));
        let disk = disk.expect("served once the pool answers");
        is_as_flushed(&model, &disk, "once the pool answers");
        drop(disk);
        server.ends();
        found
    })
}

fn is_not_opened_from_one_checkpoint(has: Has, is_closed: bool) {
    let found = with_one_checkpoint_unread(true, has, is_closed);
    let not_answered = |found: &Result<usize, String>| match found {
        Ok(_) => false,
        Err(why) => why.contains(FAILED),
    };
    let case = format!("{has:?}, closed {is_closed}: {found:?}");
    assert!(found.iter().flatten().all(not_answered), "{case}");
    assert!(found.iter().all(|found| found.len() == 5), "{case}");
}

#[test]
fn a_disk_is_not_opened_from_one_checkpoint_while_the_other_cannot_be_read() {
    is_not_opened_from_one_checkpoint(Has::Nothing, false);
}

/// How much this server answered says nothing then of what the other one did.
#[test]
fn a_disk_that_another_server_went_on_with_is_not_opened_from_one_checkpoint_either() {
    is_not_opened_from_one_checkpoint(Has::TheStart, false);
}

/// An opening that ends so leaves a record of the layer on the drive, and the
/// next one finds it.
#[test]
fn a_disk_of_which_only_the_count_is_here_is_not_opened_from_one_checkpoint_at_any_opening() {
    is_not_opened_from_one_checkpoint(Has::TheCount, false);
}

#[test]
fn a_closed_layer_that_is_not_whole_is_not_opened_from_one_checkpoint_at_any_opening() {
    for has in [Has::Nothing, Has::TheCount] {
        is_not_opened_from_one_checkpoint(has, true);
    }
}

/// An opening that ends well has counted what the log has before the disk takes
/// a write. So where a file of this server's own log is on the drive, the count
/// is not one from before another server had the disk.
#[test]
fn what_another_server_wrote_is_counted_before_the_disk_takes_a_write() {
    let volume = VolumeName::from("v");
    let live = LayerName::from("v-0");
    for taken_over in [false, true] {
        let place = Place::small();
        let open_at = |node| place.record.put("v", SMALL, &[], Some("v-0"), Some(node));
        let mut model = Model::new(SMALL);
        open_at(HERE);
        let first = Server::boots(&place, "a", None);
        let disk = first.engine.warm(&volume).expect("a volume warms");
        scribble(&mut model, &disk, 5, 40);
        disk.flush().expect("a flush");
        settle(&first.engine);
        drop(disk);
        let counted = first.keep.answered(&live, false).expect("a count");
        first.ends();

        open_at("worker-1");
        let other = place.worker("worker-1");
        let disk = other.warm(&volume).expect("a volume warms");
        let server = Server::boots(&place, "a", None);
        if taken_over {
            server.engine.follow(&volume, None).expect("a follow");
        }
        scribble(&mut model, &disk, 6, 40);
        disk.flush().expect("a flush");
        let released = other.release(&volume, Duration::from_secs(30));
        let released = released.expect("a release");
        super::follow::switched(&place, "v-0", "worker-1", HERE);
        let disk = match taken_over {
            true => server.engine.take_over(&volume, &released.tail, false),
            false => server.engine.warm(&volume),
        };
        let disk = disk.expect("opened");
        let now = server.keep.answered(&live, false).expect("a count");
        assert!(
            counted < now,
            "taken over {taken_over}: {counted:?}, {now:?}"
        );
        assert_eq!(now, Some(released.tail.seq), "taken over {taken_over}");
        is_as_flushed(&model, &disk, "after the other server");
        drop(disk);
        server.ends();
        assert!(other.stop());
    }
}

/// A gap that is known and open: docs/LIMITS.md, "Two more ways". This fails
/// once it is closed: then that line changes too.
#[test]
fn known_gap_without_kept_disks_one_is_opened_short_when_its_newest_checkpoint_cannot_be_read() {
    let found = with_one_checkpoint_unread(false, Has::Nothing, false);
    let found = found.map(|found| *found[0].as_ref().expect("opened"));
    assert_eq!(found[0], 0, "the older checkpoint is not needed");
    assert!(found[1] > 0, "read from the older one, the log ends early");
    eprintln!("{} blocks are not as flushed", found[1]);
}

/// The cluster's view on this server is behind: it has the place of the newest
/// checkpoint, which is written over again and again, and not the end of the
/// log that goes with it.
fn the_view_lacks_the_newest_of_the_log(place: &Place) {
    let newest = checkpoints_of(place).last().expect("a checkpoint").0 / place.segment;
    let is_new = |at: u64| {
        let mut header = vec![0; 4096];
        place.pool_read(at, &mut header);
        let header = virtax_storage::engine::SegmentHeader::decode(&header);
        header.is_ok_and(|header| {
            let kind = format!("{:?}", header.kind);
            kind == "Log" && u64::from(header.ordinal) + 1 >= newest
        })
    };
    let mut state = place.record.state.lock().expect("record");
    let before = state.segments.len();
    state.segments.retain(|segment| !is_new(segment.at));
    assert!(state.segments.len() < before, "it lacks some of the log");
}

/// A gap that is known and open: docs/LIMITS.md, "A read that fails says
/// nothing". No read fails here. This fails once it is closed: then that line
/// changes too.
#[test]
fn known_gap_a_disk_is_opened_short_or_refused_for_good_when_the_view_lacks_its_newest_places() {
    let volume = VolumeName::from("v");
    // How much was answered is not known: a server that keeps disks and one
    // that keeps none.
    for keeps in [true, false] {
        let place = Place::small();
        let (model, _) = written_with_the_older_checkpoint_whole(&place, false);
        the_view_lacks_the_newest_of_the_log(&place);
        let short = |engine: &Engine| {
            let disk = engine.warm(&volume).expect("opened");
            not_as_flushed(&model, &disk, "with a view that is behind").0
        };
        let others = if keeps {
            let server = Server::boots(&place, "a", None);
            let others = short(&server.engine);
            server.ends();
            others
        } else {
            let engine = place.worker(HERE);
            let others = short(&engine);
            assert!(engine.stop(), "stopped");
            others
        };
        assert!(others > 0, "keeps {keeps}: the log ends early");
    }

    // It is known, and the drive has nothing of the log. The storage server
    // alone started again: after a crash of Linux it goes by the places that it
    // kept itself, and not by the view.
    let place = Place::small();
    let case = Of::AfterACrashThatLostIt;
    case.written(&place);
    case.opened_by(&place, HERE);
    let all = place.record.state.lock().expect("record").segments.clone();
    the_view_lacks_the_newest_of_the_log(&place);
    let server = Server::boots(&place, "a", None);
    assert!(server.engine.warm(&volume).is_err(), "less than answered");
    assert!(listed(&place).contains("lacking"), "it is listed");
    place.record.state.lock().expect("record").segments = all;
    assert!(server.engine.warm(&volume).is_err(), "refused for good");
    server.ends();
}
