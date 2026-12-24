//! Puts a disk to the state that a save of its machine has: the pool gets the
//! batches it lacks, at their old places and with the same bytes, and the disk
//! is opened on it. Nothing of the pool is cut off for that: a pool that has
//! more than the save is refused, and so is a save of another branch.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io;
use std::os::unix::fs::{DirBuilderExt as _, FileExt as _};
use std::path::Path;
use std::sync::{Arc, PoisonError, mpsc};
use std::time::{Duration, Instant};

use super::super::EngineError;
use super::super::cluster::{AnyLayer, LayerName, Segment, Volume, VolumeName};
use super::super::format::{BLOCK, BLOCK_U64, Descriptor, PIECE, SegmentKind, tag};
use super::super::layer::{Replay, newest_checkpoint, own_segment};
use super::super::place::{Found, PoolPlace, every_answer, flush_all};
use super::super::store::escaped;
use super::follow::Pooled;
use super::{Disk, Engine, Strict, remove_dir, say_settled};
use crate::keep::{Keep, sync_dir, write_whole};
use crate::tail::{self, Blank, Cut};

/// Who put the disk last to which state, in the disk's folder: while that is
/// under way, no one else opens the disk.
const PUT: &str = "put";
/// How long what is still on its way from here to the pool is waited for.
const ON_ITS_WAY: Duration = Duration::from_secs(10);
/// How long the worker is asked again until its answer has a place that was
/// just granted.
const NAMED_WITHIN: Duration = Duration::from_secs(5);

/// Why a disk is not put to the state that a save of its machine has.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum NotPut {
    #[error("the file with the save's batches is not taken: {0}")]
    Unread(tail::Broken),
    #[error("that is the file of the disk itself, and not of a save")]
    OwnFile,
    #[error("the save is of layer {save}, and the disk's live layer is {disk:?}")]
    OtherLayer { save: String, disk: Option<String> },
    #[error("owner {last} put it to a state already, and this is owner {epoch}")]
    Older { epoch: u64, last: u64 },
    #[error("owner {epoch} put it to another state already: {had}")]
    OtherState { epoch: u64, had: String },
    #[error("the pool has batch {sequence} of its log at {at}, and the save ends before that")]
    Newer { at: u64, sequence: u64 },
    #[error("the pool has another batch {sequence} of its log at {at} than the save")]
    OtherBatch { at: u64, sequence: u64 },
    #[error(
        "the pool has {pool} batches of its log, and the save has only those after the first {from}"
    )]
    Lacks { pool: u64, from: u64 },
    #[error(
        "its log in the pool ends after {pool} batches at {pool_at}, and in the save after {save} at {save_at}"
    )]
    OtherEnd {
        pool: u64,
        pool_at: u64,
        save: u64,
        save_at: u64,
    },
}

/// What [`PUT`] says.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Put {
    epoch: u64,
    done: bool,
    layer: String,
    sequence: u64,
    at: u64,
}

impl Put {
    fn state(&self) -> String {
        let Self {
            sequence,
            at,
            layer,
            ..
        } = self;
        format!("{sequence} batches up to {at} of layer {layer}")
    }

    fn encode(&self) -> String {
        let done = match self.done {
            true => "done",
            false => "begun",
        };
        let Self {
            epoch,
            sequence,
            at,
            layer,
            ..
        } = self;
        format!("{done} {epoch} {sequence} {at} {layer}\n")
    }

    fn decode(text: &str) -> Option<Self> {
        let mut words = text.strip_suffix('\n')?.splitn(5, ' ');
        let done = match words.next()? {
            "done" => true,
            "begun" => false,
            _ => return None,
        };
        let mut number = || words.next()?.parse().ok();
        Some(Self {
            done,
            epoch: number()?,
            sequence: number()?,
            at: number()?,
            layer: words.next()?.to_owned(),
        })
    }

    fn read(dir: &Path) -> io::Result<Option<Self>> {
        match fs::read_to_string(dir.join(PUT)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
            text => Self::decode(&text?).map(Some).ok_or_else(|| {
                io::Error::new(io::ErrorKind::InvalidData, "it does not say who put it")
            }),
        }
    }

    fn write(&self, dir: &Path) -> io::Result<()> {
        write_whole(&dir.join(PUT), self.encode().as_bytes())
    }
}

/// Where a segment of the log ends that ends at `end`, or 0.
fn segments_before(end: u64, segment: u64) -> u32 {
    let within = end % segment > BLOCK_U64;
    u32::try_from(end / segment + u64::from(within)).unwrap_or(u32::MAX)
}

impl Engine {
    /// Puts `volume`, which the record has open here, to the state that the
    /// save in the file at `from` has, for owner `epoch` of its machine, and
    /// opens it as one of a strict machine (see [`Self::begin_strict`]). The
    /// save's file has the form of [`crate::tail`].
    ///
    /// Again after a stop in the middle it comes to the same: what is there of
    /// the save is used. Again once it was done, it opens the disk as it is by
    /// then. A lower `epoch`, or another state for the same one, is refused.
    /// The caller has shut out every other writer of the disk before.
    pub fn put_to_save(
        &self,
        volume: &VolumeName,
        from: &Path,
        epoch: u64,
        room: u64,
    ) -> Result<Option<Strict>, EngineError> {
        let not = |why| EngineError::NotPut {
            volume: volume.clone(),
            why,
        };
        let io = |source| EngineError::Io {
            what: format!("putting volume {volume} to the state of a save"),
            source,
        };
        let Some(keep) = self.kept() else {
            return Err(EngineError::Invalid(format!(
                "this storage server keeps nothing through a crash: volume {volume} is not put to a save"
            )));
        };
        let dir = keep.disk(volume);
        let file = File::open(from).map_err(io)?;
        let own = fs::canonicalize(dir.join(tail::NAME)).ok();
        if own.is_some() && own == fs::canonicalize(from).ok() {
            return Err(not(NotPut::OwnFile));
        }
        let cut = match tail::read(&|at, into: &mut [u8]| file.read_exact_at(into, at)) {
            Ok(cut) => cut,
            Err(tail::Unread::Broken(broken)) => return Err(not(NotPut::Unread(broken))),
            Err(tail::Unread::Io(source)) => return Err(io(source)),
        };
        let put = Put {
            epoch,
            done: false,
            layer: cut.layer.to_string(),
            sequence: cut.end.sequence,
            at: cut.end.at,
        };
        let done = match Put::read(&dir).map_err(io)? {
            Some(last) if last.epoch > epoch => {
                return Err(not(NotPut::Older {
                    epoch,
                    last: last.epoch,
                }));
            }
            Some(last) if last.epoch == epoch => {
                if last.state() != put.state() {
                    return Err(not(NotPut::OtherState {
                        epoch,
                        had: last.state(),
                    }));
                }
                last.done
            }
            _ => false,
        };
        if !done {
            self.put_into_pool(volume, keep, &cut, &put, room)?;
        }
        self.warm(volume)?;
        let layer = self.live_here(volume)?;
        if layer.next_seq() == cut.end.sequence {
            // The copy that the server before this one has is known as an old
            // one from here on, also if the machine never writes again.
            own_segment(&self.shared, &layer)?;
        }
        tracing::info!(%volume, epoch, state = %put.state(), done, "a disk is put to the state that a save of its machine has");
        self.begin_strict(volume, room)
    }

    /// Refuses to open `volume` while it is half way to the state of a save. If
    /// the pool has all of that by now, from here or from who put it there
    /// since, only the copy that was here before is left to be removed.
    pub(super) fn refuse_half_put(
        &self,
        volume: &VolumeName,
        record: &Volume,
        segments: &[Segment],
    ) -> Result<(), EngineError> {
        let Some((keep, put)) = self.half_put(volume)? else {
            return Ok(());
        };
        let layer = LayerName::from(put.layer.as_str());
        // Frozen since by who had it then, if it is not the live one.
        if record.chain.live.as_ref() == Some(&layer) {
            let any = AnyLayer::Disk(layer.clone());
            let (found, _) = self.shared.find_writing(&any, segments)?;
            let mut log = self.log_of(&layer, &found);
            log.through_end(&Pooled::new(&found.log, self.shared.segment, None))?;
            if log.replayed().seq < put.sequence {
                return Err(EngineError::HalfPut {
                    volume: volume.clone(),
                    state: put.state(),
                });
            }
        }
        self.is_put(volume, keep, &layer, &put, None)
    }

    /// `volume` comes here from a server that runs its machine.
    pub(super) fn no_longer_half_put(&self, volume: &VolumeName) -> Result<(), EngineError> {
        match self.half_put(volume)? {
            Some((keep, put)) => {
                let layer = LayerName::from(put.layer.as_str());
                self.is_put(volume, keep, &layer, &put, None)
            }
            None => Ok(()),
        }
    }

    fn half_put(&self, volume: &VolumeName) -> Result<Option<(&Arc<Keep>, Put)>, EngineError> {
        let Some(keep) = self.kept() else {
            return Ok(None);
        };
        let dir = keep.disk(volume);
        let put = Put::read(&dir).map_err(|source| EngineError::Io {
            what: format!("reading {}", dir.join(PUT).display()),
            source,
        })?;
        Ok(put.filter(|put| !put.done).map(|put| (keep, put)))
    }

    /// The pool has the state: what was here of the disk before is of no use
    /// from now on. With `room` its machine is strict from its opening on.
    fn is_put(
        &self,
        volume: &VolumeName,
        keep: &Keep,
        layer: &LayerName,
        put: &Put,
        room: Option<u64>,
    ) -> Result<(), EngineError> {
        let io = |source| EngineError::Io {
            what: format!("putting volume {volume} to the state of a save"),
            source,
        };
        let dir = keep.disk(volume);
        remove_dir(
            &self.shared.layers_root.join(escaped(layer.as_str())),
            layer,
        )?;
        self.no_longer_strict(volume)?;
        if let Some(room) = room {
            Blank::at(&dir.join(tail::NAME), room).map_err(io)?;
        }
        keep.mark(layer, put.sequence)?;
        let done = Put {
            done: true,
            ..put.clone()
        };
        done.write(&dir).map_err(io)
    }

    /// The log of `layer` in the pool, from its newest checkpoint on.
    fn log_of(&self, layer: &LayerName, found: &Found) -> Replay {
        let of = tag(layer.as_str());
        let newest = newest_checkpoint(None, &found.checkpoint, self.shared.segment, of);
        Replay::starting(of, self.shared.segment, newest.as_ref())
    }

    fn put_into_pool(
        &self,
        volume: &VolumeName,
        keep: &Arc<Keep>,
        cut: &Cut,
        put: &Put,
        room: u64,
    ) -> Result<(), EngineError> {
        let dir = keep.disk(volume);
        let any = AnyLayer::Disk(cut.layer.clone());
        self.save_is_of(volume, cut)?;
        self.unfollow(volume);
        // Not opened before this is done.
        let _opening = self.forgetting.read().map_err(|_| EngineError::Stopped)?;
        let slot = self.slot(volume)?;
        let mut open = slot.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(disk) = open.take() {
            self.let_go_for_put(volume, &disk)?;
        }
        let (found, free) = self.places_for(volume, &any, cut)?;
        let mut free = free.into_iter();
        let mut places = found.log.clone();
        self.refuse_mixed(volume, cut, &places)?;
        let mut log = self.log_of(&cut.layer, &found);
        log.through_end(&Pooled::new(&places, cut.segment, None))?;
        if log.seq() < cut.from.sequence {
            return Err(EngineError::NotPut {
                volume: volume.clone(),
                why: NotPut::Lacks {
                    pool: log.seq(),
                    from: cut.from.sequence,
                },
            });
        }
        refuse_other_end(cut, log.seq(), log.at).map_err(|why| EngineError::NotPut {
            volume: volume.clone(),
            why,
        })?;
        // Refused before here, nothing is changed.
        let begun = || {
            if !dir.exists() {
                fs::DirBuilder::new().mode(0o700).create(&dir)?;
                dir.parent().map_or(Ok(()), sync_dir)?;
            }
            put.write(&dir)
        };
        begun().map_err(|source| EngineError::Io {
            what: format!("beginning to put volume {volume} to the state of a save"),
            source,
        })?;
        let mark = self.shared.pools.mark();
        for ordinal in ordinals(cut) {
            if let std::collections::btree_map::Entry::Vacant(vacant) = places.entry(ordinal) {
                let place = free.next().ok_or(super::super::PoolFull)?;
                vacant.insert(
                    self.shared
                        .pools
                        .retake(place, SegmentKind::Log, ordinal, &any)?,
                );
            }
        }
        write_batches(cut, &places)?;
        // One that was begun and never written to is not the log's: an empty
        // segment in the middle would end a later reading of the log.
        let last = segments_before(cut.end.at, cut.segment);
        let begun = places.split_off(&last);
        for place in begun.values() {
            place.pool.write(place.at, &[0; BLOCK])?;
        }
        let written: Vec<&PoolPlace> = places.values().chain(begun.values()).collect();
        flush_all(&written, mark)?;
        // Read as an opening does, it ends now where the save does.
        log.through_end(&Pooled::new(&places, cut.segment, None))?;
        let pool = log.replayed();
        // A save with no batches can name the segment after the last one.
        let there = pool.end == cut.end.at || cut.batches.is_empty();
        if pool.seq != cut.end.sequence || !there {
            return Err(EngineError::NotPut {
                volume: volume.clone(),
                why: NotPut::OtherEnd {
                    pool: pool.seq,
                    pool_at: pool.end,
                    save: cut.end.sequence,
                    save_at: cut.end.at,
                },
            });
        }
        self.is_put(volume, keep, &cut.layer, put, Some(room))
    }

    fn save_is_of(&self, volume: &VolumeName, cut: &Cut) -> Result<Vec<Segment>, EngineError> {
        let (record, segments) = self.shared.cluster.volume(volume)?;
        if record.open.as_ref() != Some(&self.shared.pools.node) {
            return Err(match record.open {
                Some(on) => EngineError::OpenElsewhere {
                    volume: volume.clone(),
                    on,
                },
                None => EngineError::NotWarm(volume.clone()),
            });
        }
        if record.chain.live.as_ref() != Some(&cut.layer) || cut.segment != self.shared.segment {
            return Err(EngineError::NotPut {
                volume: volume.clone(),
                why: NotPut::OtherLayer {
                    save: cut.layer.to_string(),
                    disk: record.chain.live.as_ref().map(LayerName::to_string),
                },
            });
        }
        Ok(segments)
    }

    /// Lets go of `volume`, with nothing more of it on its way to the pool.
    fn let_go_for_put(&self, volume: &VolumeName, disk: &Disk) -> Result<(), EngineError> {
        let live = disk.chain().live.clone();
        self.closing(volume);
        self.put_down(volume, disk);
        let Some(live) = live else {
            return Ok(());
        };
        let until = Instant::now() + ON_ITS_WAY;
        while !live.pushes_ended() {
            if Instant::now() >= until {
                return Err(EngineError::Invalid(format!(
                    "volume {volume}: a write of layer {} to the pool has not answered within {ON_ITS_WAY:?}",
                    live.name
                )));
            }
            live.wait_changed(Duration::from_millis(1));
        }
        self.kept_handed_back(volume, &[AnyLayer::Disk(live.name.clone())], until)
    }

    /// The places of the log, and enough others held here for those it lacks.
    /// One is always asked for first: an answer of the worker that has it has
    /// also each one that was granted to a server before this one.
    fn places_for(
        &self,
        volume: &VolumeName,
        any: &AnyLayer,
        cut: &Cut,
    ) -> Result<(Found, Vec<PoolPlace>), EngineError> {
        let until = Instant::now() + NAMED_WITHIN;
        let mut granted = vec![self.shared.segment(any.clone())?];
        loop {
            let segments = self.save_is_of(volume, cut)?;
            let named = |one: &Segment| {
                let same = |other: &Segment| other.on == one.on && other.at == one.at;
                segments.iter().any(same)
            };
            if !granted.iter().all(named) {
                if Instant::now() >= until || self.shared.pause(Duration::from_millis(1)) {
                    return Err(EngineError::Unanswered(format!(
                        "it granted a place for {any} and does not name it"
                    )));
                }
                continue;
            }
            let (found, settled) = self.shared.find_writing(any, &segments)?;
            say_settled(&cut.layer, &settled);
            if let Some(by) = found.map_writers.values().next() {
                return Err(EngineError::FrozenInPool {
                    layer: cut.layer.clone(),
                    by: by.clone(),
                });
            }
            let lacks: Vec<u32> = ordinals(cut)
                .into_iter()
                .filter(|ordinal| !found.log.contains_key(ordinal))
                .collect();
            let free = found.stray_places(&self.shared.pools)?;
            if free.len() >= lacks.len() {
                return Ok((found, free));
            }
            for _ in free.len()..lacks.len() {
                granted.push(self.shared.segment(any.clone())?);
            }
        }
    }

    /// Refuses a pool that has a batch of this log which the save does not
    /// have, before anything is written there.
    fn refuse_mixed(
        &self,
        volume: &VolumeName,
        cut: &Cut,
        places: &BTreeMap<u32, PoolPlace>,
    ) -> Result<(), EngineError> {
        let not = |why| EngineError::NotPut {
            volume: volume.clone(),
            why,
        };
        let of = tag(cut.layer.as_str());
        // Where each batch of the save goes, and what comes after the last one
        // in its segment, and first in each later one.
        let mut asked: BTreeMap<u64, Option<&tail::Batch>> = cut
            .batches
            .iter()
            .map(|batch| (batch.at, Some(batch)))
            .collect();
        asked.insert(cut.end.at, None);
        let after = segments_before(cut.end.at, cut.segment);
        for (ordinal, _) in places.range(after..) {
            asked.insert(u64::from(*ordinal) * cut.segment + BLOCK_U64, None);
        }
        let (sender, receiver) = mpsc::channel();
        for at in asked.keys().copied() {
            let ordinal = u32::try_from(at / cut.segment).unwrap_or(u32::MAX);
            let Some(place) = places.get(&ordinal) else {
                continue;
            };
            let sender = sender.clone();
            place.pool.read_then(
                place.at + at % cut.segment,
                BLOCK,
                Box::new(move |read| {
                    let _ = sender.send((at, read));
                }),
            );
        }
        drop(sender);
        for (at, read) in receiver {
            let block = read?;
            let there = Descriptor::decode(&block).ok();
            let Some(there) = there.filter(|there| there.tag == of) else {
                continue;
            };
            let sequence = there.seq;
            let same = asked[&at].is_some_and(|batch| block[..] == batch.bytes[..BLOCK]);
            // An older one is what a place had before it was taken again.
            if same || sequence < cut.from.sequence {
                continue;
            }
            return Err(not(match sequence < cut.end.sequence {
                true => NotPut::OtherBatch { at, sequence },
                false => NotPut::Newer { at, sequence },
            }));
        }
        Ok(())
    }
}

/// Refuses a log in the pool, of `batches` up to `at`, that goes on behind the
/// save's first batch at other places than the save does: another branch can
/// have its batches where the save has none.
fn refuse_other_end(cut: &Cut, batches: u64, at: u64) -> Result<(), NotPut> {
    if batches <= cut.from.sequence {
        return Ok(());
    }
    let last = cut.batches.iter().find(|one| one.sequence + 1 == batches);
    let end = last.map_or(cut.end.at, |last| last.at + last.bytes.len() as u64);
    // Or it goes on in the segment after that.
    let next = (end - 1) / cut.segment * cut.segment + cut.segment + BLOCK_U64;
    if last.is_some() && (at == end || at == next) {
        return Ok(());
    }
    Err(NotPut::OtherEnd {
        pool: batches,
        pool_at: at,
        save: last.map_or(cut.end.sequence, |_| batches),
        save_at: end,
    })
}

fn ordinals(cut: &Cut) -> BTreeSet<u32> {
    let ordinal = |at| u32::try_from(at / cut.segment).unwrap_or(u32::MAX);
    cut.batches.iter().map(|batch| ordinal(batch.at)).collect()
}

/// Writes each batch of the save where it was, those that lie behind each other
/// together.
fn write_batches(cut: &Cut, places: &BTreeMap<u32, PoolPlace>) -> Result<(), EngineError> {
    let (sender, receiver) = mpsc::channel();
    let mut issued = 0;
    let mut write = |at: u64, bytes: Vec<u8>| {
        let ordinal = u32::try_from(at / cut.segment).unwrap_or(u32::MAX);
        let Some(place) = places.get(&ordinal) else {
            return;
        };
        let to = place.at + at % cut.segment;
        for (index, piece) in bytes.chunks(PIECE as usize).enumerate() {
            let sender = sender.clone();
            issued += 1;
            place.pool.write_then(
                to + index as u64 * PIECE,
                Arc::from(piece),
                Box::new(move |written| {
                    let _ = sender.send(written);
                }),
            );
        }
    };
    let mut together: Option<(u64, Vec<u8>)> = None;
    for batch in &cut.batches {
        together = Some(match together.take() {
            Some((at, mut bytes))
                if at + bytes.len() as u64 == batch.at && !batch.at.is_multiple_of(cut.segment) =>
            {
                bytes.extend_from_slice(&batch.bytes);
                (at, bytes)
            }
            before => {
                if let Some((at, bytes)) = before {
                    write(at, bytes);
                }
                (batch.at, batch.bytes.clone())
            }
        });
    }
    if let Some((at, bytes)) = together {
        write(at, bytes);
    }
    drop(sender);
    every_answer(&receiver, issued)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tail::{Batch, Point};

    /// The pool can have none of the save's batches, each one that it has where
    /// the save has it, or its log's end moved on to the next segment already.
    #[test]
    fn the_pools_log_ends_where_the_save_has_that_batch() {
        const SEGMENT: u64 = 4 << 20;
        const AT: u64 = 7 * SEGMENT + BLOCK_U64;
        let point = |sequence, at| Point {
            sequence,
            at,
            bytes: 0,
            check: 0,
        };
        let batch = |sequence, at| Batch {
            at,
            sequence,
            bytes: vec![0; 2 * BLOCK],
        };
        let one = AT + 2 * BLOCK_U64;
        let two = one + 2 * BLOCK_U64;
        let cut = Cut {
            layer: LayerName::from("v-0"),
            segment: SEGMENT,
            from: point(4, AT),
            end: point(6, two),
            batches: vec![batch(4, AT), batch(5, one)],
        };
        let next = 8 * SEGMENT + BLOCK_U64;
        for (batches, at) in [(4, 77), (5, one), (5, next), (6, two), (6, next)] {
            assert_eq!(
                refuse_other_end(&cut, batches, at),
                Ok(()),
                "{batches} {at}"
            );
        }
        for (batches, at, save, save_at) in [
            (5, two, 5, one),
            (5, AT, 5, one),
            (6, one, 6, two),
            (6, next + SEGMENT, 6, two),
            (7, two, 6, two),
        ] {
            let why = NotPut::OtherEnd {
                pool: batches,
                pool_at: at,
                save,
                save_at,
            };
            assert_eq!(
                refuse_other_end(&cut, batches, at),
                Err(why),
                "{batches} {at}"
            );
        }
    }
}
