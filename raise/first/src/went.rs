//! How it went on after the checks, read from the steps that the program that goes on with the machines wrote down. What
//! the checks found stands in another file, and is written before anything goes on.

use std::collections::BTreeMap;
use std::io::{self, Read};

use serde::{Deserialize, Serialize};

/// About the newest crash alone.
pub const FILE: &str = "/keep/raise/went.json";
/// Where the program that goes on with the machines writes why it ended, when it did not end well.
pub const WHY: &str = "/run/raise/why";
/// So much of it is read, and so much of that is handed on, in bytes: that program ends its reason there too. It goes to
/// the console and to two small files, and may not grow because something went wrong in what wrote it.
const READ: u64 = 4096;
const MOST: usize = 4000;
/// What the steps say when the network is back, and when there was none to bring back.
pub const NETWORK: &str = "the network is there";
pub const NO_NETWORK: &str = "there is no list of the network";
/// What the steps say of a machine, behind its name.
const ON: &str = "goes on";
const STILL: &str = "is back, and stands still";
const WAITS: &str = "runs, and waits for its disks: ";
const NOT: &str = "does NOT go on: ";

#[derive(Debug, Default, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Went {
    /// The boot id of the Linux that died.
    pub boot: String,
    /// Why the server starts again after all. None when its own system started in the second Linux.
    pub ended: Option<String>,
    /// The machines that go on, and why others do not.
    pub machines: Vec<String>,
    pub refused: BTreeMap<String, String>,
    /// Which disks the ones that run still waited for at the last word about them. What they ask of those waits too.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub waits: BTreeMap<String, String>,
    /// Whether the network came back. None when nothing says it.
    pub network: Option<bool>,
}

impl Went {
    /// `steps` has "<time> ms <what was done>" in each line.
    pub fn read(steps: &str) -> Went {
        let mut went = Went::default();
        for step in steps.lines().filter_map(step) {
            if step == NETWORK {
                went.network = Some(true);
            } else if let Some((name, why)) = step.strip_prefix("machine ").and_then(|rest| rest.split_once(' ')) {
                let (why_not, waits) = (why.strip_prefix(NOT), why.strip_prefix(WAITS));
                if why_not.is_none() && waits.is_none() && why != ON && !why.starts_with(STILL) {
                    continue;
                }
                // There can be a line before this one about the same machine, and the newest counts.
                went.machines.retain(|machine| machine != name);
                went.waits.remove(name);
                if let Some(why) = why_not {
                    went.refused.insert(name.into(), why.into());
                    continue;
                }
                went.machines.push(name.into());
                if let Some(disks) = waits {
                    went.waits.insert(name.into(), disks.into());
                }
            }
        }
        if went.network.is_none() && !steps.is_empty() && !steps.contains(NO_NETWORK) {
            went.network = Some(false);
        }
        went
    }

    /// These machines run, whatever the steps say of them: the program that wrote those was ended in the middle.
    pub fn only(&mut self, living: Vec<String>) {
        for gone in self.machines.iter().filter(|machine| !living.contains(machine)) {
            self.refused.insert(gone.clone(), "it ran again, and then it ended".into());
        }
        self.refused.retain(|machine, _| !living.contains(machine));
        self.waits.retain(|machine, _| living.contains(machine));
        self.machines = living;
    }

    /// In one line for a person.
    pub fn text(&self) -> String {
        if let Some(why) = &self.ended {
            return format!("nothing went on: {why}");
        }
        let all = self.machines.len() + self.refused.len();
        let mut text = match (self.machines.len(), all) {
            (_, 0) => "it went on in a second Linux".to_owned(),
            (on, _) => format!("it went on in a second Linux with {on} of {all} machines"),
        };
        for (machine, why) in &self.refused {
            text.push_str(&format!("; {machine} did not go on: {why}"));
        }
        for (machine, disks) in &self.waits {
            text.push_str(&format!("; {machine} still waited for its disks: {disks}"));
        }
        if self.network == Some(false) {
            text.push_str("; the network did not come back with it");
        }
        text
    }
}

/// Why it ended. Its own words come before how it ended, because they say more. When it was killed there are none, and
/// what it did last is the best that there is.
pub fn why(own: Option<&str>, ended: &str, steps: &str) -> String {
    match own {
        Some(own) => format!("{own} ({ended})"),
        None => format!("{ended}, after: {}", last(steps).unwrap_or("nothing that it did")),
    }
}

/// The program's own words about its end, as one line that is not too long. None when it left none.
pub fn own_words(from: impl Read) -> io::Result<Option<String>> {
    let mut raw = Vec::new();
    from.take(READ).read_to_end(&mut raw)?;
    let mut words = String::from_utf8_lossy(&raw).trim().replace('\n', "; ").replace(char::is_control, " ");
    words.truncate(words.floor_char_boundary(MOST));
    Ok(Some(words).filter(|words| !words.is_empty()))
}

/// The last thing that was done, for when nothing else says why it ended.
pub fn last(steps: &str) -> Option<&str> {
    steps.lines().filter_map(step).next_back()
}

fn step(line: &str) -> Option<&str> {
    let (time, what) = line.trim_start().split_once(" ms ")?;
    time.parse::<u64>().ok().map(|_| what)
}

#[cfg(test)]
mod tests {
    use super::*;

    const STEPS: &str = "   702 ms the worker is told of 3 machines\n   \
        812 ms the storage server is started\n   \
        850 ms the network is there\n  \
        1034 ms machine web-1 goes on\n  \
        1040 ms machine web-2 does NOT go on: its monitor ended: exit status: 1\n  \
        1041 ms machine web-3 goes on when\n  \
        1050 ms machine db goes on\n  \
        1100 ms 12 processors run\n";

    #[test]
    fn each_machine_is_told_from_the_others() {
        let went = Went::read(STEPS);
        assert_eq!(went.machines, ["web-1", "db"]);
        assert_eq!(went.refused.len(), 1);
        assert_eq!(went.refused["web-2"], "its monitor ended: exit status: 1");
        assert_eq!(went.network, Some(true));
        assert_eq!(
            went.text(),
            "it went on in a second Linux with 2 of 3 machines; web-2 did not go on: its monitor ended: exit status: 1"
        );
        assert_eq!(last(STEPS), Some("12 processors run"));
    }

    #[test]
    fn the_newest_word_about_a_machine_counts() {
        let steps = "  1030 ms machine web-1 runs, and waits for its disks: boot, data\n  \
            1031 ms machine web-2 runs, and waits for its disks: boot\n  \
            1032 ms machine web-3 runs, and waits for its disks: boot\n  \
            1033 ms machine db is back, and stands still as it did\n  \
            1040 ms machine web-2 goes on\n  \
            1041 ms machine web-3 does NOT go on: it ran again, and was ended: it is another server's\n  \
            2030 ms machine web-1 still waits for its disks after 1000 ms, and nothing here waits with it: data\n  \
            2031 ms the network is there\n";
        let mut went = Went::read(steps);
        assert_eq!(went.machines, ["web-1", "db", "web-2"]);
        assert_eq!(went.refused["web-3"], "it ran again, and was ended: it is another server's");
        assert_eq!(went.waits.iter().collect::<Vec<_>>(), [(&"web-1".to_owned(), &"boot, data".to_owned())]);
        assert_eq!(
            went.text(),
            "it went on in a second Linux with 3 of 4 machines; web-3 did not go on: it ran again, and was ended: it \
             is another server's; web-1 still waited for its disks: boot, data"
        );
        let written = serde_json::to_string(&went).expect("written");
        assert_eq!(serde_json::from_str::<Went>(&written).expect("read"), went);
        went.only(vec!["db".into()]);
        assert!(went.waits.is_empty() && !serde_json::to_string(&went).expect("written").contains("waits"));
    }

    #[test]
    fn its_own_words_become_one_short_line() {
        let words = |text: &[u8]| own_words(text).expect("read");
        assert_eq!(
            words(b"no machine goes on:\tweb-1\nis \x1b[31mtorn\n"),
            Some("no machine goes on: web-1; is  [31mtorn".into())
        );
        for none in ["", " \n\n"] {
            assert_eq!(words(none.as_bytes()), None);
        }
        // A letter of two bytes lies across the end.
        let long = format!("a{}", "\u{e9}".repeat(9000));
        assert_eq!(words(long.as_bytes()), Some(format!("a{}", "\u{e9}".repeat(1999))));
        assert!(words(&[0xff; 9000]).is_some_and(|words| words.len() <= MOST));
    }

    #[test]
    fn its_own_words_come_before_how_it_ended() {
        let ended = "/next ended: exit status: 1";
        assert_eq!(why(Some("no storage server"), ended, STEPS), "no storage server (/next ended: exit status: 1)");
        assert_eq!(why(None, ended, STEPS), "/next ended: exit status: 1, after: 12 processors run");
        assert_eq!(why(None, ended, ""), "/next ended: exit status: 1, after: nothing that it did");
    }

    #[test]
    fn only_a_machine_that_runs_again_counts() {
        for none in [
            "  1034 ms machine web-1 does NOT go on: its tap is not there\n",
            "  1034 ms no machine goes on: web-1: its tap is not there\n",
            "  1034 ms machine web-1 goes on when\n",
        ] {
            assert!(Went::read(none).machines.is_empty(), "{none}");
        }
    }

    #[test]
    fn what_the_monitors_say_counts_more_than_the_steps() {
        let mut went = Went::read(STEPS);
        went.only(vec!["db".into(), "web-2".into(), "web-4".into()]);
        assert_eq!(went.machines, ["db", "web-2", "web-4"]);
        assert_eq!(
            went.refused.into_iter().collect::<Vec<_>>(),
            [("web-1".into(), "it ran again, and then it ended".into())]
        );
    }

    #[test]
    fn a_network_that_is_not_named_did_not_come_back() {
        let steps = STEPS.replace("the network is there", "/bin/raise-net failed, exit status: 1: no card");
        let went = Went::read(&steps);
        assert_eq!(went.network, Some(false));
        assert!(went.text().ends_with("; the network did not come back with it"));
        let none = "  90 ms no machine was kept and there is no list of the network: the server's own system starts\n";
        assert_eq!(Went::read(none).network, None);
        assert_eq!(Went::read(none).text(), "it went on in a second Linux");
    }

    #[test]
    fn nothing_written_down_says_nothing() {
        let went = Went::read("");
        assert_eq!(went, Went::default());
        assert_eq!(went.text(), "it went on in a second Linux");
        assert_eq!(last(""), None);
        assert_eq!(last("   7 ms the drive does not answer\nhalf a li"), Some("the drive does not answer"));
        let ended = Went { ended: Some("no machine goes on: db: it is torn".into()), ..went };
        assert_eq!(ended.text(), "nothing went on: no machine goes on: db: it is torn");
    }
}
