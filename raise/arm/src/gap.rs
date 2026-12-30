//! How long this server was without a second Linux since its Linux started: from the start to the first load, and each
//! time from taking one out to loading the next. A crash in that time ends every machine, so it is counted and shown.

use std::fs::{self, File};
use std::io;
use std::path::Path;
use std::thread;
use std::time::Duration;

use serde::{Deserialize, Serialize};

use crate::load;

const FILE: &str = "/run/raise/without.json";
/// What was found last about this server, for whoever asks more often than that takes. A worker with VIRTAX_PROTECTED
/// reads it.
const TOLD: &str = "/run/raise/server.json";
/// Whoever writes that file holds this one, so nobody writes over what he has not read.
const TELLING: &str = "/run/raise/server.lock";

/// Milliseconds on the clock that begins with this Linux and goes on while it sleeps.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Gap {
    /// All the times without one that are over.
    ms: u64,
    /// When the present one began. None while a second Linux is loaded.
    since: Option<u64>,
}

/// Nobody has loaded one yet.
const START: Gap = Gap { ms: 0, since: Some(0) };

impl Gap {
    fn ended(self, now: u64) -> Gap {
        Gap { ms: self.until(now), since: None }
    }

    fn begun(self, now: u64) -> Gap {
        Gap { since: self.since.or(Some(now)), ..self }
    }

    /// The whole time without one, up to now.
    fn until(self, now: u64) -> u64 {
        self.ms + self.since.map_or(0, |since| now.saturating_sub(since))
    }
}

pub fn now() -> u64 {
    let mut time = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // SAFETY: the kernel writes one timespec, and with this clock the call cannot fail.
    unsafe { libc::clock_gettime(libc::CLOCK_BOOTTIME, &mut time) };
    time.tv_sec.unsigned_abs() * 1000 + time.tv_nsec.unsigned_abs() / 1_000_000
}

fn read() -> Result<Gap, String> {
    match fs::read_to_string(FILE) {
        Ok(text) => serde_json::from_str(&text).map_err(|error| format!("{FILE}: {error}")),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(START),
        Err(error) => Err(format!("{FILE}: {error}")),
    }
}

fn change(to: impl Fn(Gap, u64) -> Gap) -> Result<(), String> {
    // A file that does not read is worth less than protection: the count begins anew with the whole time until now.
    let gap = to(read().unwrap_or(START), now());
    let text = serde_json::to_vec(&gap).map_err(|error| error.to_string())?;
    load::write(Path::new(FILE), &text).map_err(|error| format!("{FILE}: {error}"))
}

/// Leaves what this server lacks to be protected, with the time when that was so.
pub fn tell(lacks: &[String]) -> Result<(), String> {
    // A program that stands still with the lock must not keep a new answer from the worker.
    let _lock = alone(Path::new(TELLING));
    leave(Path::new(TOLD), lacks)
}

/// What `tell` left the last time in this start, and when that was.
pub type Told = (u64, Vec<String>);

pub fn told() -> Option<Told> {
    read_told(Path::new(TOLD))
}

/// Says the same again with the time of now, if nobody has said anything since it was read. False when somebody has.
pub fn renew(told: &Told) -> Result<bool, String> {
    renew_at(Path::new(TOLD), Path::new(TELLING), told)
}

fn renew_at(file: &Path, lock: &Path, told: &Told) -> Result<bool, String> {
    let lock = alone(lock);
    if lock.is_none() || read_told(file).as_ref() != Some(told) {
        return Ok(false);
    }
    leave(file, &told.1).map(|()| true)
}

/// This file with its lock, or nothing when somebody else holds that for a second. To write takes much less.
fn alone(lock: &Path) -> Option<File> {
    let file = File::options().write(true).create(true).truncate(false).open(lock).ok()?;
    for _ in 0..100 {
        if file.try_lock().is_ok() {
            return Some(file);
        }
        thread::sleep(Duration::from_millis(10));
    }
    None
}

/// Beside what is lacking stands whether only a restart of the server makes it ready again.
fn leave(file: &Path, lacks: &[String]) -> Result<(), String> {
    let restart = !lacks.is_empty() && crate::is_stuck();
    let text = serde_json::json!({ "boot": load::boot()?, "at_ms": now(), "lacks": lacks, "restart": restart });
    load::write(file, text.to_string().as_bytes()).map_err(|error| format!("{}: {error}", file.display()))
}

fn read_told(file: &Path) -> Option<Told> {
    #[derive(Deserialize)]
    struct Told {
        boot: String,
        at_ms: u64,
        lacks: Vec<String>,
    }
    let told: Told = serde_json::from_slice(&fs::read(file).ok()?).ok()?;
    (load::boot().as_ref() == Ok(&told.boot)).then_some((told.at_ms, told.lacks))
}

/// A second Linux is loaded from now on.
pub fn ended() -> Result<(), String> {
    change(Gap::ended)
}

/// There is none from now on.
pub fn begun() -> Result<(), String> {
    change(Gap::begun)
}

/// Milliseconds without one since this Linux started.
pub fn whole() -> Result<u64, String> {
    read().map(|gap| gap.until(now()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_time_without_one_counts_once() {
        assert_eq!(START.until(7000), 7000);
        let loaded = START.ended(7000);
        assert_eq!((loaded.until(9000), loaded.since), (7000, None));
        let out = loaded.begun(10_000);
        assert_eq!(out.until(10_500), 7500);
        assert_eq!(out.begun(10_900), out, "taken out twice is one time without it");
        assert_eq!(out.ended(11_000).until(99_000), 8000);
    }

    #[test]
    fn an_old_answer_is_never_written_over_a_new_one() {
        let folder = std::env::temp_dir().join(format!("raise-told-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("the folder of this test");
        let (file, lock) = (folder.join("server.json"), folder.join("server.lock"));
        leave(&file, &[]).expect("a first answer");
        let first = read_told(&file).expect("it reads");
        thread::sleep(Duration::from_millis(5));
        assert_eq!(renew_at(&file, &lock, &first), Ok(true));
        let second = read_told(&file).expect("it reads");
        assert!(second.0 > first.0 && second.1.is_empty());
        // Somebody finds a reason after the second one was read.
        leave(&file, &["gone".to_owned()]).expect("a reason");
        // A Linux of an ordinary start gets what it lacks without another one.
        let text = fs::read_to_string(&file).expect("the answer");
        assert!(text.contains(r#""restart":false"#), "{text}");
        assert_eq!(renew_at(&file, &lock, &second), Ok(false));
        let third = read_told(&file).expect("it reads");
        assert_eq!(third.1, ["gone"]);
        // Or is just about to say it.
        let held = alone(&lock).expect("the lock");
        assert_eq!(renew_at(&file, &lock, &third), Ok(false));
        drop(held);
        assert_eq!(renew_at(&file, &lock, &third), Ok(true));
        fs::remove_dir_all(folder).expect("the folder of this test");
    }
}
