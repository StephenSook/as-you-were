//! Why a server started again from its disks, for the system that starts there. It is on the server's own drive, because
//! what is in /keep may be gone after a restart.

use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;

use serde::Serialize;

pub const LAST: &str = "/var/lib/virtax/raised/last.json";

/// What is there, as one line. It is about the last restart only when `boot` is the Linux that ran before this one.
#[derive(Debug, Serialize)]
pub struct Last<'a> {
    /// The boot id of the Linux that died.
    pub boot: &'a str,
    pub utc: u64,
    pub why: &'a str,
}

/// Leaves it in the system that is mounted at `real`. Whenever the server stops, the file is the old one or the new one.
pub fn leave(real: &Path, last: &Last) -> Result<(), String> {
    let path = real.join(LAST.trim_start_matches('/'));
    let write = || -> io::Result<()> {
        let folder = path.parent().unwrap_or(real);
        fs::create_dir_all(folder)?;
        let new = path.with_extension("new");
        let mut file = File::create(&new)?;
        writeln!(file, "{}", serde_json::to_string(last)?)?;
        file.sync_all()?;
        fs::rename(&new, &path)?;
        File::open(folder)?.sync_all()
    };
    write().map_err(|error| format!("{}: {error}", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_last_reason_is_the_one_that_stays() {
        let real = std::env::temp_dir().join(format!("raise-last-{}", std::process::id()));
        for why in ["an older one", "processor 2 (APIC 2) said \"no\""] {
            leave(&real, &Last { boot: "b1", utc: 5, why }).expect("written");
        }
        let folder = real.join("var/lib/virtax/raised");
        assert_eq!(
            fs::read_to_string(folder.join("last.json")).expect("a file"),
            "{\"boot\":\"b1\",\"utc\":5,\"why\":\"processor 2 (APIC 2) said \\\"no\\\"\"}\n"
        );
        assert_eq!(fs::read_dir(&folder).expect("a folder").count(), 1);
        // A drive that takes nothing is an error with its name.
        fs::remove_dir_all(&folder).expect("removed");
        fs::write(&folder, "").expect("a file in its place");
        let why = leave(&real, &Last { boot: "b1", utc: 5, why: "" }).expect_err("no folder");
        assert!(why.contains("last.json: "), "{why}");
        fs::remove_dir_all(real).expect("removed");
    }
}
