//! virtax's own programs, started from the server's own drive as its units start them, before there are any units.

use std::ffi::CStr;
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom};
use std::os::fd::AsRawFd;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use tokio::process::{Child, Command};

const GROUPS: &str = "/sys/fs/cgroup/system.slice";
pub const BLOCKS: &str = "/run/virtax/storage/blocks.sock";
const LINK: &str = "/run/virtax/storage/link.sock";
pub const CONFIG: &str = "/etc/virtax/storage.toml";
/// Where the storage server keeps what outlives its Linux.
const KEPT: &str = "/keep/storage";
pub const MACHINES: &str = "/keep/machines";
pub const STORAGE_LOG: &str = "/run/raise/storage.txt";
/// How many bytes of an answer and of a program's last line go into a reason, and how many of the end of its log are read.
pub const LAST_WORDS: usize = 300;
pub const END: u64 = 16 << 10;
/// Whom the kernel ends when memory runs out: the highest number first, and most programs have 0. What a machine has in
/// its memory is gone with its monitor, so that goes last. At -1000 the whole server would go instead.
const LAST: &CStr = c"-999";
/// Machines wait for a storage server, and its unit starts another one.
const BEFORE_LAST: &CStr = c"-900";

/// Puts this program in the same place as the monitors, and with it the network's program, which it starts and waits for.
/// The first program must not have it: that one becomes the server's own, and each service would get it from there.
pub fn spare_self() {
    // ignored: a comeback that can be ended when memory runs out is better than none, and its steps have the number
    let _ = fs::write("/proc/self/oom_score_adj", LAST.to_bytes());
}

/// A program in the group of a unit. Whatever is in no group when the server's own system starts is taken along by
/// systemd; what is in a unit's group stays there when that unit starts.
struct Program<'a> {
    path: &'a str,
    words: Vec<&'a str>,
    environment: &'a [(&'a str, &'a str)],
    unit: &'a str,
    log: &'a Path,
    /// Its place in the order in which the kernel ends programs when memory runs out.
    spared: &'static CStr,
}

impl Program<'_> {
    fn start(&self) -> Result<Child, String> {
        let failed = |what: &Path, error: io::Error| format!("{}: {error}", what.display());
        let group = Path::new(GROUPS).join(self.unit);
        fs::create_dir_all(&group).map_err(|error| failed(&group, error))?;
        let into = group.join("cgroup.procs");
        let into = File::options().write(true).open(&into).map_err(|error| failed(&into, error))?;
        let log = File::create(self.log).map_err(|error| failed(self.log, error))?;
        let mut command = Command::new(self.path);
        command
            .args(&self.words)
            .env("VIRTAX_LOG", "info")
            .env("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
            .envs(self.environment.iter().copied())
            .stdin(Stdio::null())
            .stdout(log.try_clone().map_err(|error| failed(self.log, error))?)
            .stderr(log);
        let spared = self.spared;
        let ready = move || {
            let done = |result: libc::c_int| if result < 0 { Err(io::Error::last_os_error()) } else { Ok(()) };
            // SAFETY: calls that may be made between fork and exec, with values that live until they are over.
            unsafe {
                done(libc::write(into.as_raw_fd(), c"0".as_ptr().cast(), 1) as libc::c_int)?;
                done(libc::setsid())?;
                let score = libc::open(c"/proc/self/oom_score_adj".as_ptr(), libc::O_WRONLY | libc::O_CLOEXEC);
                // ignored: a machine that is ended too early when memory runs out is better than one that does not go on
                let _ = libc::write(score, spared.as_ptr().cast(), spared.count_bytes());
                // As virtax-worker.service has them.
                let all = libc::rlimit { rlim_cur: libc::RLIM_INFINITY, rlim_max: libc::RLIM_INFINITY };
                done(libc::setrlimit(libc::RLIMIT_MEMLOCK, &raw const all))?;
                let files = libc::rlimit { rlim_cur: 1 << 20, rlim_max: 1 << 20 };
                done(libc::setrlimit(libc::RLIMIT_NOFILE, &raw const files))
            }
        };
        // SAFETY: `ready` takes no memory and no lock.
        unsafe { command.pre_exec(ready) };
        command.spawn().map_err(|error| failed(Path::new(self.path), error))
    }
}

/// virtax's storage server, which serves the disks of machines from what is kept of them before its unit starts.
pub fn storage() -> Result<Child, String> {
    let folder = Path::new(BLOCKS).parent().unwrap_or(Path::new("/"));
    fs::create_dir_all(folder).map_err(|error| format!("{}: {error}", folder.display()))?;
    Program {
        path: "/usr/local/bin/virtax-worker",
        words: vec!["storage", "--config", CONFIG, "--blocks", BLOCKS, "--link", LINK],
        environment: &[("VIRTAX_KEEP_STORAGE", KEPT)],
        unit: "virtax-storage.service",
        log: Path::new(STORAGE_LOG),
        spared: BEFORE_LAST,
    }
    .start()
}

/// Whether a pool of the storage server with these settings is behind the network: a namespace of a target, or a bucket.
/// What cannot be read counts as far. To wait costs time, and a storage server without a way to its pool ends.
pub fn pool_is_far(config: &str) -> bool {
    let Ok(config) = config.parse::<toml::Table>() else { return true };
    let pools = config.get("pools").and_then(toml::Value::as_table);
    config.contains_key("target") || pools.is_none_or(|pools| pools.values().any(|pool| pool.get("file").is_none()))
}

/// The worker takes in every socket that it finds in this folder.
pub const MONITORS: &str = "/run/virtax/vmm";

/// Where the monitor of this machine listens.
pub fn socket(machine: &str) -> PathBuf {
    Path::new(MONITORS).join(format!("raised-{machine}.sock"))
}

/// Whose monitor listens at a socket with this name.
pub fn whose(socket: &Path) -> Option<&str> {
    socket.file_name()?.to_str()?.strip_prefix("raised-")?.strip_suffix(".sock")
}

pub fn monitor(socket: &Path) -> Result<Child, String> {
    if let Some(folder) = socket.parent() {
        fs::create_dir_all(folder).map_err(|error| format!("{}: {error}", folder.display()))?;
    }
    Program {
        path: "/usr/local/bin/virtax-vmm",
        words: vec!["--orders", socket.to_str().unwrap_or_default(), "--storage", BLOCKS],
        environment: &[("VIRTAX_KEEP_MACHINES", MACHINES)],
        unit: "virtax-worker.service",
        log: &socket.with_extension("log"),
        spared: LAST,
    }
    .start()
}

/// `why` with the last line that a program left in its log, which is gone when the server starts again. What a program
/// says when it panics ends with a note on how to see more, and that is not the reason.
pub fn with_last_words(why: &str, log: &Path) -> String {
    let why = brief(why, LAST_WORDS);
    let said = plain(&end_of(log, END).unwrap_or_default());
    let last = said.lines().map(str::trim).rfind(|line| !line.is_empty() && !line.starts_with("note: "));
    match last {
        Some(last) if !why.contains(last) => format!("{why}; the last line of its log: {}", brief(last, LAST_WORDS)),
        _ => why,
    }
}

/// The last `most` bytes of a file, from the beginning of a line on.
pub fn end_of(file: &Path, most: u64) -> io::Result<String> {
    let mut file = File::open(file)?;
    let from = file.metadata()?.len().saturating_sub(most);
    let mut end = Vec::new();
    file.seek(SeekFrom::Start(from))?;
    // Whoever writes it may go on doing so.
    file.take(most).read_to_end(&mut end)?;
    let end = String::from_utf8_lossy(&end).into_owned();
    Ok(match end.split_once('\n') {
        Some((_, rest)) if from > 0 => rest.to_owned(),
        _ => end,
    })
}

/// `text` as one line of at most `most` bytes, for a file that is read later or a console that others watch.
pub fn brief(text: &str, most: usize) -> String {
    let harmless = |at: char| if at.is_control() || matches!(at, '\u{2028}' | '\u{2029}') { ' ' } else { at };
    let line: String = plain(text).trim().chars().map(harmless).collect();
    if line.len() <= most {
        return line;
    }
    let end = (0..=most.saturating_sub(3)).rfind(|&end| line.is_char_boundary(end)).unwrap_or(0);
    format!("{}...", &line[..end])
}

/// Without the colours that virtax's programs write.
fn plain(text: &str) -> String {
    let mut pieces = text.split("\x1b[");
    let first = pieces.next().unwrap_or_default().to_owned();
    pieces.fold(first, |text, piece| {
        text + piece.trim_start_matches(|at: char| !at.is_ascii_alphabetic()).get(1..).unwrap_or_default()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_reason_has_the_last_line_of_the_programs_log() {
        let log = std::env::temp_dir().join(format!("raise-next-log-{}", std::process::id()));
        let with = |text: &str| {
            fs::write(&log, text).expect("a file");
            with_last_words("its monitor ended: exit status: 1", &log)
        };
        let ended = "its monitor ended: exit status: 1";
        assert_eq!(
            with("one\nError: no /dev/kvm\n\n"),
            format!("{ended}; the last line of its log: Error: no /dev/kvm")
        );
        let coloured = "\x1b[2m2026\x1b[0m \x1b[33m WARN\x1b[0m the disk is \x1b[3mfar\x1b[0m away\x1b[0m\n";
        assert_eq!(with(coloured), format!("{ended}; the last line of its log: 2026  WARN the disk is far away"));
        let panicked = "thread 'main' panicked at a.rs:1:2:\nthe page is gone\nnote: run with `RUST_BACKTRACE=1`\n";
        assert_eq!(with(panicked), format!("{ended}; the last line of its log: the page is gone"));
        assert_eq!(with(&"x".repeat(4000)).len(), format!("{ended}; the last line of its log: ").len() + LAST_WORDS);
        // Only the end is read, and a line of which the beginning is not in it is none.
        let far = format!("{}\nthe end\n", "x".repeat(2 * END as usize));
        assert_eq!(with(&far), format!("{ended}; the last line of its log: the end"));
        assert_eq!(end_of(&log, 5).expect("it"), "");
        // Nothing to add, or nothing new.
        assert_eq!(with(""), ended);
        assert_eq!(with("exit status: 1"), ended);
        fs::remove_file(&log).expect("removed");
        assert_eq!(with_last_words(ended, &log), ended);
    }

    #[test]
    fn a_reason_is_one_line_with_an_end() {
        assert_eq!(brief(" two\nlines\tand \x1b[31mred\x1b[0m\u{2028}\x07 ", 99), "two lines and red  ");
        assert_eq!(brief("abcdef", 6), "abcdef");
        assert_eq!(brief("abcdefg", 6), "abc...");
        // Two bytes each, and none is cut in the middle.
        assert_eq!(brief("\u{e4}\u{e4}\u{e4}\u{e4}", 6), "\u{e4}...");
        assert_eq!(brief(&"y".repeat(1 << 20), 600).len(), 600);
    }

    #[test]
    fn a_pool_is_near_only_when_all_of_it_is_a_file_here() {
        let near = "node = \"one\"\nlocal = \"/var/lib/virtax/storage\"\n[pools.shared]\nfile = \"/pool\"\nsize = 1\n";
        assert!(!pool_is_far(near));
        let bucket = "[pools.far]\nbucket = \"b\"\nendpoint = \"https://store\"\n";
        assert!(pool_is_far(&format!("{near}{bucket}")));
        let target = "[target]\npaths = [\"192.0.2.1:4420\"]\n";
        assert!(pool_is_far(&format!("{near}{target}")));
        // Nobody knows where these are.
        assert!(pool_is_far("") && pool_is_far("local = ") && pool_is_far("pools = 1"));
    }
}
