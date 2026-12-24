//! virtax's own programs, started from the server's own drive as its units start them, before there are any units.

use std::ffi::CStr;
use std::fs::{self, File};
use std::io;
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
/// How much of a program's last line goes into a reason.
const LAST_WORDS: usize = 300;
/// Whom the kernel ends when memory runs out: the highest number first, and most programs have 0. What a machine has in
/// its memory is gone with its monitor, so that goes last. At -1000 the whole server would go instead.
const LAST: &CStr = c"-999";
/// Machines wait for a storage server, and its unit starts another one.
const BEFORE_LAST: &CStr = c"-900";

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

/// Where the monitor of this machine listens. The worker takes in every socket that it finds in this folder.
pub fn socket(machine: &str) -> PathBuf {
    Path::new("/run/virtax/vmm").join(format!("raised-{machine}.sock"))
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
pub fn with_last_words(why: String, log: &Path) -> String {
    let said = fs::read(log).unwrap_or_default();
    let said = plain(&String::from_utf8_lossy(&said));
    let last = said.lines().map(str::trim).rfind(|line| !line.is_empty() && !line.starts_with("note: "));
    match last {
        Some(last) if !why.contains(last) => {
            let last: String = last.chars().take(LAST_WORDS).collect();
            format!("{why}; the last line of its log: {last}")
        }
        _ => why,
    }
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
            with_last_words("its monitor ended: exit status: 1".into(), &log)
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
        // Nothing to add, or nothing new.
        assert_eq!(with(""), ended);
        assert_eq!(with("exit status: 1"), ended);
        fs::remove_file(&log).expect("removed");
        assert_eq!(with_last_words(ended.into(), &log), ended);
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
