//! What was done when, one line for each step, with the time since the crash. The file outlives this program, so where a
//! comeback spent its time or stopped can be read later. On a server without virtax's module nobody wrote down when it
//! crashed, and the time is the one since the second Linux began.

use crate::programs::brief;
use raise_first::consoles;
use raise_first::still::{self, Stopped};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::Path;
use std::sync::Mutex;

pub const FILE: &str = "/run/raise/steps.txt";
/// How many bytes one step may have.
const MOST: usize = 4000;

enum Since {
    /// The processor's time counter runs on from one Linux into the next, and the crash path wrote down where it stood.
    Crash {
        counter: u64,
        khz: u64,
    },
    Start,
}

pub struct Steps {
    since: Since,
    file: Mutex<File>,
}

/// The processor's time counter.
fn counter() -> u64 {
    // SAFETY: every x86-64 processor has it, and no Linux that starts this program forbids it.
    unsafe { core::arch::x86_64::_rdtsc() }
}

fn since(crashed: u64, khz: u64, now: u64) -> u64 {
    now.saturating_sub(crashed) / khz.max(1)
}

/// The time since this Linux began.
fn up() -> u64 {
    let mut now = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // SAFETY: it writes one time to where it may.
    unsafe { libc::clock_gettime(libc::CLOCK_BOOTTIME, &raw mut now) };
    now.tv_sec as u64 * 1000 + now.tv_nsec as u64 / 1_000_000
}

fn open(file: &Path) -> Result<Mutex<File>, String> {
    let failed = |path: &Path, error: std::io::Error| format!("{}: {error}", path.display());
    if let Some(folder) = file.parent() {
        fs::create_dir_all(folder).map_err(|error| failed(folder, error))?;
    }
    File::options().create(true).append(true).open(file).map(Mutex::new).map_err(|error| failed(file, error))
}

impl Steps {
    /// `room` is the copy of the crash path's room, and `number` the one of the answers in it that count.
    pub fn begin(room: &Path, number: u64, file: &Path) -> Result<Self, String> {
        let failed = |path: &Path, error: std::io::Error| format!("{}: {error}", path.display());
        let mut raw = vec![0; still::ROOM];
        File::open(room).and_then(|mut room| room.read_exact(&mut raw)).map_err(|error| failed(room, error))?;
        let Stopped { asked, khz, .. } = still::judge(&raw, number)?;
        Ok(Self { since: Since::Crash { counter: asked, khz: khz.into() }, file: open(file)? })
    }

    /// For a server without virtax's module.
    pub fn since_start(file: &Path) -> Result<Self, String> {
        let steps = Self { since: Since::Start, file: open(file)? };
        steps.done("this is the time since the second Linux began, which is later than the crash");
        Ok(steps)
    }

    pub fn done(&self, what: &str) {
        let time = match self.since {
            Since::Crash { counter: crashed, khz } => since(crashed, khz, counter()),
            Since::Start => up(),
        };
        let line = format!("{time:>6} ms {}", brief(what, MOST));
        consoles::say(&format!("raise-next: {line}"));
        if let Ok(mut file) = self.file.lock() {
            // ignored: the machines go on all the same when it cannot be written
            let _ = writeln!(file, "{line}");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_step_has_the_time_since_the_crash() {
        assert_eq!(since(1_000_000, 2_000, 5_001_999), 2000);
        // A counter that stands before the crash, or no speed, is a wrong time and no end of the program.
        assert_eq!(since(5, 0, 1), 0);
    }

    #[test]
    fn without_the_time_of_the_crash_a_step_says_so() {
        let file = std::env::temp_dir().join(format!("raise-next-since-{}", std::process::id()));
        let before = up();
        // A step is one line, whatever a program said.
        Steps::since_start(&file).expect("a file").done("the drive\nis there");
        let text = fs::read_to_string(&file).expect("the file");
        let (first, second) = text.trim_end().split_once('\n').expect("two lines");
        assert!(first.ends_with("ms this is the time since the second Linux began, which is later than the crash"));
        let time = second.trim_start().strip_suffix(" ms the drive is there").expect("the step");
        assert!((before..=up()).contains(&time.parse().expect("a number")), "{text}");
        fs::remove_file(&file).expect("removed");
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
