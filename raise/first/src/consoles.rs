//! What is said to whoever watches the server. `/dev/console` is only one console, the last one that the kernel line names.
//! Where that is the screen, nobody at the serial port would see that a second Linux woke up. So each one gets every line.

use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
use std::sync::OnceLock;
use std::thread::sleep;
use std::time::{Duration, Instant};

/// The kernel's names of the consoles that it writes to.
const ACTIVE: &str = "/sys/class/tty/console/active";
const DEVICES: &str = "/dev";
/// How long `finish` waits at most for what is still on its way.
const PATIENCE: Duration = Duration::from_millis(500);

static ALL: OnceLock<Vec<File>> = OnceLock::new();

/// From now on `say` reaches every console and waits for none. It needs /sys and /dev.
pub fn open() {
    if let Ok(active) = fs::read_to_string(ACTIVE) {
        ALL.get_or_init(|| each(&active, Path::new(DEVICES)));
    }
}

fn all() -> &'static [File] {
    ALL.get().map_or(&[], Vec::as_slice)
}

/// Says a line. Before `open`, or where that found nothing, it goes to standard output.
pub fn say(line: &str) {
    if all().is_empty() { println!("{line}") } else { tell(all(), line) }
}

/// Before this program ends or the server starts again: gives the consoles a moment for what they have not sent yet, and
/// throws the rest away, because closing one that takes nothing would wait half a minute.
pub fn finish() {
    let (consoles, begun) = (all(), Instant::now());
    while begun.elapsed() < PATIENCE && consoles.iter().any(waiting) {
        sleep(Duration::from_millis(5));
    }
    for console in consoles {
        // SAFETY: an open file, and a call that takes a number. There is nothing to do when it fails.
        unsafe { libc::tcflush(console.as_raw_fd(), libc::TCOFLUSH) };
    }
}

fn each(active: &str, devices: &Path) -> Vec<File> {
    // One that cannot be opened is passed over.
    let open = |name| {
        OpenOptions::new().write(true).custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY).open(devices.join(name)).ok()
    };
    active.split_whitespace().filter_map(open).collect()
}

/// The machines stand still while this program runs, so nothing waits here: what does not fit is lost on that console.
fn tell(consoles: &[File], line: &str) {
    for mut console in consoles {
        // ignored: there is no place to say that a console does not take it.
        let _ = console.write(format!("{line}\n").as_bytes());
    }
}

/// Whether a console has not sent everything yet.
fn waiting(console: &File) -> bool {
    let mut count: libc::c_int = 0;
    // SAFETY: an open file and a number that lives until the call is over.
    unsafe { libc::ioctl(console.as_raw_fd(), libc::TIOCOUTQ, &mut count) == 0 && count > 0 }
}

#[cfg(test)]
mod tests {
    use std::io::Read;
    use std::process::Command;

    use super::*;

    #[test]
    fn every_console_gets_the_line_and_none_is_waited_for() -> Result<(), Box<dyn std::error::Error>> {
        let folder = std::env::temp_dir().join(format!("consoles-{}", std::process::id()));
        fs::create_dir_all(&folder)?;
        for name in ["ttyS1", "full"] {
            assert!(Command::new("mkfifo").arg(folder.join(name)).status()?.success());
        }
        let read = |name: &str| OpenOptions::new().read(true).custom_flags(libc::O_NONBLOCK).open(folder.join(name));
        let (mut serial, _full) = (read("ttyS1")?, read("full")?);
        fs::write(folder.join("tty0"), "")?;

        let consoles = each("ttyS1 gone full tty0\n", &folder);
        assert_eq!(consoles.len(), 3);
        while (&consoles[1]).write(&[0; 4096]).is_ok() {}
        let begun = Instant::now();
        tell(&consoles, "Linux version 7");
        assert!(begun.elapsed() < Duration::from_secs(1));
        let mut got = [0; 64];
        let size = serial.read(&mut got)?;
        assert_eq!(&got[..size], b"Linux version 7\n");
        assert_eq!(fs::read(folder.join("tty0"))?, b"Linux version 7\n");
        fs::remove_dir_all(&folder)?;
        Ok(())
    }
}
