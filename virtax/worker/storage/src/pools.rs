use std::collections::{BTreeMap, HashMap};
use std::io::ErrorKind;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, PoisonError};

use sha2::{Digest as _, Sha256};

use crate::config::{PoolSource, Target};
use crate::engine::{FilePool, PoolIo, PoolName, Which};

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
        "the pool volume {name} is not what it was when this server last served its disks: {is}. Nothing was made or changed there: mount its drive or put it back, and start again"
    )]
    NotAsBefore { name: String, is: String },
    #[error(
        "after a crash of this server's Linux it is not known what the pool volumes were: {path} is missing or damaged. No disk is served from what was kept. Restart this server: each disk is then opened as the worker says"
    )]
    NotKnown { path: String },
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
    open_all(pools, After::Nothing, &BTreeMap::new()).map(named)
}

/// What the pool volumes are opened after.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum After {
    /// No disk is kept here that has places there.
    Nothing,
    /// The storage server alone ended, and there are such disks.
    Restart,
    /// A crash of this server's Linux.
    Crash { disks: bool },
}

/// `before` is what each was.
fn open_all(
    pools: &BTreeMap<String, PoolSource>,
    after: After,
    before: &BTreeMap<String, Was>,
) -> Result<BTreeMap<String, One>, PoolsError> {
    std::thread::scope(|scope| {
        let opening: Vec<_> = pools
            .iter()
            .map(|(name, source)| {
                let was = before.get(name).copied();
                (
                    name,
                    scope.spawn(move || open_one(name, source, after, was)),
                )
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
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Was {
    size: u64,
    /// Of a file, which one it is.
    file: Option<Which>,
}

/// What is known of the pool volumes, in a file that a crash of this server's
/// Linux leaves as it is.
pub struct Known {
    file: PathBuf,
    /// None when the file is missing or damaged.
    was: Mutex<Option<BTreeMap<String, Was>>>,
}

impl Known {
    pub fn of(file: PathBuf) -> std::io::Result<Self> {
        let was = match std::fs::read(&file) {
            Err(error) if error.kind() == ErrorKind::NotFound => None,
            read => Self::parsed(&read?),
        };
        let was = Mutex::new(was);
        Ok(Self { file, was })
    }

    /// What `bytes` say if they are whole: a line with the checksum of the
    /// rest, and a line for each pool volume.
    fn parsed(bytes: &[u8]) -> Option<BTreeMap<String, Was>> {
        let (sum, list) = std::str::from_utf8(bytes).ok()?.split_once('\n')?;
        if sum != Self::sum(list) {
            return None;
        }
        list.lines().map(Self::line).collect()
    }

    fn sum(list: &str) -> String {
        let sum = Sha256::digest(list.as_bytes());
        sum.iter().map(|byte| format!("{byte:02x}")).collect()
    }

    fn line(line: &str) -> Option<(String, Was)> {
        let mut words = line.splitn(5, ' ');
        let size = words.next()?.parse().ok()?;
        let file = Which {
            inode: words.next()?.parse().ok()?,
            made: words.next()?.parse().ok()?,
            system: words.next()?.parse().ok()?,
        };
        // Inodes are numbered from 1.
        let file = (file.inode != 0).then_some(file);
        Some((words.next()?.to_owned(), Was { size, file }))
    }

    fn are(&self, now: BTreeMap<String, Was>) -> std::io::Result<()> {
        let mut was = self.was.lock().unwrap_or_else(PoisonError::into_inner);
        if was.as_ref() != Some(&now) {
            let list: String = now
                .iter()
                .map(|(name, is)| {
                    let (inode, made, system) = is
                        .file
                        .map_or((0, 0, 0), |file| (file.inode, file.made, file.system));
                    format!("{} {inode} {made} {system} {name}\n", is.size)
                })
                .collect();
            let text = format!("{}\n{list}", Self::sum(&list));
            crate::keep::write_whole(&self.file, text.as_bytes())?;
            *was = Some(now);
        }
        Ok(())
    }

    /// Kept before the worker hears of it and grants places past the old end.
    pub fn grew(&self, sizes: &BTreeMap<String, (u64, bool)>) -> std::io::Result<()> {
        let mut now = self.all().unwrap_or_default();
        for (name, is) in &mut now {
            if let Some((size, _)) = sizes.get(name) {
                is.size = *size;
            }
        }
        self.are(now)
    }

    fn all(&self) -> Option<BTreeMap<String, Was>> {
        self.was
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }
}

type One = (Arc<dyn PoolIo>, Was);
type Opened = HashMap<PoolName, Arc<dyn PoolIo>>;
/// Pool volumes that are open and not yet kept as what they are.
pub struct Pools {
    opened: BTreeMap<String, One>,
    after: After,
}

impl PartialEq for Known {
    fn eq(&self, other: &Self) -> bool {
        self.all() == other.all()
    }
}

/// Opens them as [`open_kept`] does, and writes nothing down yet.
pub fn look(
    pools: &BTreeMap<String, PoolSource>,
    known: &Known,
    after: After,
) -> Result<Pools, PoolsError> {
    let before = match known.all() {
        None if after == (After::Crash { disks: true }) => {
            return Err(PoolsError::NotKnown {
                path: known.file.display().to_string(),
            });
        }
        before => before.unwrap_or_default(),
    };
    let opened = open_all(pools, after, &before)?;
    Ok(Pools { opened, after })
}

/// Opens them as [`open`] does and keeps what they are. As long as disks are
/// kept, and after a crash, each must be what it was: no file is made then, as
/// its drive may not be mounted, and what a new one lacks reads as zeros.
/// They may be `opened` already.
pub fn open_kept(
    pools: &BTreeMap<String, PoolSource>,
    known: &Known,
    after: After,
    opened: Option<Pools>,
) -> Result<Opened, PoolsError> {
    let Pools { opened, .. } = match opened.filter(|opened| opened.after == after) {
        Some(opened) => opened,
        None => look(pools, known, after)?,
    };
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

fn open_one(
    name: &str,
    source: &PoolSource,
    after: After,
    was: Option<Was>,
) -> Result<One, PoolsError> {
    let started = std::time::Instant::now();
    let not_as_before = |is| PoolsError::NotAsBefore {
        name: name.to_owned(),
        is,
    };
    let mut file = None;
    let opened: Arc<dyn PoolIo> = match source {
        PoolSource::File { path, size } => {
            let failed = |source: std::io::Error| match (after, source.kind()) {
                (After::Restart | After::Crash { .. }, ErrorKind::NotFound) => {
                    not_as_before(format!("{} is not there", path.display()))
                }
                _ => PoolsError::File {
                    name: name.to_owned(),
                    path: path.display().to_string(),
                    source,
                },
            };
            let made = || FilePool::create(path, *size, FILE_BLOCK).map_err(failed);
            let pool = match after {
                After::Nothing => made()?,
                After::Restart | After::Crash { .. } => {
                    let pool = FilePool::open_as_it_is(path, FILE_BLOCK).map_err(failed)?;
                    let is = pool.which().map_err(failed)?;
                    if let Some(was) = was
                        && !was.file.is_some_and(|was| is.is(&was))
                    {
                        return Err(not_as_before(format!("{} is another file", path.display())));
                    }
                    let least = was.map_or(*size, |was| was.size);
                    if pool.size() < least {
                        let is = format!("{} has {} bytes of {least}", path.display(), pool.size());
                        return Err(not_as_before(is));
                    }
                    match after == After::Restart && pool.size() < *size {
                        true => made()?,
                        false => pool,
                    }
                }
            };
            file = Some(pool.which().map_err(failed)?);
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
    if after != After::Nothing
        && let Some(was) = was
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

        fn start(&self, size: u64, after: After) -> Result<Opened, PoolsError> {
            let source = PoolSource::File {
                path: self.pool(),
                size,
            };
            let pools = BTreeMap::from([("storage-1".to_owned(), source)]);
            open_kept(&pools, &self.known(), after, None)
        }

        fn refused(&self, size: u64, after: After) -> String {
            match self.start(size, after) {
                Err(error) => error.to_string(),
                Ok(_) => panic!("it is served"),
            }
        }
    }

    const CRASH: After = After::Crash { disks: true };

    const MIB: u64 = 1 << 20;

    #[test]
    fn after_a_crash_a_pool_file_is_opened_as_it_is_or_not_at_all() {
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        lives
            .start(2 * MIB, After::Nothing)
            .expect("and made larger");
        let opened = lives.start(2 * MIB, CRASH).expect("it is as it was");
        assert_eq!(opened[&PoolName::from("storage-1")].size(), 2 * MIB);

        let file = std::fs::File::options().write(true).open(lives.pool());
        file.and_then(|file| file.set_len(MIB)).unwrap();
        // A worker is back, and the storage server alone is started again.
        for after in [CRASH, After::Restart] {
            let why = lives.refused(2 * MIB, after);
            assert!(why.contains("has 1048576 bytes of 2097152"), "{why}");
            assert_eq!(std::fs::metadata(lives.pool()).unwrap().len(), MIB);
        }

        std::fs::remove_file(lives.pool()).unwrap();
        for after in [CRASH, After::Restart] {
            let why = lives.refused(2 * MIB, after);
            assert!(
                why.contains("storage-1") && why.contains("is not there"),
                "{why}"
            );
            assert!(!lives.pool().exists(), "one is made in its place");
        }
    }

    /// An operator gives a pool volume more room as in virtax, with a restart.
    #[test]
    fn a_pool_file_of_kept_disks_is_made_larger_by_a_restart_alone() {
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        let sized = |opened: Opened| opened[&PoolName::from("storage-1")].size();
        assert_eq!(sized(lives.start(2 * MIB, CRASH).unwrap()), MIB);
        assert_eq!(
            sized(lives.start(2 * MIB, After::Restart).unwrap()),
            2 * MIB
        );
        assert_eq!(sized(lives.start(2 * MIB, CRASH).unwrap()), 2 * MIB);
    }

    /// The list of the pool volumes is cut off anywhere, or is not there.
    #[test]
    fn after_a_crash_nothing_is_served_from_pools_that_are_not_known() {
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        let list = lives.dir.path().join("pools");
        let whole = std::fs::read(&list).unwrap();
        for bytes in 0..whole.len() {
            std::fs::write(&list, &whole[..bytes]).unwrap();
            let why = lives.refused(MIB, CRASH);
            assert!(why.contains("is not known"), "{bytes} bytes: {why}");
        }
        std::fs::remove_file(&list).unwrap();
        assert!(lives.refused(MIB, CRASH).contains("is not known"));
        // Without disks that are kept nothing is lost by it.
        let none = After::Crash { disks: false };
        lives.start(MIB, none).expect("it is there");
        std::fs::write(&list, &whole[1..]).unwrap();
        lives.start(MIB, After::Restart).expect("it is there");
        assert_eq!(std::fs::read(&list).unwrap(), whole, "it is known again");
    }

    /// The folder a drive is mounted on can hold a file of the same name.
    #[test]
    fn after_a_crash_another_file_in_a_pool_s_place_is_not_the_pool() {
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        let aside = lives.pool().with_extension("mounted");
        std::fs::rename(lives.pool(), &aside).unwrap();
        std::fs::copy(&aside, lives.pool()).unwrap();
        for after in [CRASH, After::Restart] {
            let why = lives.refused(MIB, after);
            assert!(why.contains("is another file"), "{why}");
        }
        std::fs::rename(&aside, lives.pool()).unwrap();
        lives.start(MIB, CRASH).expect("the one it had");
    }

    /// Two file systems number their files alike.
    #[test]
    fn a_file_is_told_from_one_of_the_same_number_on_another_file_system() {
        let is = |made, system| Which {
            inode: 12,
            made,
            system,
        };
        assert!(is(5, 7).is(&is(5, 7)));
        assert!(!is(5, 7).is(&is(5, 8)));
        assert!(!is(5, 7).is(&is(6, 7)));
        assert!(is(0, 7).is(&is(0, 7)));
        assert!(is(5, 0).is(&is(5, 0)));
        assert!(!is(0, 0).is(&is(0, 0)), "nothing tells them apart");
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        let pool = FilePool::open_as_it_is(&lives.pool(), FILE_BLOCK).unwrap();
        let which = pool.which().unwrap();
        assert!(which.is(&which), "{which:?}");
    }

    /// Places past the old end are granted once the new size is told.
    #[test]
    fn a_pool_file_that_grew_in_use_must_not_come_back_shorter() {
        let lives = Lives::new();
        lives.start(MIB, After::Nothing).expect("a new one is made");
        let grown = BTreeMap::from([("storage-1".to_owned(), (3 * MIB, false))]);
        lives.known().grew(&grown).unwrap();
        let why = lives.refused(MIB, CRASH);
        assert!(why.contains("of 3145728"), "{why}");
    }

    /// No storage server ran before the crash, or the configuration names one
    /// more since.
    #[test]
    fn after_a_crash_a_pool_file_not_known_is_never_made_or_lengthened() {
        for other in [false, true] {
            let lives = Lives::new();
            if other {
                lives.known().are(BTreeMap::new()).unwrap();
            }
            let after = After::Crash { disks: other };
            let why = lives.refused(MIB, after);
            assert!(why.contains("is not there"), "{why}");
            std::fs::write(lives.pool(), [1; 4096]).unwrap();
            let why = lives.refused(MIB, after);
            assert!(why.contains("has 4096 bytes of 1048576"), "{why}");
            assert_eq!(std::fs::metadata(lives.pool()).unwrap().len(), 4096);
        }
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
