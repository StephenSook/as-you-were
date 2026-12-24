//! `raise status`: whether a crash of this server's Linux would end what the server keeps, and what is known about it.
//! Everything is looked up at each call. What was right a minute ago says nothing.

use std::fs;
use std::io;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use raise_first::keeps::Keeps;
use raise_first::last::LAST;
use serde::{Deserialize, Serialize};

use crate::{gap, load, server};

const WAKES: &str = "/keep/raise/wakes.jsonl";
/// The last words of the Linux that died last, and for which machine each one died (raise/next).
const WORDS: &str = "/keep/raise/words.json";
const CAUSES: &str = "/keep/raise/crashes.jsonl";
/// Ends a restart that hangs (raise/install/restart.sh).
const WATCHDOG: &str = "/dev/watchdog0";
/// Where virtax's monitors keep what a machine is made of, a folder each.
const MACHINES: &str = "/keep/machines";

#[derive(Debug, Serialize)]
pub struct Status {
    pub protected: bool,
    pub why: Vec<String>,
    levels: [Level; 2],
    /// "machines" or "connections"; null when nobody can tell.
    keeps: Option<&'static str>,
    /// The machines that have a folder in /keep. Whether each one of them is protected its monitor knows, and virtax's
    /// worker shows it (`vx machine get`).
    machines: Vec<String>,
    kernel: String,
    boot: String,
    /// Seconds since 1970.
    server_started: u64,
    /// Whether this Linux is a second one, which woke up after a crash.
    comeback: bool,
    /// How long there was no second Linux since this one started, in milliseconds. Null when that is not known.
    without_ms: Option<u64>,
    /// How often a second Linux woke up since the kept disk was made.
    crashes: usize,
    last_crash: Option<Crash>,
    notes: Vec<String>,
}

/// What can happen to a server, and whether its machines live on then.
#[derive(Debug, Serialize)]
struct Level {
    against: &'static str,
    protected: bool,
    why: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
struct Crash {
    utc: u64,
    text: String,
}

/// The part of a line in WAKES that is shown here.
#[derive(Deserialize)]
struct Wake {
    boot: String,
    utc: u64,
    went_on: bool,
    asleep: Option<u32>,
    reasons: Vec<String>,
}

/// What is in LAST.
#[derive(Deserialize)]
struct Last {
    boot: String,
    utc: u64,
    why: String,
}

#[derive(Deserialize)]
struct Words {
    boot: String,
    reason: Option<String>,
}

#[derive(Deserialize)]
struct Cause {
    boot: String,
    machine: Option<String>,
}

/// `why` has every reason against protection, and `notes` what a person should know besides.
pub fn status(why: Vec<String>, mut notes: Vec<String>, comeback: bool) -> Result<Status, String> {
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let since = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |since| since.as_secs());
    let (wakes, last) = (optional(WAKES)?, optional(LAST)?);
    let because =
        |boot: &str| because(boot, &optional(WORDS).unwrap_or_default(), &optional(CAUSES).unwrap_or_default());
    let (crashes, last_crash, asleep) = crashes(&wakes, &last, because);
    if comeback && let Some(apic) = asleep {
        notes.push(format!(
            "the processor with APIC id {apic} sleeps since the crash: only a restart of the server brings it back"
        ));
    }
    if comeback && !Path::new(WATCHDOG).exists() {
        notes
            .push("there is no watchdog here: when a restart of this server hangs, somebody has to press reset".into());
    }
    let without = gap::whole();
    notes.extend(without.as_ref().err().cloned());
    Ok(Status {
        protected: why.is_empty(),
        levels: [
            Level { against: "a crash of this server's Linux", protected: why.is_empty(), why: why.clone() },
            Level {
                against: "the loss of the whole server",
                protected: false,
                why: vec!["no copy of it in another server is known here".into()],
            },
        ],
        why,
        keeps: server::keeps(server::System::Runs).ok().map(Keeps::name),
        machines: machines(Path::new(MACHINES)).map_err(|error| format!("{MACHINES}: {error}"))?,
        kernel: read("/proc/sys/kernel/osrelease")?.trim().to_owned(),
        boot: load::boot()?,
        server_started: since.saturating_sub(gap::now() / 1000),
        comeback,
        without_ms: without.ok(),
        crashes,
        last_crash,
        notes,
    })
}

fn optional(path: &str) -> Result<String, String> {
    match fs::read_to_string(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(String::new()),
        read => read.map_err(|error| format!("{path}: {error}")),
    }
}

/// What is known of why the Linux with this boot id died.
fn because(boot: &str, words: &str, causes: &str) -> String {
    let words = serde_json::from_str::<Words>(words).ok().filter(|words| words.boot == boot);
    let mut lines = causes.lines().rev().filter_map(|line| serde_json::from_str::<Cause>(line).ok());
    let machine = lines.find(|cause| cause.boot == boot).and_then(|cause| cause.machine);
    let mut text = String::new();
    if let Some(reason) = words.and_then(|words| words.reason) {
        text += &format!(". It died of: {reason}");
    }
    if let Some(machine) = machine {
        text += &format!(". It was at work for machine {machine} then");
    }
    text
}

/// How often a second Linux woke up, the last crash that is known, and the processor that sleeps since then. The file on
/// the server's own drive outlives a restart, and the one in /keep may not.
fn crashes(wakes: &str, last: &str, because: impl Fn(&str) -> String) -> (usize, Option<Crash>, Option<u32>) {
    let wake = wakes.lines().last().and_then(|line| serde_json::from_str::<Wake>(line).ok());
    let refused = serde_json::from_str::<Last>(last).ok();
    let asleep = wake.as_ref().and_then(|wake| wake.asleep);
    let woke = wake.map(|wake| Crash {
        utc: wake.utc,
        text: match wake.went_on {
            true => format!("it went on in a second Linux{}", because(&wake.boot)),
            false => format!("nothing went on: {}{}", wake.reasons.join("; "), because(&wake.boot)),
        },
    });
    let refused = refused
        .map(|last| Crash { utc: last.utc, text: format!("nothing went on: {}{}", last.why, because(&last.boot)) });
    let newest = match (woke, refused) {
        // Both are of one crash then, and this one also knows when something failed after the checks.
        (Some(woke), Some(refused)) if refused.utc >= woke.utc => Some(refused),
        (woke, refused) => woke.or(refused),
    };
    (wakes.lines().count(), newest, asleep)
}

/// A name that begins with a dot is what several of them share.
fn machines(folder: &Path) -> io::Result<Vec<String>> {
    let list = match fs::read_dir(folder) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        list => list?,
    };
    let mut names = Vec::new();
    for entry in list {
        let entry = entry?;
        let name = entry.file_name().to_string_lossy().into_owned();
        if entry.file_type()?.is_dir() && !name.starts_with('.') {
            names.push(name);
        }
    }
    names.sort();
    Ok(names)
}

/// As `2026-12-24T00:01:02Z`. A year begins with March here, so that the day more comes at its end.
fn date(utc: u64) -> String {
    let (days, second) = (utc / 86_400 + 719_468, utc % 86_400);
    let (era, day) = (days / 146_097, days % 146_097);
    let year = (day - day / 1460 + day / 36_524 - day / 146_096) / 365;
    let day = day - (365 * year + year / 4 - year / 100);
    let month = (5 * day + 2) / 153;
    let day = day - (153 * month + 2) / 5 + 1;
    let (month, next) = if month < 10 { (month + 3, 0) } else { (month - 9, 1) };
    let year = era * 400 + year + next;
    format!("{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}Z", second / 3600, second % 3600 / 60, second % 60)
}

pub fn print(status: &Status) {
    for Level { against, protected, .. } in &status.levels {
        println!("protected against {against}: {}", if *protected { "yes" } else { "no" });
    }
    for why in &status.why {
        println!("NOT PROTECTED: {why}");
    }
    match status.keeps {
        Some("machines") => println!("this server keeps machines: {} now", status.machines.len()),
        Some(keeps) => println!("this server keeps {keeps}, no machines"),
        None => {}
    }
    let how = if status.comeback { "as a second Linux after a crash" } else { "in the usual way" };
    println!("Linux {} started {}, {how}", status.kernel, date(status.server_started));
    if let Some(ms) = status.without_ms {
        println!("since then it was {}.{} s without a second Linux", ms / 1000, ms % 1000 / 100);
    }
    match &status.last_crash {
        Some(Crash { utc, text }) => {
            println!("comebacks written down in /keep: {}; the last crash {}: {text}", status.crashes, date(*utc))
        }
        None => println!("no crash is written down"),
    }
    for note in &status.notes {
        println!("note: {note}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ON: &str =
        r#"{"boot":"a","utc":100,"keeps":"machines","after_ms":900,"asleep":0,"went_on":true,"reasons":[]}"#;
    const OFF: &str = r#"{"boot":"b","utc":200,"keeps":"machines","asleep":null,"went_on":false,"reasons":["x","y"]}"#;

    #[test]
    fn the_newest_crash_is_told() {
        let told = |wakes: &str, last: &str| crashes(wakes, last, |_| String::new());
        assert_eq!(told("", ""), (0, None, None));
        let on = Crash { utc: 100, text: "it went on in a second Linux".into() };
        assert_eq!(told(&format!("{ON}\n"), ""), (1, Some(on.clone()), Some(0)));
        let both = format!("{ON}\n{OFF}\n");
        let off = Crash { utc: 200, text: "nothing went on: x; y".into() };
        assert_eq!(told(&both, ""), (2, Some(off), None));
        // It went on, and later than the checks something failed: both have the time of the same crash.
        let failed = told(&format!("{ON}\n"), r#"{"boot":"a","utc":100,"why":"/next ended: exit status: 1"}"#);
        assert_eq!(failed.1.map(|crash| crash.text), Some("nothing went on: /next ended: exit status: 1".into()));
        // An older one on the drive is not the last.
        assert_eq!(told(&format!("{ON}\n"), r#"{"boot":"z","utc":50,"why":"z"}"#).1, Some(on));
        // Lost power took /keep, and the drive still knows it.
        assert_eq!(told("", r#"{"boot":"a","utc":50,"why":"z"}"#).1.map(|crash| crash.utc), Some(50));
    }

    #[test]
    fn a_crash_is_told_with_its_own_cause_and_no_other() {
        let words = r#"{"boot":"a","reason":"Kernel panic - not syncing: x","lines":["[    1.000000] y"]}"#;
        let causes =
            "{\"utc\":1,\"boot\":\"a\",\"machine\":\"mch_1\"}\n{\"utc\":2,\"boot\":\"b\",\"machine\":null}\nhalf";
        let told = crashes(ON, "", |boot| because(boot, words, causes)).1.expect("a crash");
        assert_eq!(
            told.text,
            "it went on in a second Linux. It died of: Kernel panic - not syncing: x. It was at work for machine mch_1 then"
        );
        assert_eq!(
            crashes(OFF, "", |boot| because(boot, words, causes)).1.expect("a crash").text,
            "nothing went on: x; y"
        );
        assert_eq!(because("a", "", ""), "");
    }

    #[test]
    fn a_time_is_shown_as_a_date() {
        assert_eq!(date(0), "1970-01-01T00:00:00Z");
        assert_eq!(date(1_798_070_462), "2026-12-24T00:01:02Z");
        assert_eq!(date(1_709_210_096), "2024-02-29T12:34:56Z");
        assert_eq!(date(4_107_542_399), "2100-02-28T23:59:59Z");
        assert_eq!(date(4_107_542_400), "2100-03-01T00:00:00Z");
    }

    #[test]
    fn what_they_share_is_no_machine() {
        let folder = std::env::temp_dir().join(format!("raise-status-{}", std::process::id()));
        for name in ["mch_b", "mch_a", ".assets"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
        }
        fs::write(folder.join("file"), "").expect("a file");
        assert_eq!(machines(&folder).expect("it reads"), ["mch_a", "mch_b"]);
        fs::remove_dir_all(&folder).expect("it goes");
        assert_eq!(machines(&folder).expect("nothing is there"), Vec::<String>::new());
    }
}
