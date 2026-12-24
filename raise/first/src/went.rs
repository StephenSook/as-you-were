//! How it went on after the checks, read from the steps that the program that goes on with the machines wrote down. What
//! the checks found stands in another file, and is written before anything goes on.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

/// About the newest crash alone.
pub const FILE: &str = "/keep/raise/went.json";
/// What the steps say when the network is back, and when there was none to bring back.
pub const NETWORK: &str = "the network is there";
pub const NO_NETWORK: &str = "there is no list of the network";

#[derive(Debug, Default, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Went {
    /// The boot id of the Linux that died.
    pub boot: String,
    /// Why the server starts again after all. None when its own system started in the second Linux.
    pub ended: Option<String>,
    /// The machines that go on, and why others do not.
    pub machines: Vec<String>,
    pub refused: BTreeMap<String, String>,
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
                match why.strip_prefix("does NOT go on: ") {
                    Some(why) => {
                        went.refused.insert(name.into(), why.into());
                    }
                    None if why == "goes on" => went.machines.push(name.into()),
                    None => {}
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
        if self.network == Some(false) {
            text.push_str("; the network did not come back with it");
        }
        text
    }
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
