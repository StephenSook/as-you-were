use std::collections::{BTreeMap, HashMap};
use std::io::ErrorKind;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, PoisonError};

use crate::config::{PoolSource, Target};
use crate::engine::{FilePool, PoolIo, PoolName};

const FILE_BLOCK: u32 = 4096;

#[derive(Debug, thiserror::Error)]
pub enum PoolsError {
    #[error("cannot open the pool volume {name} in the file {path}")]
    File {
        name: String,
        path: String,
        #[source]
        source: std::io::Error,
    },
    #[error("cannot reach the pool volume {name}: {reason}")]
    Namespace { name: String, reason: String },
    #[error("cannot use the bucket of the pool volume {name}: {reason}")]
    Bucket { name: String, reason: String },
    #[error(
        "the pool volume {name} is not what it was before this server's Linux crashed: {is}. Nothing was made or changed there: mount its drive or put it back, and start again"
    )]
    NotAsBefore { name: String, is: String },
    #[error("cannot keep what the pool volumes are in {path}")]
    Kept {
        path: String,
        #[source]
        source: std::io::Error,
    },
}

/// Opens every pool volume the configuration names, all at once: each pool
/// volume is connected on a thread of its own, so a worker's start waits for
/// the slowest one rather than for them all in turn. The first that fails, in
/// name order, is the error.
pub fn open(pools: &BTreeMap<String, PoolSource>) -> Result<Opened, PoolsError> {
    open_all(pools, None).map(named)
}

/// With what each was before, where they are opened after a crash.
fn open_all(
    pools: &BTreeMap<String, PoolSource>,
    before: Option<&BTreeMap<String, Was>>,
) -> Result<BTreeMap<String, One>, PoolsError> {
    std::thread::scope(|scope| {
        let opening: Vec<_> = pools
            .iter()
            .map(|(name, source)| {
                let was = before.map(|before| before.get(name).copied().unwrap_or_default());
                (name, scope.spawn(move || open_one(name, source, was)))
            })
            .collect();
        opening
            .into_iter()
            .map(|(name, opening)| {
                let opened = opening
                    .join()
                    .unwrap_or_else(|panic| std::panic::resume_unwind(panic))?;
                Ok((name.clone(), opened))
            })
            .collect()
    })
}

/// What a pool volume was when this server had it last.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
struct Was {
    size: u64,
    /// Of a file, which one it is: its inode, and when that was made. The
    /// number of its drive is another at each start.
    file: (u64, u128),
}

/// What is known of the pool volumes, in a file that a crash of this server's
/// Linux leaves as it is.
pub struct Known {
    file: PathBuf,
    was: Mutex<BTreeMap<String, Was>>,
}

impl Known {
    pub fn of(file: PathBuf) -> std::io::Result<Self> {
        let text = match std::fs::read_to_string(&file) {
            Err(error) if error.kind() == ErrorKind::NotFound => String::new(),
            read => read?,
        };
        let mut was = BTreeMap::new();
        for line in text.lines() {
            let (name, is) = Self::parsed(line).ok_or(ErrorKind::InvalidData)?;
            was.insert(name, is);
        }
        let was = Mutex::new(was);
        Ok(Self { file, was })
    }

    fn parsed(line: &str) -> Option<(String, Was)> {
        let mut words = line.splitn(4, ' ');
        let size = words.next()?.parse().ok()?;
        let file = (words.next()?.parse().ok()?, words.next()?.parse().ok()?);
        Some((words.next()?.to_owned(), Was { size, file }))
    }

    fn are(&self, now: BTreeMap<String, Was>) -> std::io::Result<()> {
        let mut was = self.was.lock().unwrap_or_else(PoisonError::into_inner);
        if *was != now {
            let text: String = now
                .iter()
                .map(|(name, is)| format!("{} {} {} {name}\n", is.size, is.file.0, is.file.1))
                .collect();
            crate::keep::write_whole(&self.file, text.as_bytes())?;
            *was = now;
        }
        Ok(())
    }

    /// Kept before the worker hears of it and grants places past the old end.
    pub fn grew(&self, sizes: &BTreeMap<String, (u64, bool)>) -> std::io::Result<()> {
        let mut now = self.all();
        for (name, (size, _)) in sizes {
            now.entry(name.clone()).or_default().size = *size;
        }
        self.are(now)
    }

    fn all(&self) -> BTreeMap<String, Was> {
        self.was
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }
}

type One = (Arc<dyn PoolIo>, Was);
type Opened = HashMap<PoolName, Arc<dyn PoolIo>>;
/// Pool volumes that are open and not yet kept as what they are.
pub struct Pools(BTreeMap<String, One>);

impl PartialEq for Known {
    fn eq(&self, other: &Self) -> bool {
        self.all() == other.all()
    }
}

/// Opens them as [`open_kept`] does, and writes nothing down yet.
pub fn look(
    pools: &BTreeMap<String, PoolSource>,
    known: &Known,
    crashed: bool,
) -> Result<Pools, PoolsError> {
    let before = crashed.then(|| known.all());
    open_all(pools, before.as_ref()).map(Pools)
}

/// Opens them as [`open`] does and keeps what they are. When this server's
/// Linux `crashed` each must be what it was: a file is not made or made larger
/// then, as its drive may not be mounted, and what a new one lacks reads as
/// zeros. They may be `opened` already.
pub fn open_kept(
    pools: &BTreeMap<String, PoolSource>,
    known: &Known,
    crashed: bool,
    opened: Option<Pools>,
) -> Result<Opened, PoolsError> {
    let Pools(opened) = opened.map_or_else(|| look(pools, known, crashed), Ok)?;
    let now = opened.iter().map(|(name, (_, is))| (name.clone(), *is));
    known
        .are(now.collect())
        .map_err(|source| PoolsError::Kept {
            path: known.file.display().to_string(),
            source,
        })?;
    Ok(named(opened))
}

fn named(opened: BTreeMap<String, One>) -> Opened {
    opened
        .into_iter()
        .map(|(name, (pool, _))| (PoolName::from(name.as_str()), pool))
        .collect()
}

fn open_one(name: &str, source: &PoolSource, was: Option<Was>) -> Result<One, PoolsError> {
    let started = std::time::Instant::now();
    let not_as_before = |is| PoolsError::NotAsBefore {
        name: name.to_owned(),
        is,
    };
    let mut file = (0, 0);
    let opened: Arc<dyn PoolIo> = match source {
        PoolSource::File { path, size } => {
            let failed = |source: std::io::Error| match (was, source.kind()) {
                (Some(_), ErrorKind::NotFound) => {
                    not_as_before(format!("{} is not there", path.display()))
                }
                _ => PoolsError::File {
                    name: name.to_owned(),
                    path: path.display().to_string(),
                    source,
                },
            };
            let pool = match was {
                Some(_) => FilePool::open_as_it_is(path, FILE_BLOCK),
                None => FilePool::create(path, *size, FILE_BLOCK),
            }
            .map_err(failed)?;
            file = pool.which().map_err(failed)?;
            if let Some(was) = was {
                if was.size > 0 && file != was.file {
                    return Err(not_as_before(format!("{} is another file", path.display())));
                }
                let least = if was.size > 0 { was.size } else { *size };
                if pool.size() < least {
                    let is = format!("{} has {} bytes of {least}", path.display(), pool.size());
                    return Err(not_as_before(is));
                }
            }
            Arc::new(pool)
        }
        PoolSource::Bucket(source) => Arc::new(
            virtax_bucket::open(source, crate::engine::SEGMENT).map_err(|reason| {
                PoolsError::Bucket {
                    name: name.to_owned(),
                    reason,
                }
            })?,
        ),
        PoolSource::Gcs(source) => Arc::new(
            virtax_bucket::open_gcs(source, crate::engine::SEGMENT).map_err(|reason| {
                PoolsError::Bucket {
                    name: name.to_owned(),
                    reason,
                }
            })?,
        ),
        PoolSource::Namespace { target, nguid } => Arc::new(
            virtax_pool::PoolVolume::connect(&namespace(target, nguid.0)).map_err(|error| {
                PoolsError::Namespace {
                    name: name.to_owned(),
                    reason: error.to_string(),
                }
            })?,
        ),
    };
    let size = opened.size();
    if let Some(was) = was
        && size < was.size
    {
        return Err(not_as_before(format!(
            "it has {size} bytes of {}",
            was.size
        )));
    }
    tracing::info!(pool = %name, size, took_ms = started.elapsed().as_millis(), "pool volume");
    Ok((opened, Was { size, file }))
}

fn namespace(target: &Target, nguid: [u8; 16]) -> virtax_pool::Config {
    virtax_pool::Config {
        target: virtax_pool::Target {
            paths: target.paths.clone(),
            subsystem: target.subsystem.clone(),
            host_nqn: target.host_nqn.clone(),
            host_id: target.host_id.0,
        },
        nguid,
        connections: target.connections,
        timeout: target.timeout,
    }
}

#[cfg(test)]
mod tests {
    use std::time::{Duration, Instant};

    use super::*;
    use crate::config::Identifier;

    #[test]
    fn every_pool_volume_is_opened_and_named() {
        let dir = tempfile::tempdir().expect("a directory");
        let pools: BTreeMap<String, PoolSource> = ["storage-1", "storage-2"]
            .into_iter()
            .map(|name| {
                (
                    name.to_owned(),
                    PoolSource::File {
                        path: dir.path().join(name),
                        size: 1 << 20,
                    },
                )
            })
            .collect();
        let opened = open(&pools).expect("both open");
        assert_eq!(opened.len(), 2);
        for name in ["storage-1", "storage-2"] {
            assert_eq!(opened[&PoolName::from(name)].size(), 1 << 20);
        }
    }

    /// The pool volumes of one server, and what its lives before kept of them.
    struct Lives {
        dir: tempfile::TempDir,
    }

    impl Lives {
        fn new() -> Self {
            let dir = tempfile::tempdir().expect("a directory");
            Self { dir }
        }

        fn pool(&self) -> std::path::PathBuf {
            self.dir.path().join("storage-1")
        }

        fn known(&self) -> Known {
            Known::of(self.dir.path().join("pools")).unwrap()
        }

        /// A start of the server, after a crash of its Linux or as usual.
        fn start(&self, size: u64, crashed: bool) -> Result<Opened, PoolsError> {
            let source = PoolSource::File {
                path: self.pool(),
                size,
            };
            let pools = BTreeMap::from([("storage-1".to_owned(), source)]);
            open_kept(&pools, &self.known(), crashed, None)
        }

        fn refused(&self, size: u64) -> String {
            match self.start(size, true) {
                Err(error) => error.to_string(),
                Ok(_) => panic!("it is served"),
            }
        }
    }

    const MIB: u64 = 1 << 20;

    #[test]
    fn after_a_crash_a_pool_file_is_opened_as_it_is_or_not_at_all() {
        let lives = Lives::new();
        lives.start(MIB, false).expect("a new one is made");
        lives.start(2 * MIB, false).expect("and made larger");
        let opened = lives.start(2 * MIB, true).expect("it is as it was");
        assert_eq!(opened[&PoolName::from("storage-1")].size(), 2 * MIB);

        let file = std::fs::File::options().write(true).open(lives.pool());
        file.and_then(|file| file.set_len(MIB)).unwrap();
        let why = lives.refused(2 * MIB);
        assert!(why.contains("has 1048576 bytes of 2097152"), "{why}");
        assert_eq!(std::fs::metadata(lives.pool()).unwrap().len(), MIB);

        std::fs::remove_file(lives.pool()).unwrap();
        let why = lives.refused(2 * MIB);
        assert!(
            why.contains("storage-1") && why.contains("is not there"),
            "{why}"
        );
        assert!(!lives.pool().exists(), "one is made in its place");
    }

    /// The folder a drive is mounted on can hold a file of the same name.
    #[test]
    fn after_a_crash_another_file_in_a_pool_s_place_is_not_the_pool() {
        let lives = Lives::new();
        lives.start(MIB, false).expect("a new one is made");
        let aside = lives.pool().with_extension("mounted");
        std::fs::rename(lives.pool(), &aside).unwrap();
        std::fs::copy(&aside, lives.pool()).unwrap();
        let why = lives.refused(MIB);
        assert!(why.contains("is another file"), "{why}");
        std::fs::rename(&aside, lives.pool()).unwrap();
        lives.start(MIB, true).expect("the one it had");
    }

    /// Places past the old end are granted once the new size is told.
    #[test]
    fn a_pool_file_that_grew_in_use_must_not_come_back_shorter() {
        let lives = Lives::new();
        lives.start(MIB, false).expect("a new one is made");
        let grown = BTreeMap::from([("storage-1".to_owned(), (3 * MIB, false))]);
        lives.known().grew(&grown).unwrap();
        let why = lives.refused(MIB);
        assert!(why.contains("of 3145728"), "{why}");
    }

    /// Nothing is known of it where no storage server ran before the crash.
    #[test]
    fn after_a_crash_a_pool_file_not_known_is_never_made_or_lengthened() {
        let lives = Lives::new();
        let why = lives.refused(MIB);
        assert!(why.contains("is not there"), "{why}");
        std::fs::write(lives.pool(), [1; 4096]).unwrap();
        let why = lives.refused(MIB);
        assert!(why.contains("has 4096 bytes of 1048576"), "{why}");
        assert_eq!(std::fs::metadata(lives.pool()).unwrap().len(), 4096);
    }

    #[test]
    fn a_pool_volume_that_cannot_be_opened_is_named_in_the_error() {
        let dir = tempfile::tempdir().expect("a directory");
        let mut pools = BTreeMap::new();
        pools.insert(
            String::from("storage-1"),
            PoolSource::File {
                path: dir.path().join("storage-1"),
                size: 1 << 20,
            },
        );
        pools.insert(
            String::from("storage-2"),
            PoolSource::File {
                path: dir.path().join("no-such-directory").join("storage-2"),
                size: 1 << 20,
            },
        );
        match open(&pools) {
            Err(PoolsError::File { name, .. }) => assert_eq!(name, "storage-2"),
            Err(other) => panic!("storage-2 is named: {other}"),
            Ok(_) => panic!("storage-2 cannot be opened"),
        }
    }

    /// Two pool volumes no answer comes from are waited for at once: the
    /// start takes about one timeout, not one for each.
    #[test]
    fn pool_volumes_are_connected_at_once() {
        let timeout = Duration::from_secs(1);
        let target = Target {
            paths: vec!["192.0.2.1:4420".parse().expect("a test address")],
            subsystem: String::from("nqn.2024-08.example:none"),
            host_nqn: String::from("nqn.2014-08.example:host"),
            host_id: Identifier([1; 16]),
            connections: 1,
            timeout,
        };
        let pools: BTreeMap<String, PoolSource> = ["storage-1", "storage-2"]
            .into_iter()
            .map(|name| {
                (
                    name.to_owned(),
                    PoolSource::Namespace {
                        target: target.clone(),
                        nguid: Identifier([2; 16]),
                    },
                )
            })
            .collect();
        let started = Instant::now();
        let opened = open(&pools);
        let took = started.elapsed();
        assert!(opened.is_err(), "nothing answers there");
        assert!(
            took < timeout * 2 - Duration::from_millis(200),
            "two pool volumes are waited for at once: {took:?}"
        );
    }
}
