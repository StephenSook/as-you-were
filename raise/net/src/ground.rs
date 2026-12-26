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
/// What the cards had before the crash, until it is put back in the server's own system. `/run` goes on into it.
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
///
/// `last` are those of the list before. What `ask_as_before` could not put back is taken from there and not from the
/// kernel, where it is still `ask_often`'s and not the owner's. If it is not there either, it is left out.
pub fn settings<'a>(
    last: &[(String, String)],
    cards: impl Iterator<Item = &'a str> + Clone,
) -> Result<Vec<(String, String)>, String> {
    settings_in(Path::new(SETTINGS), Path::new(ASKED), last, cards)
}

fn settings_in<'a>(
    root: &Path,
    before: &Path,
    last: &[(String, String)],
    cards: impl Iterator<Item = &'a str> + Clone,
) -> Result<Vec<(String, String)>, String> {
    let mut found = Vec::new();
    let mut keep = |place: String| {
        if let Ok(value) = fs::read_to_string(root.join(&place)) {
            found.push((place, value.trim().to_owned()));
        }
    };
    keep("core/default_qdisc".to_owned());
    keep(FORWARDING.to_owned());
    // The kernel copies what is written to "default" to each device that was not told otherwise, so that one goes first.
    let devices = ["all", "default", "lo"].into_iter().chain(cards.clone()).map(|name| format!("ipv4/conf/{name}"));
    for folder in devices.chain(["netfilter".to_owned()]) {
        let failed = |error: io::Error| format!("{}/{folder}: {error}", root.display());
        let mut names = Vec::new();
        for file in fs::read_dir(root.join(&folder)).map_err(failed)? {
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
    // Of a card's settings for its neighbours those that `ask_often` changes.
    let left = not_put_back(before);
    found.extend(asked(cards).filter_map(|(place, _)| {
        // When nobody can read what is left, it can be each of them.
        if left.as_ref().is_ok_and(|left| left.iter().all(|(other, _)| *other != place)) {
            let value = fs::read_to_string(root.join(&place)).ok()?;
            Some((place, value.trim().to_owned()))
        } else {
            last.iter().find(|(known, _)| *known == place).cloned()
        }
    }));
    Ok(found)
}

/// The places of `ASKS` for each of these cards, with the values for a card that asks often.
fn asked<'a>(cards: impl Iterator<Item = &'a str>) -> impl Iterator<Item = (String, &'static str)> {
    cards.flat_map(|card| ASKS.map(|(name, often)| (format!("ipv4/neigh/{card}/{name}"), often)))
}

/// Those that are not one card's own. Before the cards have their names, the name of one can be another one's here.
pub fn of_no_card(settings: &[(String, String)]) -> Vec<(String, String)> {
    let mine = |place: &str| match ["ipv4/conf/", "ipv4/neigh/"].iter().find_map(|all| place.strip_prefix(all)) {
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
/// What a card had before the crash is in `known`, and it gets that back later. A list by an older program does not have
/// it. Then the card gets back what this kernel gave it.
///
/// Says what was refused. That costs a second at most.
pub fn ask_often<'a>(known: &[(String, String)], cards: impl Iterator<Item = &'a str>) -> Vec<String> {
    ask_often_in(Path::new(SETTINGS), Path::new(ASKED), known, cards)
}

fn ask_often_in<'a>(
    root: &Path,
    before: &Path,
    known: &[(String, String)],
    cards: impl Iterator<Item = &'a str>,
) -> Vec<String> {
    let (mut was, mut often, mut refused) = (Vec::new(), Vec::new(), Vec::new());
    for (place, value) in asked(cards) {
        match fs::read_to_string(root.join(&place)) {
            Ok(now) => {
                let had = known.iter().find(|(known, _)| *known == place);
                was.push((place.clone(), had.map_or(now.trim(), |(_, value)| value.as_str()).to_owned()));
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

/// What `ask_often` changed and `ask_as_before` did not put back yet, with the values from before.
fn not_put_back(before: &Path) -> Result<Vec<(String, String)>, String> {
    let failed = |why: String| format!("{}: {why}", before.display());
    match fs::read_to_string(before) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Vec::new()),
        Err(error) => Err(failed(error.to_string())),
        // By a program that was ended before it had changed anything.
        Ok(text) if text.is_empty() => Ok(Vec::new()),
        Ok(text) => serde_json::from_str(&text).map_err(|error| failed(error.to_string())),
    }
}

/// For the time when the switch passes everything. Without a crash before it there is nothing to do. What the kernel
/// refuses stays in the file, for `settings` and for the next try.
pub fn ask_as_before() -> Result<Vec<String>, String> {
    ask_as_before_in(Path::new(SETTINGS), Path::new(ASKED))
}

fn ask_as_before_in(root: &Path, before: &Path) -> Result<Vec<String>, String> {
    let mut left = not_put_back(before)?;
    let mut refused = Vec::new();
    left.retain(|setting| {
        let why = set_in(root, std::slice::from_ref(setting));
        refused.extend_from_slice(&why);
        !why.is_empty()
    });
    let done = if left.is_empty() {
        fs::remove_file(before)
    } else {
        // The old file is there until the new one is whole.
        let new = before.with_extension("new");
        let text = serde_json::to_string(&left).map_err(io::Error::from);
        text.and_then(|text| fs::write(&new, text)).and_then(|()| fs::rename(&new, before))
    };
    match done {
        Err(error) if error.kind() != io::ErrorKind::NotFound => Err(format!("{}: {error}", before.display())),
        _ => Ok(refused),
    }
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
    use std::path::PathBuf;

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
            "ipv4/neigh/eth0/mcast_solicit",
            "netfilter/nf_conntrack_max",
        ]
        .map(|place| (place.to_owned(), "1".to_owned()));
        let left = of_no_card(&all);
        assert_eq!(left, [&all[..5], &all[8..]].concat());
    }

    /// A kernel's settings with these cards and what each has for its neighbours, in the order of `ASKS`.
    fn kernel(name: &str, cards: &[(&str, &str)]) -> PathBuf {
        let root = std::env::temp_dir().join(format!("raise-net-{name}-{}", std::process::id()));
        for folder in ["netfilter", "ipv4/conf/all", "ipv4/conf/default", "ipv4/conf/lo"] {
            fs::create_dir_all(root.join(folder)).expect("a folder");
        }
        for (card, values) in cards {
            let of = root.join("ipv4/neigh").join(card);
            fs::create_dir_all(&of).expect("a folder");
            fs::create_dir_all(root.join("ipv4/conf").join(card)).expect("a folder");
            for ((name, _), value) in ASKS.iter().zip(values.split(' ')) {
                fs::write(of.join(name), format!("{value}\n")).expect("a setting");
            }
        }
        root
    }

    /// The settings in the list that is written under this kernel after the list `last`.
    fn list(root: &Path, last: &[(String, String)], cards: &[&str]) -> Vec<(String, String)> {
        settings_in(root, &root.join("before.json"), last, cards.iter().copied()).expect("settings")
    }

    fn asks(root: &Path, card: &str) -> String {
        let of = root.join("ipv4/neigh").join(card);
        ASKS.map(|(name, _)| fs::read_to_string(of.join(name)).expect("a setting").trim().to_owned()).join(" ")
    }

    #[test]
    fn a_card_asks_often_until_the_server_is_whole_again() {
        let folder = kernel("asks", &[("one", "1000 3 212992"), ("two", "700 3 212992")]);
        let known = list(&folder, &[], &["one", "two"]);
        let before = folder.join("before.json");
        // Nobody would put it back, so it stays as it is.
        let refused = ask_often_in(&folder, &folder.join("no/before.json"), &known, ["one"].into_iter());
        assert!(refused.len() == 1 && refused[0].contains("before.json: No such file"), "{refused:?}");
        assert_eq!(asks(&folder, "one"), "1000 3 212992");

        let refused = ask_often_in(&folder, &before, &known, ["one", "gone", "two"].into_iter());
        assert_eq!(["one", "two"].map(|card| asks(&folder, card)), ["50 100 1048576"; 2]);
        assert!(
            refused.len() == ASKS.len() && refused.iter().all(|why| why.contains("ipv4/neigh/gone/")),
            "{refused:?}"
        );
        for _ in 0..2 {
            assert_eq!(ask_as_before_in(&folder, &before), Ok(vec![]));
            assert_eq!(["one", "two"].map(|card| asks(&folder, card)), ["1000 3 212992", "700 3 212992"]);
            assert!(!before.exists());
        }
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn what_the_owner_gave_a_card_is_back_after_the_crash() {
        let crashed = kernel("owner-crashed", &[("one", "1000 5 212992"), ("two", "1000 3 212992")]);
        let known = list(&crashed, &[], &["one", "two"]);
        // The next kernel knows nothing of that.
        let next = kernel("owner-next", &[("one", "1000 3 212992"), ("two", "1000 3 212992")]);
        let before = next.join("before.json");
        assert_eq!(ask_often_in(&next, &before, &known, ["one", "two"].into_iter()), Vec::<String>::new());
        assert_eq!(asks(&next, "one"), "50 100 1048576");
        assert_eq!(ask_as_before_in(&next, &before), Ok(vec![]));
        assert_eq!(["one", "two"].map(|card| asks(&next, card)), ["1000 5 212992", "1000 3 212992"]);
        [crashed, next].iter().for_each(|root| fs::remove_dir_all(root).expect("removed"));
    }

    #[test]
    fn a_list_by_an_older_program_without_them_gives_back_what_the_new_kernel_had_as_until_now() {
        let next = kernel("older", &[("one", "700 3 212992")]);
        let before = next.join("before.json");
        let known = [("ipv4/ip_forward".to_owned(), "1".to_owned())];
        assert_eq!(ask_often_in(&next, &before, &known, ["one"].into_iter()), Vec::<String>::new());
        assert_eq!(asks(&next, "one"), "50 100 1048576");
        assert_eq!(ask_as_before_in(&next, &before), Ok(vec![]));
        assert_eq!(asks(&next, "one"), "700 3 212992");
        fs::remove_dir_all(&next).expect("removed");
    }

    #[test]
    fn a_card_that_is_new_after_the_crash_stays_as_the_kernel_has_it() {
        let crashed = kernel("new-crashed", &[("one", "900 5 4096")]);
        let known = list(&crashed, &[], &["one"]);
        let next = kernel("new-next", &[("one", "1000 3 212992"), ("new", "1000 3 212992")]);
        let before = next.join("before.json");
        // `put` lets the cards of the list ask often, and this one is not in it.
        assert_eq!(ask_often_in(&next, &before, &known, ["one"].into_iter()), Vec::<String>::new());
        assert_eq!(["one", "new"].map(|card| asks(&next, card)), ["50 100 1048576", "1000 3 212992"]);
        assert_eq!(ask_as_before_in(&next, &before), Ok(vec![]));
        assert_eq!(["one", "new"].map(|card| asks(&next, card)), ["900 5 4096", "1000 3 212992"]);
        // Even if it did ask often, it would not get what the owner gave to another card.
        assert_eq!(ask_often_in(&next, &before, &known, ["one", "new"].into_iter()), Vec::<String>::new());
        assert_eq!(ask_as_before_in(&next, &before), Ok(vec![]));
        assert_eq!(["one", "new"].map(|card| asks(&next, card)), ["900 5 4096", "1000 3 212992"]);
        [crashed, next].iter().for_each(|root| fs::remove_dir_all(root).expect("removed"));
    }

    #[test]
    fn what_the_owner_gave_a_card_is_back_after_a_second_crash_when_it_could_not_be_put_back_after_the_first() {
        let first = kernel("twice-first", &[("one", "1000 5 212992")]);
        let known = list(&first, &[], &["one"]);
        let second = kernel("twice-second", &[("one", "1000 3 212992")]);
        let before = second.join("before.json");
        assert_eq!(ask_often_in(&second, &before, &known, ["one"].into_iter()), Vec::<String>::new());
        fs::write(&before, "[").expect("a file");
        assert!(ask_as_before_in(&second, &before).is_err());
        assert_eq!(asks(&second, "one"), "50 100 1048576");
        // The next list has what the owner gave it, and so has each one after it.
        let next = list(&second, &known, &["one"]);
        assert_eq!(next, known);
        assert_eq!(list(&second, &next, &["one"]), next);
        // Without a list from before nobody knows it, and then it is left out.
        assert!(list(&second, &[], &["one"]).is_empty());

        let third = kernel("twice-third", &[("one", "1000 3 212992")]);
        let before = third.join("before.json");
        assert_eq!(ask_often_in(&third, &before, &next, ["one"].into_iter()), Vec::<String>::new());
        assert_eq!(ask_as_before_in(&third, &before), Ok(vec![]));
        assert_eq!(asks(&third, "one"), "1000 5 212992");
        [first, second, third].iter().for_each(|root| fs::remove_dir_all(root).expect("removed"));
    }

    #[test]
    fn only_what_the_kernel_refused_to_take_back_is_left_for_the_next_try() {
        let crashed = kernel("refused-crashed", &[("one", "1000 5 212992")]);
        let known = list(&crashed, &[], &["one"]);
        let next = kernel("refused-next", &[("one", "1000 3 212992")]);
        let before = next.join("before.json");
        assert_eq!(ask_often_in(&next, &before, &known, ["one"].into_iter()), Vec::<String>::new());
        let of = next.join("ipv4/neigh/one");
        // Everybody can read this one, and nobody can write it.
        fs::remove_file(of.join("mcast_solicit")).expect("removed");
        symlink("/proc/sys/kernel/ostype", of.join("mcast_solicit")).expect("a link");
        let refused = ask_as_before_in(&next, &before).expect("the rest is put back");
        assert!(refused.len() == 1 && refused[0].starts_with("ipv4/neigh/one/mcast_solicit=5: "), "{refused:?}");
        // What was put back is the owner's again, also when the owner changes it now.
        fs::write(of.join("unres_qlen_bytes"), "4096").expect("a setting");
        let values = |list: Vec<(String, String)>| list.into_iter().map(|(_, value)| value).collect::<Vec<_>>();
        assert_eq!(values(list(&next, &known, &["one"])), ["1000", "5", "4096"]);

        fs::remove_file(of.join("mcast_solicit")).expect("removed");
        fs::write(of.join("mcast_solicit"), "100").expect("a setting");
        assert_eq!(ask_as_before_in(&next, &before), Ok(vec![]));
        assert_eq!(asks(&next, "one"), "1000 5 4096");
        assert!(!before.exists());
        [crashed, next].iter().for_each(|root| fs::remove_dir_all(root).expect("removed"));
    }

    #[test]
    fn a_program_that_was_ended_before_it_changed_anything_leaves_nothing_to_put_back() {
        let folder = kernel("ended", &[("one", "1000 3 212992")]);
        let before = folder.join("before.json");
        fs::write(&before, "").expect("a file");
        assert_eq!(ask_as_before_in(&folder, &before), Ok(vec![]));
        assert!(!before.exists());
        assert_eq!(asks(&folder, "one"), "1000 3 212992");
        // Anything else that is no list is told, and stays for a person to read.
        fs::write(&before, "[").expect("a file");
        assert!(ask_as_before_in(&folder, &before).is_err_and(|why| why.contains("before.json: ")));
        assert!(before.exists());
        fs::remove_dir_all(&folder).expect("removed");
    }
}
