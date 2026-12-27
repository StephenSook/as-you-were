//! The record of a crash, in the copy that the second Linux made of the crash path's room before virtax's module loaded
//! there: the module takes the room for its own Linux and writes over it.
//!
//! The machines' time goes on over the pause by the server's time counter, which a reset would start again. So the
//! record is only for the Linux that the dying one started itself.

use crate::record::{self, Head, START};
use std::fs::File;
use std::ops::Deref;
use std::os::unix::fs::FileExt;
use std::path::Path;

const LINE: &str = "/proc/cmdline";

pub struct Room(Vec<u8>);

/// A crash kernel is told on its kernel line where the dead one's memory lies.
fn after_a_crash(line: &str) -> Result<(), String> {
    match line.split_ascii_whitespace().any(|word| word.starts_with("elfcorehdr=")) {
        true => Ok(()),
        false => Err("this Linux was not started by a crash: how long the machines stood is not known".into()),
    }
}

impl Room {
    /// `copy` has the bytes of the room from its start on.
    pub fn open(copy: &Path) -> Result<Self, String> {
        let line = std::fs::read_to_string(LINE).map_err(|error| format!("{LINE}: {error}"))?;
        after_a_crash(&line)?;
        Self::read(copy)
    }

    fn read(copy: &Path) -> Result<Self, String> {
        let file = File::open(copy).map_err(|error| format!("{}: {error}", copy.display()))?;
        let read = |size| {
            let mut bytes = vec![0; size];
            let done = file.read_exact_at(&mut bytes, START as u64);
            done.map(|()| bytes).map_err(|error| format!("{} has no whole record: {error}", copy.display()))
        };
        let size = record::size(&read(size_of::<Head>())?)?;
        let there = file.metadata().map_err(|error| format!("{}: {error}", copy.display()))?.len();
        if (START as u64).checked_add(size as u64).is_none_or(|end| end > there) {
            return Err(format!("{} ends before the record does", copy.display()));
        }
        read(size).map(Self)
    }
}

impl Deref for Room {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        &self.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::record::{Record, tests::empty};

    #[test]
    fn a_record_is_not_for_a_linux_that_came_after_a_reset() {
        after_a_crash("root=UUID=1 ro elfcorehdr=0x7f000000 raise.still=1").expect("a crash kernel");
        assert!(after_a_crash("root=UUID=1 ro crashkernel=512M").is_err_and(|why| why.contains("not started by")));
    }

    #[test]
    fn a_copy_that_was_made_too_late_is_refused() {
        let copy = std::env::temp_dir().join(format!("raise-state-room-{}", std::process::id()));
        let open = |bytes: &[u8]| {
            std::fs::write(&copy, bytes).expect("a file");
            let room = Room::read(&copy);
            std::fs::remove_file(&copy).expect("the file");
            room
        };
        let record = empty();
        // The room is larger than what lies in it.
        let mut room = [vec![7; START], record.clone(), vec![9; 5000]].concat();
        let read = open(&room).expect("a whole record");
        assert!(*read == record[..] && Record::any(&read).is_ok());
        assert!(open(&room[..START + record.len() - 1]).is_err_and(|why| why.contains("ends before")));
        assert!(open(&room[..START + 8]).is_err_and(|why| why.contains("no whole record")));
        // What virtax's module does first when it loads, before any machine is there again.
        room[START..START + 8].fill(0);
        assert!(open(&room).is_err_and(|why| why.contains("nothing in kept memory")));
    }
}
