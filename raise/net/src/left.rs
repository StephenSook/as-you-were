//! What of the machines' connections did not come back, so that it can be said after the crash.

use std::collections::{BTreeMap, HashSet};
use std::net::Ipv4Addr;
use std::path::Path;
use std::{fs, io};

use crate::known::Tap;

/// The server's own system finds it here too: `/run` goes on into it, and a new start of the server begins without it.
pub const FILE: &str = "/run/raise/net-left-out.txt";
/// The reason for a machine that nobody brings back.
const AWAY: &str = "the machine does not go on";

/// Entries that are missing now, with the first reason for each machine.
#[derive(Debug, Default)]
pub struct LeftOut {
    /// Machines of the list that do not go on. What was theirs would only keep their far ends waiting.
    away: HashSet<Ipv4Addr>,
    of: BTreeMap<Ipv4Addr, (usize, String)>,
}

impl LeftOut {
    /// `back` are the taps of the machines that go on. Without one nobody said which do, and then all of them count.
    pub fn new(taps: &[Tap], back: &[&str]) -> Self {
        let away = taps.iter().filter(|tap| !back.is_empty() && !back.contains(&tap.name.as_str()));
        Self { away: away.map(|tap| tap.address).collect(), of: BTreeMap::new() }
    }

    /// Whether this machine does not go on. Then one more entry of it is left out.
    pub fn is_away(&mut self, machine: Ipv4Addr) -> bool {
        let away = self.away.contains(&machine);
        if away {
            self.add(machine, AWAY);
        }
        away
    }

    pub fn add(&mut self, machine: Ipv4Addr, why: &str) {
        self.of.entry(machine).or_insert_with(|| (0, why.to_owned())).0 += 1;
    }

    /// One line for each machine that has lost something. `whole` are reasons for which nobody knows what is missing.
    pub fn lines(&self, taps: &[Tap], whole: impl IntoIterator<Item = String>) -> Vec<String> {
        let of = self.of.iter().map(|(machine, (entries, why))| {
            let tap = taps.iter().find(|tap| tap.address == *machine);
            let tap = tap.map_or_else(String::new, |tap| format!(" ({})", tap.name));
            format!("machine {machine}{tap}: {entries} entries of its connections did not come back: {why}")
        });
        of.chain(whole.into_iter().map(|why| format!("connections of any machine can be missing: {why}"))).collect()
    }
}

/// What was said since this server started. Nothing to say and no crash are the same.
pub fn said(file: &Path) -> Result<Vec<String>, String> {
    match fs::read_to_string(file) {
        Ok(text) => Ok(text.lines().map(str::to_owned).collect()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Vec::new()),
        Err(error) => Err(format!("{}: {error}", file.display())),
    }
}

/// Says it, after what was said before.
pub fn say(file: &Path, lines: &[String]) -> Result<(), String> {
    if lines.is_empty() {
        return Ok(());
    }
    let write = || {
        if let Some(folder) = file.parent() {
            fs::create_dir_all(folder)?;
        }
        let mut to = fs::File::options().create(true).append(true).open(file)?;
        io::Write::write_all(&mut to, (lines.join("\n") + "\n").as_bytes())
    };
    write().map_err(|error| format!("{}: {error}", file.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_was_said_is_there_for_whoever_asks_later() {
        let folder = std::env::temp_dir().join(format!("raise-net-left-{}", std::process::id()));
        let file = folder.join("said.txt");
        assert_eq!(said(&file), Ok(Vec::new()));
        say(&file, &[]).expect("nothing");
        assert!(!file.exists(), "nothing to say leaves nothing");
        say(&file, &["one".to_owned(), "two".to_owned()]).expect("said");
        say(&file, &["three".to_owned()]).expect("said");
        assert_eq!(said(&file), Ok(vec!["one".to_owned(), "two".to_owned(), "three".to_owned()]));
        assert!(said(&folder).is_err(), "a folder is no text");
        fs::remove_dir_all(&folder).expect("removed");
    }
}
