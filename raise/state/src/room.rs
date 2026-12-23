//! The record of a crash, in the copy that the second Linux made of the crash path's room before virtax's module loaded
//! there: the module takes the room for its own Linux and writes over it.

use crate::record::{self, Head, START};
use std::fs::File;
use std::ops::Deref;
use std::os::unix::fs::FileExt;
use std::path::Path;

pub struct Room(Vec<u8>);

impl Room {
    /// `copy` has the bytes of the room from its start on.
    pub fn open(copy: &Path) -> Result<Self, String> {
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
    fn a_copy_that_was_made_too_late_is_refused() {
        let copy = std::env::temp_dir().join(format!("raise-state-room-{}", std::process::id()));
        let open = |bytes: &[u8]| {
            std::fs::write(&copy, bytes).expect("a file");
            let room = Room::open(&copy);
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
