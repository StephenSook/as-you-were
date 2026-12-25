//! How long this server was without a second Linux since its Linux started: from the start to the first load, and each
//! time from taking one out to loading the next. A crash in that time ends every machine, so it is counted and shown.

use std::fs;
use std::io;
use std::path::Path;

use serde::{Deserialize, Serialize};

use crate::load;

const FILE: &str = "/run/raise/without.json";
/// What was found last about this server, for whoever asks more often than that takes. A worker with VIRTAX_PROTECTED
/// reads it.
const TOLD: &str = "/run/raise/server.json";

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
    let text = serde_json::json!({ "boot": load::boot()?, "at_ms": now(), "lacks": lacks }).to_string();
    load::write(Path::new(TOLD), text.as_bytes()).map_err(|error| format!("{TOLD}: {error}"))
}

/// What `tell` left the last time in this start, and when that was.
pub fn told() -> Option<(u64, Vec<String>)> {
    #[derive(Deserialize)]
    struct Told {
        boot: String,
        at_ms: u64,
        lacks: Vec<String>,
    }
    let told: Told = serde_json::from_slice(&fs::read(TOLD).ok()?).ok()?;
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
}
