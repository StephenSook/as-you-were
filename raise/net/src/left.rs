//! What of the machines' connections did not come back, so that it can be said after the crash.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::net::Ipv4Addr;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::Path;
use std::{fs, io};

use crate::known::{self, Tap};

/// The server's own system finds it here too: `/run` goes on into it, and a new start of the server begins without it.
pub const FILE: &str = "/run/raise/net-left-out.txt";
/// The reason for a machine that nobody brings back.
const AWAY: &str = "the machine does not go on";
/// The reason for one that came after the last list. It may go on, but nothing says so here.
const UNNAMED: &str = "the machine is not in the list";

/// Entries that are missing now, with the first reason for each machine. A reason is only of what kind it is: the lines are
/// kept, and neither who called nor a place in memory belongs in them.
#[derive(Debug, Default)]
pub struct LeftOut {
    /// Machines that do not go on as far as is known, and why it is thought so. What was theirs would only keep their far
    /// ends waiting.
    away: HashMap<Ipv4Addr, &'static str>,
    of: BTreeMap<Ipv4Addr, (usize, &'static str)>,
}

/// The taps of the machines that go on. Without a word about it, all of them do.
pub type Back<'a> = Option<&'a [&'a str]>;

/// What the words after the list mean.
pub fn back<'a>(words: &'a [&'a str]) -> Back<'a> {
    match words {
        [] => None,
        ["--none"] => Some(&[]),
        taps => Some(taps),
    }
}

impl LeftOut {
    /// `unnamed` are machines of this server whose taps nobody can name, so none of them is among those that go on. Another
    /// machine that gets the address later must not get their packets.
    pub fn new(taps: &[Tap], unnamed: &BTreeSet<Ipv4Addr>, back: Back) -> Self {
        let Some(back) = back else { return Self::default() };
        // A machine can have had two taps for a moment.
        let goes_on = taps.iter().filter(|tap| back.contains(&tap.name.as_str()));
        let goes_on: HashSet<Ipv4Addr> = goes_on.map(|tap| tap.address).collect();
        let all = taps.iter().map(|tap| (tap.address, AWAY)).chain(unnamed.iter().map(|machine| (*machine, UNNAMED)));
        Self { away: all.filter(|(machine, _)| !goes_on.contains(machine)).collect(), of: BTreeMap::new() }
    }

    /// Whether this machine does not go on. Then one more entry of it is left out.
    pub fn is_away(&mut self, machine: Ipv4Addr) -> bool {
        let away = self.away.get(&machine).copied();
        if let Some(why) = away {
            self.add(machine, why);
        }
        away.is_some()
    }

    pub fn add(&mut self, machine: Ipv4Addr, why: &'static str) {
        self.of.entry(machine).or_insert((0, why)).0 += 1;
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
            fs::DirBuilder::new().recursive(true).mode(0o700).create(folder)?;
        }
        let mut to = fs::File::options().create(true).append(true).mode(known::OWNERS).open(file)?;
        // One that was there already keeps its mode.
        to.set_permissions(fs::Permissions::from_mode(known::OWNERS))?;
        io::Write::write_all(&mut to, (lines.join("\n") + "\n").as_bytes())
    };
    write().map_err(|error| format!("{}: {error}", file.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn whoever_does_not_go_on_is_away() {
        let addresses = [Ipv4Addr::new(10, 64, 0, 2), Ipv4Addr::new(10, 64, 0, 3)];
        let taps = ["one", "two"].into_iter().zip(addresses);
        let taps: Vec<Tap> = taps.map(|(name, address)| Tap { name: name.to_owned(), address, device: 7 }).collect();
        for (words, away) in [
            (&[][..], [false, false]),
            (&["one"][..], [false, true]),
            (&["one", "two"][..], [false, false]),
            (&["--none"][..], [true, true]),
        ] {
            let unnamed = Ipv4Addr::new(10, 64, 0, 4);
            let mut left_out = LeftOut::new(&taps, &BTreeSet::from([unnamed]), back(words));
            assert_eq!(addresses.map(|machine| left_out.is_away(machine)), away, "{words:?}");
            assert_eq!(left_out.is_away(unnamed), !words.is_empty(), "{words:?}");
            let last = left_out.lines(&taps, []).pop().filter(|_| !words.is_empty());
            let said =
                "machine 10.64.0.4: 1 entries of its connections did not come back: the machine is not in the list";
            assert_eq!(last.as_deref(), (!words.is_empty()).then_some(said), "{words:?}");
        }
        assert_eq!(back(&["--none"]), Some(&[][..]), "it is no tap that could be missing");
    }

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
        let mode = |path: &Path| fs::metadata(path).expect("it is there").permissions().mode() & 0o777;
        assert_eq!((mode(&folder), mode(&file)), (0o700, 0o600));
        // One that everybody could read before is the owner's alone from the next line on.
        fs::set_permissions(&file, fs::Permissions::from_mode(0o644)).expect("changed");
        say(&file, &["four".to_owned()]).expect("said");
        assert_eq!(mode(&file), 0o600);
        fs::remove_dir_all(&folder).expect("removed");
    }
}
