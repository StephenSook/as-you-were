//! `raise status`: whether a crash of this server's Linux would end what the server keeps, and what is known about it.
//! Everything is looked up at each call. What was right a minute ago says nothing.

use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use raise_first::keeps::Keeps;
use raise_first::last::LAST;
use raise_first::went::{self, Went};
use serde::{Deserialize, Serialize};

use crate::grow::{self, Grown};
use crate::server::{Region, Silent, Without};
use crate::watch::Looks;
use crate::{gap, load, server};

const WAKES: &str = "/keep/raise/wakes.jsonl";
/// The same, and went::FILE, on the server's own drive (raise/install/arm.sh). /keep can be made anew at any start.
const OLDER_WAKES: &str = "/var/lib/raise/wakes.jsonl";
const OLDER_WENT: &str = "/var/lib/raise/went.json";
/// The last words of the Linux that died last, and for which machine each one died (raise/next).
const WORDS: &str = "/keep/raise/words.json";
const OLDER_WORDS: &str = "/var/lib/raise/words.json";
const CAUSES: &str = "/keep/raise/crashes.jsonl";
/// Ends a restart that hangs (raise/install/restart.sh).
const WATCHDOG: &str = "/dev/watchdog0";
/// Where virtax's monitors keep what a machine is made of, a folder each. That of one that ended stays, without the file.
const MACHINES: &str = "/keep/machines";
const ORDER: &str = "order";
/// How came-up.sh begins when this Linux was not started with our words yet. What is missing besides is most often missing
/// for that reason, and its own way out does not work before that start.
const NOT_YET: [&str; 2] =
    ["the server was not restarted since the installation", "the first start with kept memory was not made"];
/// The processors that this Linux knows, whether they run or not.
const PRESENT: &str = "/sys/devices/system/cpu/present";

#[derive(Debug, Serialize)]
pub struct Status {
    pub protected: bool,
    pub why: Vec<String>,
    levels: [Level; 2],
    /// "machines" or "connections"; null when nobody can tell.
    keeps: Option<&'static str>,
    /// The machines that are kept now.
    machines: Vec<String>,
    /// The machines that run and that a crash would end all the same, each with its reason. Null when nobody can tell.
    unprotected: Option<Without>,
    /// The monitors that do not say which machine they have, by their processes, each with the reason. A crash may end their
    /// machines too. Some have none yet.
    silent: Silent,
    /// What the kept region has left for the machines, and what they may still take. Null when nobody can tell, and on a
    /// server without machines.
    region: Option<Region>,
    /// What follows when that is not enough.
    short: Option<String>,
    kernel: String,
    boot: String,
    /// Seconds since 1970.
    server_started: u64,
    /// Whether this Linux is a second one, which woke up after a crash.
    comeback: bool,
    /// How long there was no second Linux since this one started, in milliseconds. Null when that is not known.
    without_ms: Option<u64>,
    /// How often a second Linux woke up since the installation, and how many of these times somebody had ordered it
    /// (`raise patch`).
    crashes: usize,
    ordered: usize,
    last_crash: Option<Crash>,
    /// How often raise-watch looked at everything since the start. Null when it has not looked yet.
    looks: Option<Looks>,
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
    /// It was none: the server went over to another Linux because it was told to.
    ordered: bool,
}

/// The part of a line in WAKES that is shown here.
#[derive(Deserialize)]
struct Wake {
    boot: String,
    utc: u64,
    /// An older build did not write it, and could not do it.
    #[serde(default)]
    planned: bool,
    went_on: bool,
    asleep: Option<u32>,
    /// An older build did not write it.
    unclear: Option<String>,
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
    let (why, later) = first(why);
    notes.extend(later);
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let since = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |since| since.as_secs());
    let (wakes, went) =
        remembered([&optional(WAKES)?, &optional(went::FILE)?], [&optional(OLDER_WAKES)?, &optional(OLDER_WENT)?]);
    let ([words, older_words, causes], unread) = last_words([WORDS, OLDER_WORDS], CAUSES);
    notes.extend(unread);
    let because = |boot: &str| because(boot, [&words, &older_words], &causes);
    let (crashes, last_crash, asleep, torn) = crashes(&wakes, &went, &optional(LAST)?, because);
    let ordered = ordered(&wakes);
    notes.extend(torn);
    if comeback && let Some(apic) = asleep {
        notes.push(left_out(load::running()?, load::processors(PRESENT)?, apic));
    }
    if comeback {
        notes.extend(smaller(&read("/proc/meminfo")?, grow::recorded().as_ref()));
    }
    if comeback && !Path::new(WATCHDOG).exists() {
        notes
            .push("there is no watchdog here: when a restart of this server hangs, somebody has to press reset".into());
    }
    let keeps = server::keeps(server::System::Runs).ok();
    let unprotected = match keeps {
        Some(Keeps::Connections) => Ok(Default::default()),
        _ => server::unprotected(),
    };
    notes.extend(
        unprotected.as_ref().err().map(|why| format!("whether each machine here is protected is not known: {why}")),
    );
    let (unprotected, silent) = unprotected.map_or((None, Silent::new()), |(without, silent)| (Some(without), silent));
    let region = (keeps != Some(Keeps::Connections)).then(server::region).transpose();
    notes.extend(
        region.as_ref().err().map(|why| format!("whether all machines fit the kept region is not known: {why}")),
    );
    let region = region.ok().flatten();
    let looks = Looks::read();
    notes.extend(looks.as_ref().and_then(|looks| looks.too_many(gap::now())));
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
        keeps: keeps.map(Keeps::name),
        machines: machines(Path::new(MACHINES)).map_err(|error| format!("{MACHINES}: {error}"))?,
        unprotected,
        silent,
        short: region.as_ref().and_then(Region::short),
        region,
        kernel: read("/proc/sys/kernel/osrelease")?.trim().to_owned(),
        boot: load::boot()?,
        server_started: since.saturating_sub(gap::now() / 1000),
        comeback,
        without_ms: without.ok(),
        crashes,
        ordered,
        last_crash,
        looks,
        notes,
    })
}

/// That reason alone when it is one of them, and a note about the others.
fn first(why: Vec<String>) -> (Vec<String>, Option<String>) {
    let Some(at) = why.iter().position(|why| NOT_YET.iter().any(|not_yet| why.starts_with(not_yet))) else {
        return (why, None);
    };
    let others = why.len() - 1;
    let later = format!("raise loaded names {others} more, which may go with that start");
    (vec![why[at].clone()], (others > 0).then_some(later))
}

/// Linux left the processor with this APIC id out, and does not know it (`still::asleep`).
fn left_out(running: usize, present: usize, apic: u32) -> String {
    format!(
        "{running} of {} processors run: the one that this server started with (APIC id {apic}) stays out until the next start",
        present + 1
    )
}

/// A second Linux begins in the memory that was set aside for it, and Linux gives each drive and card less in one.
/// `raise grow` brings back the memory, and not that.
fn smaller(meminfo: &str, grown: Option<&Grown>) -> Option<String> {
    if let Some(grown) = grown {
        let away: u64 = grown.left.iter().map(|left| left.bytes).sum();
        return Some(format!(
            "until the next start this server's drives and cards take fewer requests at a time, and {} MiB of its memory \
             stay away: raise grow says which",
            away >> 20
        ));
    }
    let kib: u64 =
        meminfo.lines().find_map(|line| line.strip_prefix("MemTotal:"))?.split_whitespace().next()?.parse().ok()?;
    Some(format!(
        "until the next start this server's own Linux has {} MiB of memory, and its drives and cards take fewer requests at a time. The machines keep their own memory",
        kib >> 10
    ))
}

fn optional(path: &str) -> Result<String, String> {
    match fs::read_to_string(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(String::new()),
        read => read.map_err(|error| format!("{path}: {error}")),
    }
}

/// The lines about each crash and how the newest went on: from /keep, and from the drive what /keep does not have any more.
fn remembered(now: [&str; 2], older: [&str; 2]) -> (String, String) {
    let ([wakes, went], [older_wakes, older_went]) = (now, older);
    let gone = older_wakes.lines().filter(|line| !wakes.lines().any(|other| other == *line));
    let all = gone.chain(wakes.lines()).map(|line| format!("{line}\n")).collect();
    // Of another crash than the last line it does not count, whichever it is (`crashes`).
    (all, if went.trim().is_empty() { older_went } else { went }.to_owned())
}

/// What the files say of why each Linux died, and which of them do not read. The crash is told without them too.
fn last_words(words: [&str; 2], causes: &str) -> ([String; 3], Vec<String>) {
    let mut unread = Vec::new();
    let mut no = |why: String| unread.push(format!("{why}, so why this server's Linux died may not be known here"));
    let texts = [words[0], words[1], causes].map(|path| {
        optional(path).unwrap_or_else(|why| {
            no(why);
            String::new()
        })
    });
    for (path, text) in words.iter().zip(&texts).filter(|(_, text)| !text.trim().is_empty()) {
        if let Err(error) = serde_json::from_str::<Words>(text) {
            no(format!("{path} does not read: {error}"));
        }
    }
    // Of the causes only the newest line is of the crash that is told.
    if let Some(Err(error)) = texts[2].lines().last().map(serde_json::from_str::<Cause>) {
        no(format!("{causes} does not read to its end: {error}"));
    }
    (texts, unread)
}

/// What is known of why the Linux with this boot id died. `words` are those in /keep and those on the drive.
fn because(boot: &str, words: [&str; 2], causes: &str) -> String {
    let mut words = words.into_iter().filter_map(|words| serde_json::from_str::<Words>(words).ok());
    let words = words.find(|words| words.boot == boot);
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

/// How often a second Linux woke up, the last crash that is known, the processor that sleeps since then, and a note for
/// each file that does not read: what it says could be about a newer crash than the one that is shown. The first program
/// writes its checks down in `wakes`, and how it went on after them in `went`. `last` is on the server's own drive and
/// outlives a restart, which what is in /keep may not.
fn crashes(
    wakes: &str,
    went: &str,
    last: &str,
    because: impl Fn(&str) -> String,
) -> (usize, Option<Crash>, Option<u32>, Vec<String>) {
    let mut torn = Vec::new();
    let wake: Option<Wake> = one(WAKES, wakes.lines().last().unwrap_or_default(), &mut torn);
    let went: Option<Went> = one(went::FILE, went, &mut torn);
    let refused: Option<Last> = one(LAST, last, &mut torn);
    let asleep = wake.as_ref().and_then(|wake| wake.asleep);
    // Only the list has this, and LAST can be of the same crash.
    let hardware = |boot: &str| {
        let unclear = wake.as_ref().filter(|wake| wake.boot == boot).and_then(|wake| wake.unclear.as_ref());
        unclear.map(|why| format!(". Look at the server's hardware: {why}")).unwrap_or_default()
    };
    let refused = refused.map(|last| {
        let text = format!("nothing went on: {}{}{}", last.why, hardware(&last.boot), because(&last.boot));
        let ordered = wake.as_ref().is_some_and(|wake| wake.boot == last.boot && wake.planned);
        (last.boot, Crash { utc: last.utc, text, ordered })
    });
    let woke = wake.as_ref().map(|wake| {
        let text = match went.filter(|went| went.boot == wake.boot) {
            _ if !wake.went_on => format!("nothing went on: {}", wake.reasons.join("; ")),
            Some(went) => went.text(),
            None => "every check passed, and nothing is written down of how it went on".into(),
        };
        let text = text + &hardware(&wake.boot) + &because(&wake.boot);
        (wake.boot.clone(), Crash { utc: wake.utc, text, ordered: wake.planned })
    });
    let newest = match (woke, refused) {
        // Both can be of one crash, and then this one was written later.
        (Some(woke), Some(refused)) if refused.0 == woke.0 => Some(refused),
        (Some(woke), Some(refused)) => {
            // The list has them in their order, whatever the clock said. A Linux that is not in it could not write there,
            // or the list is a new one since then.
            let boots = wakes.lines().filter_map(|line| serde_json::from_str::<Wake>(line).ok()).map(|wake| wake.boot);
            if boots.into_iter().any(|boot| boot == refused.0) {
                Some(woke)
            } else {
                torn.push(format!(
                    "{LAST} tells of a crash that {WAKES} does not know, so only the clock says which was the last one: \
                     that at {}, or that at {}",
                    date(refused.1.utc),
                    date(woke.1.utc)
                ));
                Some(if refused.1.utc > woke.1.utc { refused } else { woke })
            }
        }
        (woke, refused) => woke.or(refused),
    };
    (wakes.lines().count(), newest.map(|(_, crash)| crash), asleep, torn)
}

/// How many of these lines are about a change to another Linux that somebody had ordered.
fn ordered(wakes: &str) -> usize {
    wakes.lines().filter(|line| serde_json::from_str::<Wake>(line).is_ok_and(|wake| wake.planned)).count()
}

/// What a file says, if it is there and not empty.
fn one<T: serde::de::DeserializeOwned>(path: &str, text: &str, torn: &mut Vec<String>) -> Option<T> {
    if text.trim().is_empty() {
        return None;
    }
    let read = serde_json::from_str(text);
    read.map_err(|error| torn.push(format!("{path} does not read, so the last crash may be another one: {error}"))).ok()
}

/// Those that are kept now. A name that begins with a dot is what several of them share.
fn machines(folder: &Path) -> io::Result<Vec<String>> {
    let list = match fs::read_dir(folder) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        list => list?,
    };
    let mut names = Vec::new();
    for entry in list {
        let entry = entry?;
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.starts_with('.') && entry.path().is_dir() && entry.path().join(ORDER).try_exists()? {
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

/// A protected server can have a machine that is not, and more machines than it has memory for. Of both it can be unknown,
/// and then it is no plain yes either. `all`: each monitor has said which machine it has.
fn answer(protected: bool, without: Option<usize>, all: bool, fits: Option<bool>) -> String {
    if !protected {
        return "no".into();
    }
    let except = match without {
        None | Some(0) => String::new(),
        Some(1) => ", except 1 machine".into(),
        Some(more) => format!(", except {more} machines"),
    };
    let but = [
        match without {
            Some(1..) if !all => Some("whether each other machine is protected is not known"),
            Some(_) if all => None,
            _ => Some("whether each machine is protected is not known"),
        },
        match fits {
            Some(true) => None,
            Some(false) => Some("the kept region is too small for all machines"),
            None => Some("whether the kept region has room for all machines is not known"),
        },
    ];
    let but: Vec<&str> = but.into_iter().flatten().collect();
    if but.is_empty() { format!("yes{except}") } else { format!("yes{except}, but {}", but.join(" and ")) }
}

pub fn print(status: &Status) {
    // Without machines there is no region.
    let fits = match status.keeps {
        Some("connections") => Some(true),
        _ => status.region.map(|region| region.short().is_none()),
    };
    for Level { against, protected, .. } in &status.levels {
        let without = status.unprotected.as_ref().map(BTreeMap::len);
        println!("protected against {against}: {}", answer(*protected, without, status.silent.is_empty(), fits));
    }
    for why in &status.why {
        println!("NOT PROTECTED: {why}");
    }
    for (machine, why) in status.unprotected.iter().flatten() {
        println!("NOT PROTECTED: the machine {machine}: {why}");
    }
    for (process, why) in &status.silent {
        println!(
            "NOT KNOWN: whether virtax's monitor with the process {process} has a machine that a crash would end: {why}"
        );
    }
    if let Some(short) = &status.short {
        println!("TOO SMALL: {short}");
    }
    match status.keeps {
        Some("machines") => println!("this server keeps machines: {} now", status.machines.len()),
        Some(keeps) => println!("this server keeps {keeps}, no machines"),
        None => {}
    }
    let ordered = status.last_crash.as_ref().is_some_and(|last| last.ordered);
    let how = match status.comeback {
        true if ordered => "as a second Linux, to which the server was told to change",
        true => "as a second Linux after a crash",
        false => "in the usual way",
    };
    println!("Linux {} started {}, {how}", status.kernel, date(status.server_started));
    if let Some(ms) = status.without_ms {
        println!("since then it was {}.{} s without a second Linux", ms / 1000, ms % 1000 / 100);
    }
    if let Some(looks) = &status.looks {
        println!("whole looks of raise-watch since then: {}, the last one because {}", looks.whole, looks.because);
    }
    match &status.last_crash {
        Some(Crash { utc, text, ordered }) => {
            let of_them = if status.ordered > 0 { format!(" ({} ordered)", status.ordered) } else { String::new() };
            let last = if *ordered { "the last one, which was ordered," } else { "the last crash" };
            println!("comebacks written down: {}{of_them}; {last} {}: {text}", status.crashes, date(*utc))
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
    use crate::grow::Left;

    const ON: &str =
        r#"{"boot":"a","utc":100,"keeps":"machines","after_ms":900,"asleep":0,"went_on":true,"reasons":[]}"#;
    const OFF: &str = r#"{"boot":"b","utc":200,"keeps":"machines","asleep":null,"went_on":false,"reasons":["x","y"]}"#;

    const WENT: &str = r#"{"boot":"a","ended":null,"machines":["web"],"refused":{"db":"it is torn"},"network":true}"#;

    #[test]
    fn the_newest_crash_is_told() {
        let told = |wakes: &str, went: &str, last: &str| {
            let (count, crash, asleep, torn) = crashes(wakes, went, last, |_| String::new());
            assert_eq!(torn, Vec::<String>::new());
            (count, crash, asleep)
        };
        assert_eq!(told("", "", ""), (0, None, None));
        let on = "it went on in a second Linux with 1 of 2 machines; db did not go on: it is torn";
        let on = Crash { utc: 100, text: on.into(), ordered: false };
        assert_eq!(told(&format!("{ON}\n"), WENT, ""), (1, Some(on.clone()), Some(0)));
        let both = format!("{ON}\n{OFF}\n");
        let off = Crash { utc: 200, text: "nothing went on: x; y".into(), ordered: false };
        assert_eq!(told(&both, WENT, ""), (2, Some(off), None));
        // Later than the checks something failed, and the drive could take the reason, or not.
        let why = "nothing went on: no machine goes on: db: it is torn";
        let failed =
            told(&format!("{ON}\n"), "", r#"{"boot":"a","utc":100,"why":"no machine goes on: db: it is torn"}"#);
        assert_eq!(failed.1.map(|crash| crash.text).as_deref(), Some(why));
        let went =
            r#"{"boot":"a","ended":"no machine goes on: db: it is torn","machines":[],"refused":{},"network":null}"#;
        assert_eq!(told(&format!("{ON}\n"), went, "").1.map(|crash| crash.text).as_deref(), Some(why));
        // An older one on the drive is not the last, also when somebody has set the clock back between the two.
        let before = OFF.replace("\"b\"", "\"z\"");
        for utc in [50, 200] {
            let last = format!(r#"{{"boot":"z","utc":{utc},"why":"z"}}"#);
            assert_eq!(told(&format!("{before}\n{ON}\n"), WENT, &last).1, Some(on.clone()));
        }
        // Lost power took /keep, and the drive still knows it.
        assert_eq!(told("", "", r#"{"boot":"a","utc":50,"why":"z"}"#).1.map(|crash| crash.utc), Some(50));
    }

    #[test]
    fn a_change_that_was_ordered_is_no_crash() {
        let planned = ON.replace(r#""after_ms""#, r#""planned":true,"after_ms""#);
        for (wakes, count, last) in [(format!("{ON}\n{planned}\n"), 1, true), (format!("{planned}\n{OFF}\n"), 1, false)]
        {
            assert_eq!(ordered(&wakes), count);
            let (all, newest, ..) = crashes(&wakes, WENT, "", |_| String::new());
            assert_eq!((all, newest.map(|newest| newest.ordered)), (2, Some(last)));
        }
        assert_eq!(ordered(&format!("{ON}\n{OFF}\n")), 0);
    }

    #[test]
    fn a_comeback_is_known_after_the_kept_disk_was_made_anew() {
        let line = format!("{ON}\n");
        let told = |now, older, last: &str| {
            let (wakes, went) = remembered(now, older);
            let (count, crash, ..) = crashes(&wakes, &went, last, |_| String::new());
            (count, crash.map(|crash| crash.text).unwrap_or_default())
        };
        let on = "it went on in a second Linux with 1 of 2 machines; db did not go on: it is torn";
        // An older crash that nothing outlived is not the last one.
        let failed = r#"{"boot":"z","utc":50,"why":"z"}"#;
        assert_eq!(told(["", ""], [&line, WENT], failed), (1, on.into()));
        assert_eq!(told([&line, WENT], [&line, WENT], failed), (1, on.into()));
        // The copy is made a moment after the crash, and until then /keep alone has the newest.
        let newer = r#"{"boot":"c","utc":300,"went_on":true,"asleep":null,"reasons":[]}"#;
        let went = WENT.replace(r#""boot":"a""#, r#""boot":"c""#);
        assert_eq!(told([newer, &went], [&line, WENT], failed), (2, on.into()));
        let unknown = "every check passed, and nothing is written down of how it went on";
        assert_eq!(told([newer, ""], [&line, WENT], failed), (2, unknown.into()));
    }

    #[test]
    fn where_only_the_clock_knows_the_order_that_is_said() {
        for (utc, newest) in [(50, 100), (200, 200)] {
            let last = format!(r#"{{"boot":"z","utc":{utc},"why":"z"}}"#);
            let (_, crash, _, notes) = crashes(ON, WENT, &last, |_| String::new());
            assert_eq!(crash.map(|crash| crash.utc), Some(newest));
            assert_eq!(notes.len(), 1);
            assert!(notes[0].starts_with(&format!("{LAST} tells of a crash that {WAKES} does not know")), "{notes:?}");
        }
    }

    #[test]
    fn before_the_first_start_that_start_is_the_way_out() {
        let check = include_str!("../../install/came-up.sh");
        for not_yet in NOT_YET {
            assert_eq!(check.matches(&format!("NOT PROTECTED: {not_yet}: ")).count(), 1, "{not_yet}");
            let reason = format!("{not_yet}: do that");
            let all = ["the module has no kept region: off".to_owned(), reason.clone(), "x: raise arm".into()];
            let (why, later) = first(all.to_vec());
            assert_eq!(why, [&*reason]);
            assert_eq!(later.as_deref(), Some("raise loaded names 2 more, which may go with that start"));
            assert_eq!(first(why.clone()), (why, None));
        }
        let others = vec!["this start is without kept memory: restart the server".to_owned(), "x".into()];
        assert_eq!(first(others.clone()), (others, None));
        assert_eq!(first(Vec::new()), (Vec::new(), None));
    }

    #[test]
    fn a_processor_that_linux_left_out_is_counted() {
        let said =
            "1 of 2 processors run: the one that this server started with (APIC id 0) stays out until the next start";
        assert_eq!(left_out(1, 1, 0), said);
        // Another one that did not wake is known to Linux.
        assert!(left_out(2, 3, 0).starts_with("2 of 4 processors run: "));
    }

    #[test]
    fn a_second_linux_says_how_much_memory_it_has() {
        let said = smaller("MemTotal:        3028992 kB\nMemFree:          100000 kB\n", None);
        assert!(said.is_some_and(|said| said.contains("own Linux has 2958 MiB of memory, ")));
        assert_eq!(smaller("MemFree: 1 kB\n", None), None);
        let left = |mib: u64| Left { at: 0, bytes: mib << 20, why: "x".into(), by: "b".into(), free: vec![] };
        let grown = Grown { left: vec![left(128), left(224)], ..Default::default() };
        let said = smaller("MemTotal: 3028992 kB\n", Some(&grown)).expect("said");
        assert!(said.contains("fewer requests") && said.contains(" 352 MiB of its memory stay away"), "{said}");
        assert!(!said.contains("2958"), "{said}");
    }

    #[test]
    fn passed_checks_are_no_comeback() {
        let other = WENT.replace(r#""boot":"a""#, r#""boot":"z""#);
        for went in ["", &other] {
            let text = crashes(ON, went, "", |_| String::new()).1.map(|crash| crash.text);
            assert_eq!(text.as_deref(), Some("every check passed, and nothing is written down of how it went on"));
        }
    }

    #[test]
    fn a_file_that_does_not_read_is_named() {
        let half = |text: &str| text[..text.len() / 2].to_owned();
        let (count, crash, _, torn) =
            crashes(&format!("{ON}\n{}", half(OFF)), &half(WENT), &half(WENT), |_| String::new());
        assert_eq!((count, crash), (2, None));
        let named: Vec<_> = torn.iter().filter_map(|note| note.split(' ').next()).collect();
        assert_eq!(named, [WAKES, went::FILE, LAST]);
    }

    #[test]
    fn a_file_on_why_a_linux_died_that_does_not_read_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-last-words-{}", std::process::id()));
        fs::create_dir_all(folder.join("a folder")).expect("a folder");
        let write = |name: &str, text: &str| {
            fs::write(folder.join(name), text).expect("written");
            folder.join(name).to_string_lossy().into_owned()
        };
        let whole = r#"{"boot":"a","reason":"x","lines":[]}"#;
        let cause = "{\"utc\":1,\"boot\":\"a\",\"machine\":\"mch_1\"}\n";
        let (good, half, empty) = (write("good", whole), write("half", &whole[..20]), write("empty", "\n"));
        let (causes, torn) = (write("causes", cause), write("torn", &format!("{cause}{{\"utc\":2")));
        let none = folder.join("none").to_string_lossy().into_owned();
        let other = folder.join("a folder").to_string_lossy().into_owned();
        let named = |words: [&str; 2], causes: &str| -> Vec<String> {
            let (_, unread) = last_words(words, causes);
            assert!(unread.iter().all(|note| note.ends_with("so why this server's Linux died may not be known here")));
            let of =
                |note: &str| [&half, &other, &torn].into_iter().find(|path| note.starts_with(path.as_str())).cloned();
            unread.iter().map(|note| of(note).expect("one of these")).collect()
        };
        assert_eq!(last_words([&good, &none], &causes), ([whole.into(), String::new(), cause.into()], vec![]));
        assert_eq!(named([&none, &empty], &none), Vec::<String>::new());
        assert_eq!(named([&half, &good], &causes), std::slice::from_ref(&half));
        assert_eq!(named([&good, &other], &causes), std::slice::from_ref(&other));
        assert_eq!(named([&good, &none], &torn), std::slice::from_ref(&torn));
        assert_eq!(named([&other, &half], &other), [other.clone(), other.clone(), half.clone()]);
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn a_person_is_sent_to_the_hardware_when_nothing_says_what_ended_it() {
        let line = ON.replace(r#""reasons""#, r#""unclear":"what ended the dead Linux is not known: x","reasons""#);
        assert_ne!(line, ON);
        let text = crashes(&line, WENT, "", |_| ". y".into()).1.expect("a crash").text;
        let end = "it is torn. Look at the server's hardware: what ended the dead Linux is not known: x. y";
        assert!(text.ends_with(end), "{text}");
    }

    #[test]
    fn a_person_is_sent_there_also_when_another_reason_ended_it_all() {
        let line = OFF.replace(r#""reasons""#, r#""unclear":"what ended the dead Linux is not known: z","reasons""#);
        assert_ne!(line, OFF);
        let told = |last: &str| crashes(&line, "", last, |_| ". w".into()).1.expect("a crash").text;
        let look = "nothing went on: x; y. Look at the server's hardware: what ended the dead Linux is not known: z. w";
        assert_eq!(told(""), look);
        // Both files are of this crash, and only the list says what is not known.
        assert_eq!(told(r#"{"boot":"b","utc":200,"why":"x; y"}"#), look);
        // Of another crash the list says nothing.
        assert_eq!(told(r#"{"boot":"z","utc":300,"why":"v"}"#), "nothing went on: v. w");
    }

    #[test]
    fn a_crash_is_told_with_its_own_cause_and_no_other() {
        let words = r#"{"boot":"a","reason":"Kernel panic - not syncing: x","lines":["[    1.000000] y"]}"#;
        let causes =
            "{\"utc\":1,\"boot\":\"a\",\"machine\":\"mch_1\"}\n{\"utc\":2,\"boot\":\"b\",\"machine\":null}\nhalf";
        let other = r#"{"boot":"b","reason":"Kernel panic - not syncing: z","lines":[]}"#;
        // In /keep, or on the drive alone: /keep is empty after a power cut, and can have those of a later crash.
        for words in [[words, ""], [words, other], ["", words], [other, words], ["half", words]] {
            let told = crashes(ON, WENT, "", |boot| because(boot, words, causes)).1.expect("a crash");
            assert_eq!(
                told.text,
                "it went on in a second Linux with 1 of 2 machines; db did not go on: it is torn. It died of: Kernel \
                 panic - not syncing: x. It was at work for machine mch_1 then"
            );
        }
        assert_eq!(
            crashes(OFF, "", "", |boot| because(boot, [words, words], causes)).1.expect("a crash").text,
            "nothing went on: x; y"
        );
        assert_eq!(because("a", ["", ""], ""), "");
    }

    #[test]
    fn a_machine_that_is_not_protected_shows_in_the_first_line() {
        let said = [(true, 0), (true, 1), (true, 2), (false, 2)]
            .map(|(server, machines)| answer(server, Some(machines), true, Some(true)));
        assert_eq!(said, ["yes", "yes, except 1 machine", "yes, except 2 machines", "no"]);
    }

    #[test]
    fn what_is_not_known_is_no_plain_yes() {
        let each = "whether each machine is protected is not known";
        assert_eq!(answer(true, None, true, Some(true)), format!("yes, but {each}"));
        assert_eq!(answer(true, Some(0), false, Some(true)), format!("yes, but {each}"));
        let other = "yes, except 2 machines, but whether each other machine is protected is not known";
        assert_eq!(answer(true, Some(2), false, Some(true)), other);
        let room = "whether the kept region has room for all machines is not known";
        assert_eq!(answer(true, Some(1), true, None), format!("yes, except 1 machine, but {room}"));
        assert_eq!(answer(true, None, true, None), format!("yes, but {each} and {room}"));
        assert_eq!(answer(false, None, false, None), "no");
    }

    #[test]
    fn a_region_that_is_promised_twice_shows_in_the_first_line() {
        let said = [(true, 0), (true, 1), (false, 0)]
            .map(|(server, machines)| answer(server, Some(machines), true, Some(false)));
        let but = ", but the kept region is too small for all machines";
        assert_eq!(said, [format!("yes{but}"), format!("yes, except 1 machine{but}"), "no".into()]);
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
    fn what_they_share_is_no_machine_and_neither_is_one_that_ended() {
        let folder = std::env::temp_dir().join(format!("raise-status-{}", std::process::id()));
        for name in ["mch_b", "mch_a", "mch_ended", ".assets"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
            if name != "mch_ended" {
                fs::write(folder.join(name).join(ORDER), "").expect("a file");
            }
        }
        fs::write(folder.join("file"), "").expect("a file");
        assert_eq!(machines(&folder).expect("it reads"), ["mch_a", "mch_b"]);
        fs::remove_dir_all(&folder).expect("it goes");
        assert_eq!(machines(&folder).expect("nothing is there"), Vec::<String>::new());
    }
}
