//! The read-only files a machine was started from and is shown, beside what
//! is kept of it: where they came from may lie in memory that a panic of the
//! host's kernel takes. Each is there once for all machines that have it,
//! named by what it holds, and goes with the last of them: the names in the
//! machines' directories and the one in the directory they share are links
//! to the same file.

use std::collections::BTreeMap;
use std::fs::File;
use std::io;
use std::os::unix::fs::{FileExt, MetadataExt};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use anyhow::Context;
use sha2::{Digest, Sha256};

use crate::assets::seen::{SeenName, name_of};
use crate::proto::kept::Asset;
use crate::vm::bus::lock;

use super::room;

/// Beside the machines' directories. No machine's id begins with a dot.
const SHARED: &str = ".assets";
const NEW: &str = ".new";
const OWN: &str = "asset-";

const CHUNK: usize = 1 << 20;
const PAGE: usize = 4096;

fn sync(directory: &Path) -> io::Result<()> {
    File::open(directory)?.sync_all()
}

/// The directory all machines share.
fn beside(directory: &Path) -> io::Result<PathBuf> {
    let beside = directory.parent();
    let none = || io::Error::other("it has no directory beside it");
    Ok(beside.ok_or_else(none)?.join(SHARED))
}

/// The same, for one vmm at a time.
fn shared(directory: &Path) -> io::Result<(PathBuf, File)> {
    let shared = beside(directory)?;
    if !shared.is_dir() {
        std::fs::create_dir_all(&shared)?;
        shared.parent().map_or(Ok(()), sync)?;
    }
    let locked = File::open(&shared)?;
    locked.lock()?;
    Ok((shared, locked))
}

/// The pages of `chunk` that are not zeroes, as runs of pages that follow
/// each other: where each run begins in it, and its bytes.
fn runs(chunk: &[u8]) -> Vec<(usize, usize)> {
    let mut runs: Vec<(usize, usize)> = Vec::new();
    for (page, bytes) in chunk.chunks(PAGE).enumerate() {
        if bytes.iter().all(|byte| *byte == 0) {
            continue;
        }
        let at = page * PAGE;
        match runs.last_mut() {
            Some((start, length)) if *start + *length == at => *length += bytes.len(),
            _ => runs.push((at, bytes.len())),
        }
    }
    runs
}

/// Lays the `size` bytes that `from` holds into `to`, which is new and empty,
/// leaves its pages of zeroes out, and says what it holds.
///
/// A run of pages is one write. The kept file system is mounted so that each
/// write is on it before the call returns, with a commit of its journal: a
/// write for each page made that many commits, about 23,500 for the assets
/// of one machine, where about a hundred do.
fn lay(from: &File, to: &impl FileExt, size: u64) -> io::Result<String> {
    let mut hash = Sha256::new();
    let mut chunk = vec![0; CHUNK];
    let mut at = 0;
    while at < size {
        let length = usize::try_from(size - at).map_or(CHUNK, |left| left.min(CHUNK));
        from.read_exact_at(&mut chunk[..length], at)?;
        hash.update(&chunk[..length]);
        for (start, bytes) in runs(&chunk[..length]) {
            to.write_all_at(&chunk[start..start + bytes], at + start as u64)?;
        }
        at += length as u64;
    }
    Ok(crate::assets::hex(&hash.finalize()))
}

/// Writes what `from` holds as `to`, its pages of zeroes as holes, and says
/// what it holds.
fn copy(from: &File, to: &Path) -> io::Result<String> {
    let size = from.metadata()?.len();
    let file = File::create(to)?;
    let holds = lay(from, &file, size)?;
    file.set_len(size)?;
    file.sync_all()?;
    Ok(holds)
}

/// Makes `all` of what `from` holds, by way of `new`, and leaves the room that
/// has to stay free there. `what` it is, is said when it does not.
fn make(from: &File, sha256: &str, new: &Path, all: &Path, what: &str) -> anyhow::Result<()> {
    room(new, from.metadata()?.len(), what)?;
    let holds = copy(from, new)?;
    anyhow::ensure!(holds == sha256, "it holds {holds} and not {sha256}");
    // Other machines may have begun meanwhile.
    room(new, 0, what)?;
    Ok(std::fs::rename(new, all)?)
}

/// Has the file `from` in the machine's `directory` too. `name` is what it
/// holds, of a file that is never changed; any other is read for it. `what`
/// is what the machine has it for.
pub fn keep(
    directory: &Path,
    from: &Path,
    name: Option<&SeenName>,
    what: &str,
) -> anyhow::Result<Asset> {
    let said = || {
        let directory = directory.display();
        format!("{} cannot be kept in {directory}", from.display())
    };
    let file = File::open(from).with_context(said)?;
    let sha256 = match name {
        Some(name) => name.clone(),
        None => name_of(&file, from).with_context(said)?,
    }
    .to_string();
    let own = directory.join(format!("{OWN}{sha256}"));
    let asset = Asset {
        file: own.display().to_string(),
        size: file.metadata().with_context(said)?.len(),
        sha256: sha256.clone(),
    };
    // On the same file system it is there already.
    if own.exists() || name.is_some() && std::fs::hard_link(from, &own).is_ok() {
        sync(directory).with_context(said)?;
        return Ok(asset);
    }
    let (shared, _locked) = shared(directory).with_context(said)?;
    let all = shared.join(&sha256);
    if !all.exists() {
        let new = shared.join(NEW);
        // What is half written would take the room there is, also what a vmm
        // that was killed left.
        drop(std::fs::remove_file(&new));
        make(&file, &sha256, &new, &all, what)
            .inspect_err(|_| drop(std::fs::remove_file(&new)))
            .with_context(said)?;
        sync(&shared).with_context(said)?;
    }
    std::fs::hard_link(&all, &own).with_context(said)?;
    sync(directory).with_context(said)?;
    Ok(asset)
}

/// Takes the files out of the machine's `directory` that are not in `but`,
/// and those that no other machine has out of the shared one.
pub fn let_go(directory: &Path, but: &[Asset]) {
    if let Err(error) = take_away(directory, but) {
        tracing::warn!(directory = %directory.display(), %error, "assets the machine no longer has cannot be taken away");
    }
}

/// As [`let_go`], and says what cannot be taken away. What a vmm that was
/// killed as it did this left in the shared directory goes too.
pub fn take_away(directory: &Path, but: &[Asset]) -> io::Result<()> {
    for entry in std::fs::read_dir(directory)? {
        let entry = entry?;
        let name = entry.file_name();
        if let Some(sha256) = name.to_str().and_then(|name| name.strip_prefix(OWN))
            && but.iter().all(|asset| asset.sha256 != sha256)
        {
            std::fs::remove_file(entry.path())?;
        }
    }
    if !beside(directory)?.is_dir() {
        return Ok(());
    }
    // Who holds it links what it has made there before it lets go: what has
    // one name now is no machine's.
    let (shared, _locked) = shared(directory)?;
    for entry in std::fs::read_dir(shared)? {
        let entry = entry?;
        if entry.metadata()?.nlink() == 1 {
            std::fs::remove_file(entry.path())?;
        }
    }
    Ok(())
}

/// What a file held when this process read it, by what it is and when it
/// was changed last: machines share their assets.
static READ: Mutex<BTreeMap<[i64; 5], String>> = Mutex::new(BTreeMap::new());

/// Whether `asset` is still what the machine had.
pub fn check(asset: &Asset) -> Result<(), String> {
    let path = Path::new(&asset.file);
    let said = |error: io::Error| format!("{} cannot be read: {error}", asset.file);
    let file = File::open(path).map_err(said)?;
    let is = file.metadata().map_err(said)?;
    let known = [
        is.dev().cast_signed(),
        is.ino().cast_signed(),
        is.size().cast_signed(),
        is.mtime(),
        is.mtime_nsec(),
    ];
    let before = lock(&READ).get(&known).cloned();
    let holds = match before {
        Some(holds) => holds,
        None => {
            let holds = name_of(&file, path).map_err(|error| error.to_string())?;
            lock(&READ).insert(known, holds.to_string());
            holds.to_string()
        }
    };
    match holds == asset.sha256 {
        true => Ok(()),
        false => Err(format!(
            "{} holds {holds} and not {}, which the machine had",
            asset.file, asset.sha256
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KERNEL: &str = "its kernel";

    struct Machines {
        kept: tempfile::TempDir,
        from: tempfile::TempDir,
    }

    impl Machines {
        fn new() -> Self {
            Self {
                kept: tempfile::tempdir().unwrap(),
                from: tempfile::tempdir().unwrap(),
            }
        }

        fn directory(&self, machine: &str) -> PathBuf {
            let directory = self.kept.path().join(machine);
            std::fs::create_dir_all(&directory).unwrap();
            directory
        }

        fn file(&self, name: &str, holds: &[u8]) -> PathBuf {
            let file = self.from.path().join(name);
            std::fs::write(&file, holds).unwrap();
            file
        }

        fn shared(&self) -> usize {
            let shared = self.kept.path().join(SHARED);
            std::fs::read_dir(shared).unwrap().count()
        }
    }

    fn inode(file: impl AsRef<Path>) -> u64 {
        std::fs::metadata(file).unwrap().ino()
    }

    /// A file that counts how often it is written to.
    struct Counted(File, std::cell::Cell<usize>);

    impl FileExt for Counted {
        fn read_at(&self, buffer: &mut [u8], offset: u64) -> io::Result<usize> {
            self.0.read_at(buffer, offset)
        }

        fn write_at(&self, buffer: &[u8], offset: u64) -> io::Result<usize> {
            self.1.set(self.1.get() + 1);
            self.0.write_at(buffer, offset)
        }
    }

    /// The copy as it was before a run of pages became one write: one write
    /// for each page that is not zeroes.
    fn page_by_page(from: &File, to: &Path) -> String {
        let size = from.metadata().unwrap().len();
        let file = File::create(to).unwrap();
        let mut hash = Sha256::new();
        let mut chunk = vec![0; CHUNK];
        let mut at = 0;
        while at < size {
            let length = usize::try_from(size - at).map_or(CHUNK, |left| left.min(CHUNK));
            from.read_exact_at(&mut chunk[..length], at).unwrap();
            hash.update(&chunk[..length]);
            for (page, bytes) in chunk[..length].chunks(PAGE).enumerate() {
                if bytes.iter().any(|byte| *byte != 0) {
                    file.write_all_at(bytes, at + (page * PAGE) as u64).unwrap();
                }
            }
            at += length as u64;
        }
        file.set_len(size).unwrap();
        file.sync_all().unwrap();
        crate::assets::hex(&hash.finalize())
    }

    /// Bytes that are never zero, with runs of zero pages at the beginning,
    /// in the middle, across the border of two pieces and at the end, and a
    /// last page that is no whole one.
    fn with_holes() -> Vec<u8> {
        let mut holds = vec![0u8; 3 * CHUNK + 6 * PAGE + 5];
        for (number, byte) in holds.iter_mut().enumerate() {
            *byte = (number % 251) as u8 + 1;
        }
        holds[..3 * PAGE].fill(0);
        holds[40 * PAGE..47 * PAGE].fill(0);
        holds[CHUNK - 2 * PAGE..CHUNK + 3 * PAGE].fill(0);
        let end = holds.len();
        holds[3 * CHUNK + 2 * PAGE..end].fill(0);
        holds
    }

    #[test]
    fn pages_that_follow_each_other_are_one_run() {
        assert_eq!(runs(&vec![7u8; CHUNK]), [(0, CHUNK)]);
        let mut holes = vec![0u8; 10 * PAGE];
        holes[PAGE..3 * PAGE].fill(1);
        holes[5 * PAGE] = 1;
        holes[6 * PAGE + 17] = 1;
        holes[8 * PAGE + PAGE - 1] = 1;
        assert_eq!(
            runs(&holes),
            [(PAGE, 2 * PAGE), (5 * PAGE, 2 * PAGE), (8 * PAGE, PAGE)]
        );
        // The last page of a file may be a short one.
        assert_eq!(runs(&vec![3u8; 2 * PAGE + 100]), [(0, 2 * PAGE + 100)]);
        let mut short = vec![0u8; 2 * PAGE + 100];
        short[2 * PAGE + 99] = 1;
        assert_eq!(runs(&short), [(2 * PAGE, 100)]);
        assert_eq!(runs(&vec![0u8; 3 * PAGE]), []);
        assert_eq!(runs(&[]), []);
    }

    #[test]
    fn a_copy_writes_once_for_each_run_and_not_for_each_page() {
        let machines = Machines::new();
        // Three pieces without a page of zeroes: three writes, where a write for each page made 768.
        let full = machines.file("full", &vec![9u8; 3 * CHUNK]);
        let to = Counted(
            File::create(machines.kept.path().join("full")).unwrap(),
            0.into(),
        );
        lay(&File::open(&full).unwrap(), &to, 3 * CHUNK as u64).unwrap();
        assert_eq!(to.1.get(), 3);
        // With holes: one for each run within a piece. Zeroes across a border part nothing more.
        let holds = with_holes();
        let holed = machines.file("holed", &holds);
        let to = Counted(
            File::create(machines.kept.path().join("holed")).unwrap(),
            0.into(),
        );
        lay(&File::open(&holed).unwrap(), &to, holds.len() as u64).unwrap();
        assert_eq!(to.1.get(), 5);
    }

    #[test]
    fn a_copy_holds_the_same_bytes_and_the_same_holes_as_the_copy_before() {
        let holds = with_holes();
        let machines = Machines::new();
        let from = File::open(machines.file("asset", &holds)).unwrap();
        let (new, old) = (
            machines.kept.path().join("new"),
            machines.kept.path().join("old"),
        );
        let said = copy(&from, &new).unwrap();
        assert_eq!(said, page_by_page(&from, &old));
        assert_eq!(said, crate::assets::hex(&Sha256::digest(&holds)));
        assert_eq!(std::fs::read(&new).unwrap(), holds);
        assert_eq!(std::fs::read(&old).unwrap(), holds);
        let (new, old) = (
            std::fs::metadata(&new).unwrap(),
            std::fs::metadata(&old).unwrap(),
        );
        assert_eq!(new.len(), old.len());
        // The blocks that are used: a hole is where none is.
        assert_eq!(new.blocks(), old.blocks());
        assert!(
            new.blocks() * 512 < new.len(),
            "the file system here keeps no holes"
        );
        // And one whose last page is a short one that is not zeroes.
        let tail = vec![5u8; CHUNK + PAGE + 7];
        let from = File::open(machines.file("tail", &tail)).unwrap();
        let to = machines.kept.path().join("tail");
        assert_eq!(
            copy(&from, &to).unwrap(),
            crate::assets::hex(&Sha256::digest(&tail))
        );
        assert_eq!(std::fs::read(&to).unwrap(), tail);
    }

    #[test]
    fn machines_have_a_file_once_and_the_last_of_them_takes_it_along() {
        let machines = Machines::new();
        let (one, other) = (machines.directory("one"), machines.directory("other"));
        let mut holds = vec![0; 3 * CHUNK + 5];
        holds[2 * PAGE] = 1;
        holds[3 * CHUNK + 4] = 2;
        let kernel = machines.file("kernel", &holds);
        let of_one = keep(&one, &kernel, None, KERNEL).unwrap();
        let of_other = keep(&other, &kernel, None, KERNEL).unwrap();
        assert_eq!(std::fs::read(&of_one.file).unwrap(), holds);
        assert_eq!(of_one.size, holds.len() as u64);
        assert_eq!(of_one.sha256, crate::assets::hex(&Sha256::digest(&holds)));
        assert_eq!(inode(&of_one.file), inode(&of_other.file));
        assert_ne!(inode(&of_one.file), inode(&kernel), "it is no link outside");

        // What the first began again has stays, and what it had goes.
        let newer = machines.file("newer", b"newer");
        let next = keep(&one, &newer, None, KERNEL).unwrap();
        let_go(&one, std::slice::from_ref(&next));
        assert!(!Path::new(&of_one.file).exists());
        assert_eq!((check(&next), check(&of_other)), (Ok(()), Ok(())));
        assert_eq!(machines.shared(), 2);
        let_go(&other, &[]);
        assert_eq!(machines.shared(), 1);
        let_go(&one, &[]);
        assert_eq!(machines.shared(), 0);
        assert!(kernel.exists() && newer.exists());
    }

    /// A vmm can be killed after a machine's name of a file went and before the
    /// shared one, or in the middle of a copy: the next one to let anything go
    /// takes that along, whatever machine it has.
    #[test]
    fn what_a_killed_vmm_left_goes_with_the_next_that_lets_go() {
        let machines = Machines::new();
        let (one, other) = (machines.directory("one"), machines.directory("other"));
        let of_one = keep(&one, &machines.file("kernel", b"kernel"), None, KERNEL).unwrap();
        let of_other = keep(&other, &machines.file("image", b"image"), None, KERNEL).unwrap();
        std::fs::remove_file(&of_one.file).unwrap();
        std::fs::write(machines.kept.path().join(SHARED).join(NEW), b"half").unwrap();
        assert_eq!(machines.shared(), 3);
        take_away(&other, std::slice::from_ref(&of_other)).unwrap();
        assert_eq!(machines.shared(), 1);
        assert_eq!(check(&of_other), Ok(()));
    }

    #[test]
    fn a_file_that_never_changes_is_not_written_again_on_its_file_system() {
        let machines = Machines::new();
        let one = machines.directory("one");
        let seen = machines.file("seen", b"seen");
        let name = name_of(&File::open(&seen).unwrap(), &seen).unwrap();
        let asset = keep(&one, &seen, Some(&name), "what it is shown").unwrap();
        assert_eq!(inode(&asset.file), inode(&seen));
        assert!(!machines.kept.path().join(SHARED).exists());
    }

    #[test]
    fn a_file_that_is_not_what_its_name_says_is_not_kept() {
        let machines = Machines::new();
        let one = machines.directory("one");
        let seen = machines.file("seen", b"seen");
        let name = "0".repeat(64).parse().unwrap();
        let on = |at: &Path| std::fs::metadata(at).unwrap().dev();
        let mut others = ["/dev/shm", "/var/tmp"].map(Path::new).into_iter();
        let other = others.find(|at| on(at) != on(&one));
        let elsewhere = tempfile::tempdir_in(other.expect("two file systems")).unwrap();
        let far = elsewhere.path().join("seen");
        std::fs::copy(&seen, &far).unwrap();
        let error = keep(&one, &far, Some(&name), "what it is shown").unwrap_err();
        assert!(format!("{error:#}").contains("and not 0000"), "{error:#}");
        assert_eq!(std::fs::read_dir(&one).unwrap().count(), 0);
    }

    #[test]
    fn a_file_that_changed_or_is_gone_is_said_by_name() {
        let machines = Machines::new();
        let one = machines.directory("one");
        let asset = keep(&one, &machines.file("kernel", b"kernel"), None, KERNEL).unwrap();
        assert_eq!(check(&asset), Ok(()));
        std::fs::write(&asset.file, b"kernex").unwrap();
        let later = std::time::SystemTime::now() + std::time::Duration::from_secs(1);
        let changed = File::options().append(true).open(&asset.file).unwrap();
        changed.set_modified(later).unwrap();
        let why = check(&asset).unwrap_err();
        assert!(why.starts_with(&format!("{} holds ", asset.file)), "{why}");
        std::fs::remove_file(&asset.file).unwrap();
        let why = check(&asset).unwrap_err();
        assert!(
            why.starts_with(&format!("{} cannot be read", asset.file)),
            "{why}"
        );
    }

    /// Machines that start at the same moment write a file they all have
    /// once, and each waits until it is whole.
    #[test]
    fn machines_that_start_together_have_one_file() {
        let machines = Machines::new();
        let holds: Vec<u8> = (0..5 * CHUNK).map(|at| (at / 7) as u8).collect();
        let kernel = machines.file("kernel", &holds);
        let directories: Vec<_> = (0..8)
            .map(|machine| machines.directory(&machine.to_string()))
            .collect();
        let together = std::sync::Barrier::new(directories.len());
        let assets: Vec<Asset> = std::thread::scope(|threads| {
            let started: Vec<_> = directories
                .iter()
                .map(|directory| {
                    threads.spawn(|| {
                        together.wait();
                        let asset = keep(directory, &kernel, None, KERNEL).unwrap();
                        assert_eq!(std::fs::read(&asset.file).unwrap(), holds);
                        asset
                    })
                })
                .collect();
            started
                .into_iter()
                .map(|machine| machine.join().unwrap())
                .collect()
        });
        let first = std::fs::metadata(&assets[0].file).unwrap();
        assert!(assets.iter().all(|asset| inode(&asset.file) == first.ino()));
        assert_eq!(first.nlink(), 9);
        assert_eq!(machines.shared(), 1);
    }

    /// What the files VIRTAX_TRY_ASSETS names (with a colon between them) cost
    /// in the directory VIRTAX_TRY_KEPT: for the first machine that has them,
    /// for the next, and for the look before a machine comes back. A file with
    /// its own name is taken as one that never changes.
    #[test]
    #[ignore = "takes times, so it wants a build with --release"]
    fn a_file_takes_so_long_and_so_much_room() {
        use std::time::Instant;
        let kept = tempfile::tempdir_in(std::env::var("VIRTAX_TRY_KEPT").unwrap()).unwrap();
        for file in std::env::var("VIRTAX_TRY_ASSETS").unwrap().split(':') {
            let file = Path::new(file);
            let name: Option<SeenName> = file.file_stem().unwrap().to_str().unwrap().parse().ok();
            let mut assets = Vec::new();
            for (machine, what) in [("one", "first"), ("two", "next"), ("three", "third")] {
                let directory = kept.path().join(machine);
                std::fs::create_dir_all(&directory).unwrap();
                let since = Instant::now();
                assets.push(keep(&directory, file, name.as_ref(), KERNEL).unwrap());
                println!("{what} machine: {} us", since.elapsed().as_micros());
            }
            let is = std::fs::metadata(&assets[0].file).unwrap();
            println!(
                "{} bytes of room, {} by its size",
                is.blocks() * 512,
                is.len()
            );
            for what in ["looked at", "looked at again"] {
                let since = Instant::now();
                assert_eq!(check(&assets[0]), Ok(()));
                println!("{what}: {} us", since.elapsed().as_micros());
            }
        }
    }
}
