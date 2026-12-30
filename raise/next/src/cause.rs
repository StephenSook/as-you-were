//! For which machine the processor was at work that crashed the server, and the machine that does that again and again.
//! Such a one stays down, so that the others can go on. A crash of which nobody knows the cause keeps no machine down.

use raise_state::record::Record;
use serde::{Deserialize, Serialize};
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

/// A line for each crash, the newest last.
pub const FILE: &str = "/keep/raise/crashes.jsonl";
/// A machine stays down with this many crashes in so many seconds.
const CRASHES: usize = 3;
const WITHIN: u64 = 600;
/// As many lines as the file has at most.
const LINES: usize = 100;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
struct Crash {
    /// Seconds since 1970 when that Linux died, and its boot id.
    utc: u64,
    boot: String,
    machine: Option<String>,
}

/// One crash. It is the same for all machines, and at most one of them is the one that it asks for.
pub struct Cause {
    file: PathBuf,
    utc: u64,
    boot: String,
    /// The number that the machine's monitor gave to it.
    guilty: Option<u64>,
    found: Mutex<Found>,
}

#[derive(Default)]
struct Found {
    noted: bool,
    /// The machine that stays down.
    down: Option<String>,
    said: Vec<String>,
}

impl Cause {
    /// With the reason when the kernel left nothing that can be read. That crash is one more all the same, and each
    /// machine that waits for it has a reason of its own to say.
    pub fn find(room: Result<&[u8], &String>, number: u64, boot: &str) -> (Self, Option<String>) {
        match room.map_err(Clone::clone).and_then(|room| Self::read(room, number, boot)) {
            Ok(cause) => (cause, None),
            Err(why) => (Self::unknown(boot), Some(why)),
        }
    }

    fn read(room: &[u8], number: u64, boot: &str) -> Result<Self, String> {
        let record = Record::read(room, number)?;
        Ok(Self {
            file: FILE.into(),
            utc: record.head.realtime / 1_000_000_000,
            boot: boot.to_owned(),
            guilty: record.guilty(),
            found: Mutex::default(),
        })
    }

    /// Its time is the one of now: this Linux began seconds after the other one died.
    fn unknown(boot: &str) -> Self {
        let now = SystemTime::now().duration_since(UNIX_EPOCH);
        Self {
            file: FILE.into(),
            utc: now.map_or(0, |since| since.as_secs()),
            boot: boot.to_owned(),
            guilty: None,
            found: Mutex::default(),
        }
    }

    /// Before a machine goes on, or it could crash the server again without a word of the last time. An error is why it
    /// stays down.
    pub fn may_go_on(&self, machine: &str, crash: u64) -> Result<(), String> {
        if self.guilty != Some(crash) {
            return Ok(());
        }
        let mut found = self.found.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        found.noted = true;
        let count = match self.note(Some(machine)) {
            Ok(count) => count,
            // It is not this machine's fault that nothing can be written.
            Err(why) => {
                found.said.push(format!("the server crashed for machine {machine}, and that is not counted: {why}"));
                return Ok(());
            }
        };
        let minutes = WITHIN / 60;
        found.said.push(format!(
            "the server crashed while it was at work for machine {machine}: {count} times in {minutes} minutes"
        ));
        if count < CRASHES {
            return Ok(());
        }
        found.down = Some(machine.to_owned());
        Err(format!(
            "this server crashed {count} times in {minutes} minutes while it was at work for this machine. It stays down \
             until somebody stops it and starts it again"
        ))
    }

    /// The machine that stays down for this, and what is to be written down. A crash of which no machine is the cause is
    /// noted too.
    pub fn over(&self) -> (Option<String>, Vec<String>) {
        let mut found = self.found.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        if !found.noted {
            found.noted = true;
            let what = match self.guilty {
                Some(_) => "the server crashed while it was at work for a machine that is not here",
                None => "of this crash no machine is known to be the cause",
            };
            found.said.push(self.note(None).map_or_else(|why| format!("{what}: {why}"), |_| what.to_owned()));
        }
        (found.down.clone(), std::mem::take(&mut found.said))
    }

    /// Writes the crash down, and counts this machine's in the time that matters, with this one.
    fn note(&self, machine: Option<&str>) -> Result<usize, String> {
        let failed = |error: std::io::Error| format!("{}: {error}", self.file.display());
        let text = match fs::read_to_string(&self.file) {
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => String::new(),
            text => text.map_err(failed)?,
        };
        // A crash can have left half a line, and one Linux dies once.
        let older = text.lines().filter_map(|line| serde_json::from_str::<Crash>(line).ok());
        let mut all: Vec<_> = older.filter(|crash| crash.boot != self.boot).collect();
        all.push(Crash { utc: self.utc, boot: self.boot.clone(), machine: machine.map(str::to_owned) });
        let counts = |crash: &&Crash| crash.machine.as_deref() == machine && crash.utc.abs_diff(self.utc) <= WITHIN;
        let count = all.iter().filter(counts).count();

        let mut text = String::new();
        for crash in &all[all.len().saturating_sub(LINES)..] {
            text += &serde_json::to_string(crash).map_err(|error| error.to_string())?;
            text.push('\n');
        }
        let write = || -> std::io::Result<()> {
            let folder = self.file.parent().unwrap_or(Path::new("/"));
            let new = self.file.with_extension("new");
            let mut file = File::create(&new)?;
            file.write_all(text.as_bytes())?;
            file.sync_all()?;
            fs::rename(&new, &self.file)?;
            File::open(folder)?.sync_all()
        };
        write().map_err(failed)?;
        Ok(count)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Server(PathBuf);

    impl Server {
        fn new(name: &str) -> Self {
            let folder = std::env::temp_dir().join(format!("raise-next-cause-{name}-{}", std::process::id()));
            fs::create_dir_all(&folder).expect("a folder");
            Self(folder.join("crashes.jsonl"))
        }

        /// A crash at this time for the machine with this number. Machine "one" has 1, "two" has 2, and both ask.
        fn crash(&self, utc: u64, guilty: Option<u64>) -> (Vec<&'static str>, Option<String>) {
            let boot = format!("linux-{utc}-{guilty:?}");
            let cause = Cause { file: self.0.clone(), utc, boot, guilty, found: Mutex::default() };
            let went_on = [("one", 1), ("two", 2)].into_iter().filter(|(name, at)| cause.may_go_on(name, *at).is_ok());
            let went_on = went_on.map(|(name, _)| name).collect();
            (went_on, cause.over().0)
        }

        fn lines(&self) -> Vec<Crash> {
            let text = fs::read_to_string(&self.0).expect("the file");
            text.lines().map(|line| serde_json::from_str(line).expect("a line")).collect()
        }
    }

    impl Drop for Server {
        fn drop(&mut self) {
            fs::remove_dir_all(self.0.parent().expect("a folder")).expect("removed");
        }
    }

    const BOTH: [&str; 2] = ["one", "two"];

    #[test]
    fn the_third_crash_in_ten_minutes_keeps_its_machine_down_and_no_other() {
        let server = Server::new("third");
        assert_eq!(server.crash(1000, Some(1)), (BOTH.into(), None));
        assert_eq!(server.crash(1100, Some(2)), (BOTH.into(), None));
        assert_eq!(server.crash(1200, Some(1)), (BOTH.into(), None));
        assert_eq!(server.crash(1600, Some(1)), (vec!["two"], Some("one".into())));
        let machines: Vec<_> = server.lines().into_iter().map(|crash| crash.machine.expect("a machine")).collect();
        assert_eq!(machines, ["one", "two", "one", "one"]);
    }

    #[test]
    fn a_crash_of_which_the_kernel_wrote_nothing_down_is_written_down_too() {
        let server = Server::new("nothing");
        // No room at all, and one in which there is no record.
        for (boot, room) in [("one", Err(&"no room".to_owned())), ("two", Ok(&[0; 4096][..]))] {
            let (cause, why) = Cause::find(room, 7, boot);
            assert!(why.is_some_and(|why| !why.is_empty()));
            let cause = Cause { file: server.0.clone(), ..cause };
            assert_eq!(cause.over(), (None, vec!["of this crash no machine is known to be the cause".into()]));
        }
        let lines = server.lines();
        assert_eq!(
            lines.iter().map(|crash| (&*crash.boot, &crash.machine)).collect::<Vec<_>>(),
            [("one", &None), ("two", &None)]
        );
        // Together with those that have a record, so it is the same clock.
        let now = SystemTime::now().duration_since(UNIX_EPOCH).expect("a clock").as_secs();
        assert!(lines.iter().all(|crash| now.abs_diff(crash.utc) < 60), "{lines:?}");
    }

    #[test]
    fn crashes_that_are_far_apart_keep_no_machine_down() {
        let server = Server::new("apart");
        for utc in [1000, 1601, 2202, 2803] {
            assert_eq!(server.crash(utc, Some(1)), (BOTH.into(), None));
        }
    }

    #[test]
    fn a_crash_without_a_known_cause_is_written_down_and_counts_for_nobody() {
        let server = Server::new("unknown");
        for utc in 1000..1005 {
            assert_eq!(server.crash(utc, None), (BOTH.into(), None));
            // One for a machine that was not kept.
            assert_eq!(server.crash(utc, Some(7)), (BOTH.into(), None));
        }
        assert!(server.lines().iter().all(|crash| crash.machine.is_none()));
        assert_eq!(server.lines().len(), 10);
        assert_eq!(server.crash(1005, Some(1)), (BOTH.into(), None));
    }

    #[test]
    fn one_crash_counts_once_and_half_a_line_does_no_harm() {
        let server = Server::new("once");
        assert_eq!(server.crash(1000, Some(1)), (BOTH.into(), None));
        // A comeback that broke off and began anew.
        assert_eq!(server.crash(1000, Some(1)), (BOTH.into(), None));
        assert_eq!(server.crash(1000, Some(1)), (BOTH.into(), None));
        assert_eq!(server.lines().len(), 1);
        fs::write(&server.0, fs::read_to_string(&server.0).expect("the file") + "{\"utc\":10").expect("written");
        assert_eq!(server.crash(1001, Some(1)), (BOTH.into(), None));
        assert_eq!(server.lines().len(), 2);
    }

    #[test]
    fn the_file_does_not_grow_for_ever() {
        let server = Server::new("long");
        for utc in 0..150 {
            server.crash(utc * 1000, None);
        }
        assert_eq!((server.lines().len(), server.lines()[99].utc), (LINES, 149_000));
    }

    #[test]
    fn a_machine_goes_on_when_its_crash_cannot_be_written_down() {
        let file = "/proc/none/crashes.jsonl".into();
        let cause = Cause { file, utc: 1, boot: "a".into(), guilty: Some(1), found: Mutex::default() };
        assert_eq!(cause.may_go_on("one", 1), Ok(()));
        let (down, said) = cause.over();
        assert_eq!((down, said.len()), (None, 1));
        assert!(said[0].contains("that is not counted: /proc/none/crashes.jsonl"), "{said:?}");
    }
}
