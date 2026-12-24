//! The owner numbers that were given out for each machine, written down.
//!
//! A gate of whose machine nothing is written down has a life only when its
//! owner number is new: never used for that machine before
//! ([`super::Gate::owner_is_new`]). Whoever gives the numbers out is the one
//! who can say so, and has to keep to one rule:
//!
//! **A number is written down, in a file that is synced with its folder,
//! BEFORE it is said to be new; and a number that is not above the last one
//! written down for the machine is never new.**
//!
//! Without the first half a crash between the word and the writing lets the
//! same number be said to be new twice. Without the second a giver that says
//! the same thing at every start, as a setting in a unit file does, says
//! "new" again after the server was started anew and what was kept of the
//! machine is gone: the first life of that number a second time, and an old
//! word for one of its instants fits the new gate.
//!
//! This is the giver for a monitor that is told its owner number by the
//! setting [`super::STRICT_OWNER`]: one small file for each machine in a
//! folder that the setting [`OWNERS`] names. The real giver is the cluster's
//! record, which is not built; it has to keep to the same rule, and says its
//! word with `Gate.Close`.
//!
//! What this cannot see: a folder that was put back from an older copy, as
//! with an old disk image. Then a number can be given out a second time.

use std::io::Write;
use std::path::{Path, PathBuf};

/// The setting that names the folder in which the owner numbers given out
/// are written down, for a monitor whose setting [`super::STRICT_OWNER`] says
/// that its number is new. To be removed with that setting.
pub const OWNERS: &str = "VIRTAX_STRICT_OWNERS";

/// Why an owner number is not taken as new.
#[derive(Debug, thiserror::Error)]
pub enum NotNew {
    #[error(
        "{last} is written down as given out for the machine before: {owner} is not above it, and is not new"
    )]
    Used { owner: u64, last: u64 },
    #[error("what was given out for the machine cannot be read or written down in {0}: {1}")]
    Unwritten(PathBuf, std::io::Error),
    #[error("{0} says something that is no owner number: {1:?}")]
    Unreadable(PathBuf, String),
}

/// The folder in which the numbers given out are written down.
#[derive(Debug, Clone)]
pub struct Given(PathBuf);

impl Given {
    pub fn written_in(folder: &Path) -> Self {
        Self(folder.to_owned())
    }

    /// The last owner number written down for `machine`; 0 when there is
    /// none.
    pub fn last(&self, machine: &str) -> Result<u64, NotNew> {
        let file = self.file(machine);
        match std::fs::read_to_string(&file) {
            Ok(said) => match said.trim().parse::<u64>() {
                Ok(last) if last > 0 => Ok(last),
                _ => Err(NotNew::Unreadable(file, said)),
            },
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(0),
            Err(error) => Err(NotNew::Unwritten(file, error)),
        }
    }

    /// Takes `owner` as a new number for `machine`: it is above the last one
    /// written down, and it is written down, the file and its folder synced,
    /// before this answers. A number that is not above the last one is
    /// refused, also the last one itself: it was given out before.
    pub fn take_as_new(&self, machine: &str, owner: u64) -> Result<(), NotNew> {
        let last = self.last(machine)?;
        if owner <= last {
            return Err(NotNew::Used { owner, last });
        }
        let file = self.file(machine);
        let unwritten = |error| NotNew::Unwritten(file.clone(), error);
        std::fs::create_dir_all(&self.0).map_err(unwritten)?;
        // Written beside and renamed over: who reads the file finds the number before or the new one,
        // never a part of one.
        let beside = self
            .0
            .join(format!(".{}.{}", name(machine), std::process::id()));
        let written = (|| {
            let mut new = std::fs::File::create(&beside)?;
            writeln!(new, "{owner}")?;
            new.sync_all()?;
            std::fs::rename(&beside, &file)?;
            std::fs::File::open(&self.0)?.sync_all()
        })();
        written.map_err(unwritten)
    }

    fn file(&self, machine: &str) -> PathBuf {
        self.0.join(name(machine))
    }
}

/// A machine's id as the name of its file: nothing of it leaves the folder.
fn name(machine: &str) -> String {
    let kept = |letter: char| letter.is_ascii_alphanumeric() || letter == '_' || letter == '-';
    let name: String = machine
        .chars()
        .map(|letter| if kept(letter) { letter } else { '_' })
        .collect();
    format!("{name}.owner")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hold::{Gate, NoLife, Written};

    /// What `orders.rs` does when a monitor whose setting says "new" is
    /// given a machine.
    fn gate_for(given: &Given, machine: &str, owner: u64) -> std::sync::Arc<Gate> {
        let gate = Gate::closed(owner);
        gate.given_a_machine(machine);
        match given.take_as_new(machine, owner) {
            Ok(()) => gate.owner_is_new(),
            Err(NotNew::Used { last, .. }) => gate.owner_is_not_new(last),
            Err(other) => panic!("{other}"),
        }
        gate
    }

    /// Kept memory that is fresh, as after the kept folder was emptied.
    fn fresh() -> Option<Written> {
        Some(Written {
            life: 0,
            write: Box::new(|_| {}),
        })
    }

    #[test]
    fn a_number_is_new_once_and_never_when_it_is_not_above_the_last_one_written() {
        let folder = tempfile::tempdir().expect("a folder");
        let given = Given::written_in(&folder.path().join("owners"));
        assert_eq!(given.last("mch_1").expect("read"), 0);

        given.take_as_new("mch_1", 3).expect("the first number");
        assert_eq!(
            given.last("mch_1").expect("read"),
            3,
            "written before it is said"
        );
        for owner in [3, 2, 1] {
            let again = given.take_as_new("mch_1", owner).expect_err("not new");
            assert!(
                matches!(again, NotNew::Used { owner: asked, last: 3 } if asked == owner),
                "{again}"
            );
        }
        assert_eq!(
            given.last("mch_1").expect("read"),
            3,
            "and nothing is written"
        );
        given.take_as_new("mch_1", 4).expect("a higher one");
        // Another machine has numbers of its own.
        given.take_as_new("mch_2", 1).expect("its first");
        assert_eq!(
            (
                given.last("mch_1").expect("read"),
                given.last("mch_2").expect("read")
            ),
            (4, 1)
        );
    }

    /// The setting in a unit file says "new" at every start. The server is
    /// started again, what was kept of the machine is gone, and the same
    /// setting comes with a fresh keep: under the same number the gate has no
    /// life, by name. A higher number has one.
    #[test]
    fn the_same_setting_after_the_kept_folder_was_emptied_gives_no_life() {
        let folder = tempfile::tempdir().expect("a folder");
        let owners = folder.path().join("owners");

        // The first start: `1:new`, nothing kept yet.
        let first = gate_for(&Given::written_in(&owners), "mch_1", 1);
        first.before_a_machine(fresh());
        assert_eq!(first.begin_life(), Ok(1));
        drop(first);

        // Started again with the same setting. The folder of the numbers is read anew, as a new process
        // does; kept memory is fresh.
        let again = gate_for(&Given::written_in(&owners), "mch_1", 1);
        again.before_a_machine(fresh());
        let not_new = NoLife::NotNew { owner: 1, last: 1 };
        assert_eq!(again.begin_life(), Err(not_new.clone()));
        assert_eq!(again.no_life(), Some(not_new));
        assert_eq!(again.life(), 0);
        let lane = again.lane("eth0", 0).expect("a lane");
        assert_eq!(lane.number(), None, "it takes no frame");

        // With a setting that names a higher number.
        let higher = gate_for(&Given::written_in(&owners), "mch_1", 2);
        higher.before_a_machine(fresh());
        assert_eq!(higher.begin_life(), Ok(1));
    }

    #[test]
    fn a_record_that_is_no_number_is_not_read_as_none() {
        let folder = tempfile::tempdir().expect("a folder");
        let given = Given::written_in(folder.path());
        given.take_as_new("mch_1", 5).expect("written");
        std::fs::write(folder.path().join("mch_1.owner"), "five\n").expect("spoiled");
        assert!(matches!(given.last("mch_1"), Err(NotNew::Unreadable(..))));
        assert!(
            matches!(given.take_as_new("mch_1", 9), Err(NotNew::Unreadable(..))),
            "a number is not taken as new over a record that cannot be read"
        );
    }

    #[test]
    fn a_machine_s_id_names_a_file_of_the_folder_and_nothing_outside_it() {
        assert_eq!(name("mch_01b7"), "mch_01b7.owner");
        assert_eq!(name("../../etc/x"), "______etc_x.owner");
    }
}
