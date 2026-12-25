//! A disk's log that is not as its machine was told is read back once, and not
//! at each try after that, while nothing that it was compared by has changed.

use std::collections::HashMap;
use std::ffi::OsString;
use std::path::Path;
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::time::{Duration, SystemTime};
use std::{fs, io};

use virtax_machine::VolumeName;

use crate::engine::{EngineError, LayerName, Segment, Volume};
use crate::keep::Refusal;

/// How far the time of a file's change can lie behind the clock: a tick.
const COARSE: Duration = Duration::from_millis(20);

/// A file of a layer's local copy: its name, its length and when it changed.
type Local = (OsString, u64, SystemTime);

/// All that the comparison goes by, but for what the places in the pool hold:
/// this server is not told when that changes.
#[derive(PartialEq)]
pub struct Basis {
    /// The answer about the disk, and its places in the pool.
    pub volume: Volume,
    pub segments: Vec<Segment>,
    pub layers: Vec<Compares>,
}

#[derive(PartialEq)]
pub struct Compares {
    pub layer: LayerName,
    /// How many batches of its log were answered, alone and once it is whole,
    /// or why that is not known.
    pub answered: [Result<Option<u64>, String>; 2],
    pub files: Vec<Local>,
}

impl Basis {
    fn changed_since(&self, then: SystemTime) -> bool {
        let mut files = self.layers.iter().flat_map(|of| &of.files);
        files.any(|(_, _, changed)| *changed + COARSE >= then)
    }
}

/// The files in `dir`, which a layer without a local copy does not have.
pub fn local(dir: &Path) -> io::Result<Vec<Local>> {
    let entries = match fs::read_dir(dir) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        entries => entries?,
    };
    let mut files = entries
        .map(|entry| {
            let entry = entry?;
            let of = entry.metadata()?;
            Ok((entry.file_name(), of.len(), of.modified()?))
        })
        .collect::<io::Result<Vec<Local>>>()?;
    files.sort();
    Ok(files)
}

enum Found {
    NotAsAnswered { layer: LayerName, why: String },
    TwoEnds(Refusal),
}

impl Found {
    fn of(error: &EngineError) -> Option<Self> {
        match error {
            EngineError::NotAsAnswered { layer, why } => Some(Self::NotAsAnswered {
                layer: layer.clone(),
                why: why.clone(),
            }),
            EngineError::TwoEnds(why) => Some(Self::TwoEnds(why.clone())),
            _ => None,
        }
    }

    fn again(&self) -> EngineError {
        match self {
            Self::NotAsAnswered { layer, why } => EngineError::NotAsAnswered {
                layer: layer.clone(),
                why: why.clone(),
            },
            Self::TwoEnds(why) => EngineError::TwoEnds(why.clone()),
        }
    }
}

/// The disks whose log was refused, and what it was compared by.
#[derive(Default)]
pub struct Compared(Mutex<HashMap<VolumeName, (Basis, Found)>>);

impl Compared {
    fn all(&self) -> MutexGuard<'_, HashMap<VolumeName, (Basis, Found)>> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Why `volume` was refused by a comparison that would find the same now.
    pub fn refused(
        &self,
        volume: &VolumeName,
        now: impl FnOnce() -> Option<Basis>,
    ) -> Option<EngineError> {
        let (basis, found) = self.all().remove(volume)?;
        if now()? != basis {
            return None;
        }
        let error = found.again();
        self.all().insert(volume.clone(), (basis, found));
        Some(error)
    }

    /// `volume` was refused with `error` by a comparison that `began` then.
    /// What has changed since can have been read before it did: that is
    /// compared again.
    pub fn keep(
        &self,
        volume: &VolumeName,
        error: &EngineError,
        began: SystemTime,
        now: impl FnOnce() -> Option<Basis>,
    ) {
        if let Some(found) = Found::of(error)
            && let Some(basis) = now()
            && !basis.changed_since(began)
        {
            self.all().insert(volume.clone(), (basis, found));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A log that is brought back while it is read: that is not missed.
    #[test]
    fn a_comparison_during_which_a_file_changed_is_made_again() {
        let folder = tempfile::tempdir().unwrap();
        let log = fs::File::create(folder.path().join("0")).unwrap();
        let volume = VolumeName::from("vm/data");
        let short = EngineError::NotAsAnswered {
            layer: "l1".into(),
            why: "short".into(),
        };
        let basis = || {
            Some(Basis {
                volume: Volume {
                    name: volume.clone(),
                    size: 1,
                    chain: crate::engine::Chain {
                        frozen: Vec::new(),
                        live: Some("l1".into()),
                    },
                    open: None,
                    left: None,
                },
                segments: Vec::new(),
                layers: vec![Compares {
                    layer: "l1".into(),
                    answered: [Ok(None), Ok(None)],
                    files: local(folder.path()).unwrap(),
                }],
            })
        };
        let began = SystemTime::now();
        let second = Duration::from_secs(1);
        for (changed, again) in [
            (began - second, false),
            (began, true),
            (began + second, true),
        ] {
            log.set_modified(changed).unwrap();
            let compared = Compared::default();
            compared.keep(&volume, &short, began, basis);
            assert_eq!(compared.refused(&volume, basis).is_none(), again);
        }
    }
}
