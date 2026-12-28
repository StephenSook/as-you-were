//! The layer that a freeze here made of another one, for a storage server that
//! starts again before the cluster has heard of the freeze: the disk goes on in
//! that layer, which holds every write since. This is virtax's own repair, of
//! its version 0.1.21, brought to this one. What differs is said where it does.

use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::io::Write as _;
use std::path::{Path, PathBuf};

use super::super::EngineError;
use super::super::cluster::{AnyLayer, Chain, LayerName, Segment, Volume};
use super::super::layer::Layer;
use super::Engine;

/// The file in a live layer's folder, made by a freeze, that names the layer
/// that it follows, itself, and how far this server had that layer.
const FOLLOWS: &str = "follows";

/// How far this server had a layer as a freeze here closed it: it wrote the
/// layer's log `from` that place on, and the next batch had this `sequence`.
/// virtax itself does not keep this. It is read when the folder of the closed
/// layer can be gone.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Had {
    from: u64,
    sequence: u64,
}

impl Had {
    /// A layer that is whole in the pool by this server: no one writes it after
    /// that.
    pub(super) const WHOLE: Self = Self {
        from: u64::MAX,
        sequence: u64::MAX,
    };

    /// `layer`, which this server writes and is about to close.
    pub(super) fn of(layer: &Layer) -> Self {
        Self {
            from: layer.store.local_from(),
            sequence: layer.next_seq(),
        }
    }
}

/// Records in the folder of the new live layer `next` that it follows `frozen`,
/// which this server `had` so far. It is on the drive before the layer takes a
/// write: here a write can be on the drive when it is answered, long before the
/// pool has it. No write waits for this, but a machine that is held still for a
/// point waits for the freeze. virtax itself writes it while the writes wait,
/// and syncs it later.
pub(super) fn record(next: &Layer, frozen: &LayerName, had: Had) -> Result<(), EngineError> {
    let dir = next.store.dir();
    let Had { from, sequence } = had;
    let says = format!("{frozen}\n{}\n{from} {sequence}\n", next.name);
    let written = fs::File::create(dir.join(FOLLOWS)).and_then(|mut file| {
        file.write_all(says.as_bytes())?;
        file.sync_all()?;
        fs::File::open(dir)?.sync_all()
    });
    written.map_err(|source| EngineError::Io {
        what: format!("recording which layer {} follows", next.name),
        source,
    })
}

/// Takes that record of `next` away again, whose freeze is refused.
pub(super) fn take_away(next: &Layer) -> Result<(), EngineError> {
    let path = next.store.dir().join(FOLLOWS);
    gone(fs::remove_file(&path)).map_err(|source| EngineError::Io {
        what: format!("removing {}", path.display()),
        source,
    })
}

fn gone(removed: io::Result<()>) -> io::Result<()> {
    match removed {
        Err(error) if error.kind() != io::ErrorKind::NotFound => Err(error),
        _ => Ok(()),
    }
}

/// The layers whose folders say that they follow one, with where that stands and
/// how far this server had the one that they follow, and the first record that
/// could not be read. It can be of any disk here.
#[derive(Default)]
struct Followers {
    found: BTreeMap<LayerName, (PathBuf, Had)>,
    unread: Option<EngineError>,
}

/// Each layer below `root` that follows `frozen`. A record that was cut off names
/// none: its layer has not taken a write yet.
fn followers(root: &Path, frozen: &LayerName) -> Result<Followers, EngineError> {
    let unread = |path: &Path| {
        let what = format!("reading {}", path.display());
        move |source| EngineError::Io { what, source }
    };
    let mut followers = Followers::default();
    for entry in fs::read_dir(root).map_err(unread(root))? {
        let path = entry.map_err(unread(root))?.path().join(FOLLOWS);
        let bytes = match fs::read(&path) {
            Err(error) if is_none(&error) => continue,
            Err(error) => {
                let error = unread(&path)(error);
                followers.unread.get_or_insert(error);
                continue;
            }
            Ok(bytes) => bytes,
        };
        let text = String::from_utf8_lossy(&bytes);
        if let [follows, name, had, ""] = text.split('\n').collect::<Vec<_>>()[..]
            && follows == frozen.as_str()
            && let Some((from, sequence)) = had.split_once(' ')
            && let (Ok(from), Ok(sequence)) = (from.parse(), sequence.parse())
        {
            let had = Had { from, sequence };
            followers.found.insert(LayerName::from(name), (path, had));
        }
    }
    Ok(followers)
}

/// Not every entry beside the layers is a folder.
fn is_none(error: &io::Error) -> bool {
    matches!(
        error.kind(),
        io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
    )
}

/// Takes away each record below `root` that a layer follows `live`, which is
/// written on from now, or which another worker has: a later start does not go on
/// in what a freeze made of an older life of it. An error when one that names it
/// is left. One that cannot be read is said and left: it can be of any disk, and
/// after a crash each disk of this server is opened through here.
pub(super) fn forget(root: &Path, live: &LayerName) -> Result<(), EngineError> {
    let followers = followers(root, live)?;
    if let Some(error) = followers.unread {
        tracing::error!(layer = %live, %error, "a record of which layer follows another one cannot be read: whether it is of this one is not known");
    }
    for (follower, (path, _)) in followers.found {
        tracing::warn!(layer = %live, %follower, "a layer that a freeze here made, and that the cluster did not hear of, follows one that is written again: it stays on this worker's disk, and is never told and never served");
        gone(fs::remove_file(&path)).map_err(|source| EngineError::Io {
            what: format!("removing {}", path.display()),
            source,
        })?;
    }
    Ok(())
}

impl Engine {
    /// The layers that a disk goes on in, which this server or nobody holds by
    /// its `record`: what freezes here made of its live layer that the cluster
    /// did not hear of. None when another worker has had that layer since: by
    /// where it was left at a switch, or by who wrote it in the pool. That is
    /// read only when there is a layer to go on in. virtax itself goes on in none
    /// when nobody holds the disk, or when it was ever left at a switch.
    pub(super) fn goes_on_in(
        &self,
        record: &Volume,
        segments: &[Segment],
    ) -> Result<Vec<LayerName>, EngineError> {
        let Some(live) = &record.chain.live else {
            return Ok(Vec::new());
        };
        let Some((had, made)) = self.made_by_freezes_here(live, &record.chain)? else {
            return Ok(Vec::new());
        };
        let left = record.left.as_ref();
        let had_since = left
            .is_some_and(|left| left.layer == *live && left.sequence > had.sequence)
            || self.written_since(live, had.from, segments)?;
        Ok(if had_since { Vec::new() } else { made })
    }

    /// Whether another worker had `live` after this one, which wrote its log
    /// `from` there on, by what it brought into the pool. Each piece of the log
    /// names its writer, and whoever writes the layer on begins a new one. One
    /// that closed the layer without a write left its map alone.
    fn written_since(
        &self,
        live: &LayerName,
        from: u64,
        segments: &[Segment],
    ) -> Result<bool, EngineError> {
        let any = AnyLayer::Disk(live.clone());
        let found = self.shared.find_all(&any, segments)?;
        let here = self.shared.pools.node.as_str();
        let first = from / self.shared.segment;
        let since = found
            .log_writers
            .iter()
            .filter(|(at, _)| u64::from(**at) >= first);
        let mut writers = since.map(|(_, by)| by).chain(found.map_writers.values());
        Ok(writers.any(|by| by.as_str() != here))
    }

    /// The layers that freezes here made of `live`, each of the one before, in
    /// order, that the record does not name yet. Refused when two layers here
    /// say that they follow one: which of them a freeze made is not known. With
    /// them how far this server had `live`. None when there are none.
    fn made_by_freezes_here(
        &self,
        live: &LayerName,
        chain: &Chain,
    ) -> Result<Option<(Had, Vec<LayerName>)>, EngineError> {
        let root = &self.shared.layers_root;
        let (mut followed, mut at) = (Vec::new(), live.clone());
        let mut had_live = None;
        loop {
            let followers = followers(root, &at)?;
            let mut next = followers.found.into_iter();
            let Some((first, (_, had))) = next.next() else {
                // As none, the disk could open without its last writes, and
                // nothing would say so.
                match followers.unread {
                    Some(error) => return Err(error),
                    None => break,
                }
            };
            if let Some((second, _)) = next.next() {
                tracing::error!(layer = %at, %first, %second, "two layers on this worker's disk say they follow one layer: which a freeze here made is not known, and the disk is not opened");
                return Err(EngineError::Invalid(format!(
                    "layers {first} and {second} on this worker's disk both say they follow layer {at}: which a freeze here made is not known, so the disk is not opened"
                )));
            }
            if first == *live
                || chain.frozen.contains(&first)
                || followed.contains(&first)
                || !self.has_record(&first)?
            {
                break;
            }
            had_live.get_or_insert(had);
            followed.push(first.clone());
            at = first;
        }
        Ok(had_live.map(|had| (had, followed)))
    }
}
