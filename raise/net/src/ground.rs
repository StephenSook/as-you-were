//! What a network needs of a Linux that has only just begun: its kernel modules, a name in /dev, the place for the pins
//! and the kernel's settings for networks. In the small root of the second Linux nothing else brings them. In a whole
//! system they are there already or come by themselves.

use std::ffi::{CStr, CString, c_char};
use std::fs::{self, File};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::path::Path;
use std::time::{Duration, Instant};
use std::{io, thread};

/// The modules in the order in which they load, each with the words that this server has for it. `raise/net/image.sh`
/// puts them and this list into the image.
const MODULES: &str = "/modules/raise-net";
const STANDARD_INPUT: &str = "/dev/stdin";
const SETTINGS: &str = "/proc/sys/net";
/// Whether packets are led on at all. A change of it changes some settings of every device.
const FORWARDING: &str = "ipv4/ip_forward";
/// Room for connections is made in the order that the kernel wants.
const ELSEWHERE: [&str; 2] = ["nf_conntrack_max", "nf_conntrack_buckets"];
const PINS: &CStr = c"/sys/fs/bpf";
/// A driver finds its card in a thread of its own, some of them only after they have waited for it.
const CARD_COMES: Duration = Duration::from_secs(10);

pub fn prepare() -> Result<(), String> {
    load(Path::new(MODULES))?;
    standard_input()?;
    pins()
}

/// `nft -f -` opens this name. udev makes it, and there is no udev in the small root.
fn standard_input() -> Result<(), String> {
    match symlink("/proc/self/fd/0", STANDARD_INPUT) {
        Err(error) if error.kind() != io::ErrorKind::AlreadyExists => Err(format!("{STANDARD_INPUT}: {error}")),
        _ => Ok(()),
    }
}

fn load(list: &Path) -> Result<(), String> {
    let failed = |path: &Path, error: io::Error| format!("{}: {error}", path.display());
    let names = match fs::read_to_string(list) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        names => names.map_err(|error| failed(list, error))?,
    };
    for line in names.lines() {
        let (name, words) = line.split_once(' ').unwrap_or((line, ""));
        let path = list.with_file_name(name);
        let words = CString::new(words).map_err(|_| format!("{line:?} is no line of {}", list.display()))?;
        let file = File::open(&path).map_err(|error| failed(&path, error))?;
        // SAFETY: the descriptor is open, and the words end with a zero.
        if unsafe { libc::syscall(libc::SYS_finit_module, file.as_raw_fd(), words.as_ptr(), 0) } != 0 {
            let error = io::Error::last_os_error();
            if error.kind() != io::ErrorKind::AlreadyExists {
                return Err(failed(&path, error));
            }
        }
    }
    Ok(())
}

/// Packet programs and maps are pinned in a file system of the kernel's own, and virtax expects it to be there.
fn pins() -> Result<(), String> {
    let failed = |error: io::Error| format!("{}: {error}", PINS.to_string_lossy());
    // SAFETY: a structure of numbers, for which zeros are a value.
    let mut about: libc::statfs = unsafe { std::mem::zeroed() };
    // SAFETY: the path ends with a zero, and the kernel writes one such structure.
    if unsafe { libc::statfs(PINS.as_ptr(), &raw mut about) } != 0 {
        return Err(failed(io::Error::last_os_error()));
    }
    if about.f_type == libc::BPF_FS_MAGIC {
        return Ok(());
    }
    let (kind, words): (*const c_char, *const c_char) = (c"bpf".as_ptr(), c"mode=0700".as_ptr());
    // As systemd mounts it.
    let flags = libc::MS_NOSUID | libc::MS_NODEV | libc::MS_NOEXEC | libc::MS_RELATIME;
    // SAFETY: every text ends with a zero and lives through the call.
    if unsafe { libc::mount(kind, PINS.as_ptr(), kind, flags, words.cast()) } != 0 {
        return Err(failed(io::Error::last_os_error()));
    }
    Ok(())
}

/// The kernel's settings for networks that the server's owner or its system can have changed, by their place in
/// /proc/sys/net. They come back with that system, but a device takes its own from them when it is made, and a card its
/// queue when it goes up.
pub fn settings<'a>(cards: impl Iterator<Item = &'a str>) -> Result<Vec<(String, String)>, String> {
    let mut found = Vec::new();
    let mut keep = |place: String| {
        if let Ok(value) = fs::read_to_string(Path::new(SETTINGS).join(&place)) {
            found.push((place, value.trim().to_owned()));
        }
    };
    keep("core/default_qdisc".to_owned());
    keep(FORWARDING.to_owned());
    // The kernel copies what is written to "default" to each device that was not told otherwise, so that one goes first.
    let devices = ["all", "default", "lo"].into_iter().chain(cards).map(|name| format!("ipv4/conf/{name}"));
    for folder in devices.chain(["netfilter".to_owned()]) {
        let failed = |error: io::Error| format!("{SETTINGS}/{folder}: {error}");
        let mut names = Vec::new();
        for file in fs::read_dir(Path::new(SETTINGS).join(&folder)).map_err(failed)? {
            let file = file.map_err(failed)?;
            let name = file.file_name().to_string_lossy().into_owned();
            let about = file.metadata().map_err(failed)?;
            if about.is_file() && about.permissions().mode() & 0o200 != 0 && !ELSEWHERE.contains(&name.as_str()) {
                names.push(name);
            }
        }
        names.sort();
        names.iter().for_each(|name| keep(format!("{folder}/{name}")));
    }
    Ok(found)
}

/// Gives this kernel those settings that it has otherwise. What it refuses is told and no reason to stop.
pub fn set(settings: &[(String, String)]) -> Vec<String> {
    let mut refused = Vec::new();
    for (place, value) in settings {
        let path = Path::new(SETTINGS).join(place);
        let now = fs::read_to_string(&path);
        if now.is_ok_and(|now| now.trim() == value) {
            continue;
        }
        if let Err(error) = fs::write(&path, value) {
            refused.push(format!("{place}={value}: {error}"));
        }
    }
    refused
}

/// Until it is there, or the time for a card is over.
pub fn wait(there: impl FnMut() -> Result<bool, String>) -> Result<(), String> {
    wait_for(CARD_COMES, there)
}

fn wait_for(most: Duration, mut there: impl FnMut() -> Result<bool, String>) -> Result<(), String> {
    let from = Instant::now();
    while !there()? && from.elapsed() < most {
        thread::sleep(Duration::from_millis(5));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_root_without_a_list_needs_no_modules_and_a_wrong_list_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-net-{}", std::process::id()));
        fs::create_dir(&folder).expect("a folder");
        let list = folder.join("raise-net");
        assert_eq!(load(&list), Ok(()));
        fs::write(&list, "missing.ko one=1 two=2\n").expect("a list");
        let why = load(&list).expect_err("the module is not there");
        assert!(why.contains("missing.ko: No such file"), "{why}");
        fs::write(folder.join("missing.ko"), "no module").expect("a file");
        assert!(load(&list).is_err_and(|why| why.contains("missing.ko: ")));
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn what_comes_late_is_waited_for_but_not_for_ever() {
        let mut asked = 0;
        let late = || {
            asked += 1;
            Ok(asked == 3)
        };
        assert_eq!(wait(late), Ok(()));
        assert_eq!(asked, 3);
        assert_eq!(wait_for(Duration::ZERO, || Ok(false)), Ok(()));
        assert_eq!(wait(|| Err("no".to_owned())), Err("no".to_owned()));
    }
}
