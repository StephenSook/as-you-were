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
/// Milliseconds between two questions for a hardware address, how many there are before the packets for it are given up,
/// and how many bytes of them wait. All machines have one router, and the oldest packets go when there is no room. But
/// each address has this room, and a machine can send to many that do not answer. The kernel's own are 1000, 3 and 212992.
///
/// Only with the kept address of vx-ing, see results/metal/shut-way: the first answers leave earlier so, before udev looks at
/// that device, and without the kept address the ingress node goes on sending to the one that udev takes away.
const ASKS: [(&str, &str); 3] = [("retrans_time_ms", "50"), ("mcast_solicit", "100"), ("unres_qlen_bytes", "1048576")];
/// What these were before, until the server's own system runs. `/run` goes on into it.
const ASKED: &str = "/run/raise/net-asked.json";
/// A driver finds its card in a thread of its own, some of them only after they have waited for it.
const CARD_COMES: Duration = Duration::from_secs(10);

/// Says how many microseconds each module took. On a server with real cards that is most of the time until the network is
/// there, and the driver of a card is nearly all of it.
pub fn prepare() -> Result<Vec<(String, u128)>, String> {
    let took = load(Path::new(MODULES))?;
    standard_input()?;
    pins()?;
    Ok(took)
}

/// `nft -f -` opens this name. udev makes it, and there is no udev in the small root.
fn standard_input() -> Result<(), String> {
    match symlink("/proc/self/fd/0", STANDARD_INPUT) {
        Err(error) if error.kind() != io::ErrorKind::AlreadyExists => Err(format!("{STANDARD_INPUT}: {error}")),
        _ => Ok(()),
    }
}

fn load(list: &Path) -> Result<Vec<(String, u128)>, String> {
    let failed = |path: &Path, error: io::Error| format!("{}: {error}", path.display());
    let names = match fs::read_to_string(list) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        names => names.map_err(|error| failed(list, error))?,
    };
    let mut took = Vec::new();
    for line in names.lines() {
        let from = Instant::now();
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
        took.push((format!("module {}", name.trim_end_matches(".ko")), from.elapsed().as_micros()));
    }
    Ok(took)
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

/// Those that are not one card's own. Before the cards have their names, the name of one can be another one's here.
pub fn of_no_card(settings: &[(String, String)]) -> Vec<(String, String)> {
    let mine = |place: &str| match place.strip_prefix("ipv4/conf/") {
        Some(device) => ["all/", "default/", "lo/"].iter().any(|all| device.starts_with(all)),
        None => true,
    };
    settings.iter().filter(|(place, _)| mine(place)).cloned().collect()
}

/// Gives this kernel those settings that it has otherwise. What it refuses is told and no reason to stop.
pub fn set(settings: &[(String, String)]) -> Vec<String> {
    set_in(Path::new(SETTINGS), settings)
}

fn set_in(root: &Path, settings: &[(String, String)]) -> Vec<String> {
    let mut refused = Vec::new();
    for (place, value) in settings {
        let path = root.join(place);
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

/// Lets these cards ask often for the hardware address of whoever they have a packet for. A switch passes nothing in the
/// first moment after a card came up, so the first question is lost, and the kernel would ask again only after a second.
/// Packets wait in Linux until the answer is there. An address from before the crash would not be better: with it they
/// do not wait, and those of that moment are lost.
///
/// Says what was refused. That costs a second at most.
pub fn ask_often<'a>(cards: impl Iterator<Item = &'a str>) -> Vec<String> {
    ask_often_in(Path::new(SETTINGS), Path::new(ASKED), cards)
}

fn ask_often_in<'a>(root: &Path, before: &Path, cards: impl Iterator<Item = &'a str>) -> Vec<String> {
    let (mut was, mut often, mut refused) = (Vec::new(), Vec::new(), Vec::new());
    for (card, (name, value)) in cards.flat_map(|card| ASKS.map(|ask| (card, ask))) {
        let place = format!("ipv4/neigh/{card}/{name}");
        match fs::read_to_string(root.join(&place)) {
            Ok(now) => {
                was.push((place.clone(), now.trim().to_owned()));
                often.push((place, value.to_owned()));
            }
            Err(error) => refused.push(format!("{place}: {error}")),
        }
    }
    // First what puts it back.
    let kept = serde_json::to_string(&was).map_err(io::Error::from).and_then(|text| fs::write(before, text));
    match kept {
        Ok(()) => refused.extend(set_in(root, &often)),
        Err(error) => refused.push(format!("{}: {error}", before.display())),
    }
    refused
}

/// For the time when the switch passes everything. Without a crash before it there is nothing to do.
pub fn ask_as_before() -> Result<Vec<String>, String> {
    ask_as_before_in(Path::new(SETTINGS), Path::new(ASKED))
}

fn ask_as_before_in(root: &Path, before: &Path) -> Result<Vec<String>, String> {
    let failed = |why: String| format!("{}: {why}", before.display());
    let text = match fs::read_to_string(before) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        text => text.map_err(|error| failed(error.to_string()))?,
    };
    let was: Vec<(String, String)> = serde_json::from_str(&text).map_err(|error| failed(error.to_string()))?;
    let refused = set_in(root, &was);
    fs::remove_file(before).map_err(|error| failed(error.to_string()))?;
    Ok(refused)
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
        assert_eq!(load(&list), Ok(vec![]));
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

    #[test]
    fn what_is_one_cards_own_is_told_apart() {
        let all = [
            "core/default_qdisc",
            "ipv4/ip_forward",
            "ipv4/conf/all/rp_filter",
            "ipv4/conf/default/rp_filter",
            "ipv4/conf/lo/rp_filter",
            "ipv4/conf/eth0/rp_filter",
            "ipv4/conf/lo1/rp_filter",
            "netfilter/nf_conntrack_max",
        ]
        .map(|place| (place.to_owned(), "1".to_owned()));
        let left = of_no_card(&all);
        assert_eq!(left, [&all[..5], &all[7..]].concat());
    }

    #[test]
    fn a_card_asks_often_until_the_server_is_whole_again() {
        let folder = std::env::temp_dir().join(format!("raise-net-asks-{}", std::process::id()));
        let of = |card: &str| folder.join("ipv4/neigh").join(card);
        for (card, wait) in [("one", "1000"), ("two", "700")] {
            fs::create_dir_all(of(card)).expect("a folder");
            fs::write(of(card).join("retrans_time_ms"), format!("{wait}\n")).expect("a setting");
            fs::write(of(card).join("mcast_solicit"), "3\n").expect("a setting");
            fs::write(of(card).join("unres_qlen_bytes"), "212992\n").expect("a setting");
        }
        let asks = |card: &str| {
            let read = |name: &str| fs::read_to_string(of(card).join(name)).expect("a setting").trim().to_owned();
            ["retrans_time_ms", "mcast_solicit", "unres_qlen_bytes"].map(read).join(" ")
        };
        let before = folder.join("before.json");
        // Nobody would put it back, so it stays as it is.
        let refused = ask_often_in(&folder, &folder.join("no/before.json"), ["one"].into_iter());
        assert!(refused.len() == 1 && refused[0].contains("before.json: No such file"), "{refused:?}");
        assert_eq!(asks("one"), "1000 3 212992");

        let refused = ask_often_in(&folder, &before, ["one", "gone", "two"].into_iter());
        assert_eq!([asks("one"), asks("two")], ["50 100 1048576"; 2]);
        assert!(
            refused.len() == ASKS.len() && refused.iter().all(|why| why.contains("ipv4/neigh/gone/")),
            "{refused:?}"
        );
        for _ in 0..2 {
            assert_eq!(ask_as_before_in(&folder, &before), Ok(vec![]));
            assert_eq!([asks("one"), asks("two")], ["1000 3 212992", "700 3 212992"]);
            assert!(!before.exists());
        }
        fs::remove_dir_all(&folder).expect("removed");
    }
}
