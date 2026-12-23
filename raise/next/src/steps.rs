//! What was done when, one line for each step, with the time since the crash. The file outlives this program, so where a
//! comeback spent its time or stopped can be read later.

use raise_first::still::{self, Stopped};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::Path;
use std::sync::Mutex;

pub const FILE: &str = "/run/raise/steps.txt";

/// The processor's time counter runs on from one Linux into the next, and the crash path wrote down where it stood.
pub struct Steps {
    crashed: u64,
    khz: u64,
    file: Mutex<File>,
}

/// The processor's time counter.
fn counter() -> u64 {
    // SAFETY: every x86-64 processor has it, and no Linux that starts this program forbids it.
    unsafe { core::arch::x86_64::_rdtsc() }
}

fn line(crashed: u64, khz: u64, now: u64, what: &str) -> String {
    format!("{:>6} ms {what}\n", now.saturating_sub(crashed) / khz.max(1))
}

impl Steps {
    /// `room` is the copy of the crash path's room, and `number` the one of the answers in it that count.
    pub fn begin(room: &Path, number: u64, file: &Path) -> Result<Self, String> {
        let failed = |path: &Path, error: std::io::Error| format!("{}: {error}", path.display());
        let mut raw = vec![0; still::ROOM];
        File::open(room).and_then(|mut room| room.read_exact(&mut raw)).map_err(|error| failed(room, error))?;
        let Stopped { asked, khz, .. } = still::judge(&raw, number)?;
        if let Some(folder) = file.parent() {
            fs::create_dir_all(folder).map_err(|error| failed(folder, error))?;
        }
        let file = File::options().create(true).append(true).open(file).map_err(|error| failed(file, error))?;
        Ok(Self { crashed: asked, khz: khz.into(), file: Mutex::new(file) })
    }

    pub fn done(&self, what: &str) {
        let line = line(self.crashed, self.khz, counter(), what);
        print!("raise-next: {line}");
        if let Ok(mut file) = self.file.lock() {
            // ignored: the machines go on all the same when it cannot be written
            let _ = file.write_all(line.as_bytes());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_step_has_the_time_since_the_crash() {
        assert_eq!(line(1_000_000, 2_000, 5_001_999, "the drive is there"), "  2000 ms the drive is there\n");
        // A counter that stands before the crash, or no speed, is a wrong time and no end of the program.
        assert_eq!(line(5, 0, 1, "x"), "     0 ms x\n");
    }

    #[test]
    fn a_room_that_says_nothing_of_the_stop_gives_no_time() {
        let room = std::env::temp_dir().join(format!("raise-next-room-{}", std::process::id()));
        fs::write(&room, vec![0; still::ROOM]).expect("a file");
        let why = Steps::begin(&room, 1, &room.with_extension("steps")).err().expect("nothing is in there");
        assert!(why.contains("which processors stopped"), "{why}");
        fs::remove_file(&room).expect("the file");
        assert!(Steps::begin(&room, 1, &room).is_err_and(|why| why.contains("raise-next-room")));
    }
}
