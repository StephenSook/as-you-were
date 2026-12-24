//! The disks of a strict machine: what the machine is told is on one of them
//! goes to the pool only once a save of the machine that has it is agreed.

use std::fs;
use std::io::ErrorKind;
use std::path::PathBuf;
use std::sync::Arc;

use super::super::EngineError;
use super::super::cluster::{LayerName, VolumeName};
use super::super::layer::{Layer, takes_at_most};
use super::Engine;
use crate::keep::{Keep, sync_dir};
use crate::tail::{self, Point, Writes};

/// Where the newest batches of a strict machine's disk are kept, and up to
/// where its live layer's log goes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Strict {
    pub file: PathBuf,
    pub layer: LayerName,
    pub end: Point,
}

impl Engine {
    /// The least room for a strict machine whose writes have up to `largest`
    /// bytes each: with less, such a write is refused.
    pub fn least_room(&self, largest: u64) -> u64 {
        let writes = Writes {
            bytes: largest,
            zeroes: 0,
        };
        tail::least_room(takes_at_most(writes, self.shared.segment))
    }

    /// The machine of `volume` is strict from now on: see
    /// [`Layer::keep_tail`]. It is as long as the file is there, also for a
    /// server that starts after this one. None while the pool lacks more than
    /// `room` bytes of the disk: the pool gets them, and it is asked again.
    pub fn begin_strict(
        &self,
        volume: &VolumeName,
        room: u64,
    ) -> Result<Option<Strict>, EngineError> {
        let keep = self.keeps_the_newest(volume)?;
        let layer = self.live_here(volume)?;
        let file = keep.disk(volume).join(tail::NAME);
        if layer.tail().is_none() && !layer.keep_tail(&file, room)? {
            self.end_strict(volume)?;
            return Ok(None);
        }
        let end = layer.tail().map(|tail| tail.end());
        Ok(end.map(|end| Strict {
            file,
            layer: layer.name.clone(),
            end,
        }))
    }

    /// What keeps the newest batches of `volume` through a crash, or an error.
    pub(crate) fn keeps_the_newest(&self, volume: &VolumeName) -> Result<&Arc<Keep>, EngineError> {
        match self.kept() {
            Some(keep) if keep.lasts() => Ok(keep),
            kept => Err(EngineError::Invalid(format!(
                "this storage server keeps nothing through a crash{}: the newest batches of volume {volume} would be lost, and its machine cannot be strict here",
                match kept {
                    Some(_) => ", as its folder for that is in ordinary memory",
                    None => "",
                }
            ))),
        }
    }

    /// The machine of `volume` is not strict any more: the pool gets all of
    /// its disk.
    pub fn end_strict(&self, volume: &VolumeName) -> Result<(), EngineError> {
        self.no_longer_strict(volume)?;
        if let Ok(layer) = self.live_here(volume) {
            layer.end_tail();
        }
        Ok(())
    }

    pub(super) fn live_here(&self, volume: &VolumeName) -> Result<Arc<Layer>, EngineError> {
        let disk = self
            .disk(volume)
            .ok_or_else(|| EngineError::NotWarm(volume.clone()))?;
        let live = disk.chain().live.clone();
        live.ok_or_else(|| EngineError::NoLiveLayer(volume.clone()))
    }

    /// Removes the word that the machine of `volume` is strict: the file that
    /// keeps the newest batches.
    pub(super) fn no_longer_strict(&self, volume: &VolumeName) -> Result<(), EngineError> {
        let Some(keep) = self.kept() else {
            return Ok(());
        };
        let dir = keep.disk(volume);
        let removed = match fs::remove_file(dir.join(tail::NAME)) {
            Err(error) if error.kind() == ErrorKind::NotFound => Ok(()),
            removed => removed.and_then(|()| sync_dir(&dir)),
        };
        removed.map_err(|source| EngineError::Io {
            what: format!("ending that the machine of volume {volume} is strict"),
            source,
        })
    }

    /// Goes on with what a server before this one kept of `volume`, if its
    /// machine is strict: `layer` is about to be written to here.
    pub(super) fn stays_strict(
        &self,
        volume: &VolumeName,
        layer: &Layer,
        from_pool: bool,
    ) -> Result<(), EngineError> {
        let Some(keep) = self.kept() else {
            return Ok(());
        };
        let file = keep.disk(volume).join(tail::NAME);
        let left = tail::left_at(&file).map_err(|source| EngineError::Io {
            what: format!("asking whether the machine of volume {volume} is strict"),
            source,
        })?;
        let room = match left {
            None => return Ok(()),
            // It was strict here before it was another server's: that wrote it
            // since, or froze it, as is not done to a strict machine's disk.
            Some((_, Some(of))) if from_pool || of != layer.name => {
                return self.no_longer_strict(volume);
            }
            Some((room, _)) => room,
        };
        match layer.keep_tail(&file, room)? {
            true => Ok(()),
            false => Err(EngineError::Invalid(format!(
                "the machine of volume {volume} is strict, and the pool lacks more of layer {} than the {room} bytes that {} has room for",
                layer.name,
                file.display()
            ))),
        }
    }

    pub(super) fn refuse_while_strict(
        &self,
        volume: &VolumeName,
        what: &'static str,
    ) -> Result<(), EngineError> {
        match self.live_here(volume) {
            Ok(layer) if layer.tail().is_some() => Err(EngineError::Strict {
                volume: volume.clone(),
                what,
            }),
            _ => Ok(()),
        }
    }
}
