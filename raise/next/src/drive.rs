//! The server's own drives. The running server writes down which file systems its system and virtax lie on and what
//! brings their drives up; the second Linux, where the first program took the bus from every card, brings up just those.

use crate::raid::{self, Raid};
use serde::{Deserialize, Serialize};
use std::ffi::{CStr, CString};
use std::fs::{self, File};
use std::os::fd::AsRawFd;
use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

/// In the image of the second Linux: raise_first::keeps::DRIVES, from the image's root.
pub const SETTING: &str = "/raise/next.json";
pub const REAL: &str = "/real";
/// The drivers of the image, each with a list of what it needs in the order of loading (raise/image/build.sh).
const MODULES: &str = "/modules";
/// What a server's own system, virtax and raise need of its file systems.
pub const NEEDED: [&str; 10] = [
    "/",
    "/usr/local/bin",
    "/usr/share/virtax",
    "/usr/lib/modules",
    "/usr/lib/raise",
    "/etc/virtax",
    "/var/lib/virtax",
    "/var/lib/raise",
    "/var/log",
    "/root",
];
/// How long a drive may take to come up. Behind a RAID or SAS controller, or when a disk has to spin up, that can be half
/// a minute after a reset, and without the drive every machine is lost. `raise-first` gives this whole program three.
const PATIENCE: Duration = Duration::from_mins(1);

#[derive(Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Setting {
    /// The one at `/` comes first, and each other one after the one that it lies on.
    pub mounts: Vec<Mount>,
    /// The addresses on the bus of the cards that the drives are behind.
    pub cards: Vec<String>,
    /// What is no part of the kernel itself, in the order of loading.
    pub drivers: Vec<String>,
}

#[derive(Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Mount {
    pub at: PathBuf,
    /// The kind of the file system and its own id. A drive has another name after each start.
    pub kind: String,
    pub id: String,
    /// The two drives together that it lies on, when it does not lie on one alone.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub raid: Option<Raid>,
}

fn failed(path: &Path, error: impl std::fmt::Display) -> String {
    format!("{}: {error}", path.display())
}

/// One line of /proc/self/mountinfo.
struct Line<'a> {
    device: &'a str,
    root: &'a str,
    at: &'a Path,
    kind: &'a str,
}

fn lines(text: &str) -> impl DoubleEndedIterator<Item = Line<'_>> {
    text.lines().filter_map(|line| {
        let (first, last) = line.split_once(" - ")?;
        let words: Vec<_> = first.split(' ').collect();
        let [_, _, device, root, at, ..] = words[..] else { return None };
        Some(Line { device, root, at: Path::new(at), kind: last.split(' ').next()? })
    })
}

/// The file systems that hold these places. `sys` is /sys and `dev` is /dev.
pub fn describe(mountinfo: &str, needed: &[&str], sys: &Path, dev: &Path) -> Result<Setting, String> {
    let mut held: Vec<Line> = Vec::new();
    for place in needed {
        // What was mounted last lies on top.
        let holds = |line: &Line| Path::new(place).starts_with(line.at);
        let deep = |line: &Line| line.at.components().count();
        let deepest = lines(mountinfo).filter(holds).map(|line| deep(&line)).max();
        let on = lines(mountinfo).rev().find(|line| holds(line) && Some(deep(line)) == deepest);
        let on = on.ok_or_else(|| format!("nothing is mounted for {place}"))?;
        if on.root != "/" {
            return Err(format!("{} shows only {} of its file system", on.at.display(), on.root));
        }
        if !held.iter().any(|line| line.at == on.at) {
            held.push(on);
        }
    }
    held.sort_by_key(|line| line.at.components().count());
    let mut setting = Setting { mounts: Vec::new(), cards: Vec::new(), drivers: Vec::new() };
    let add = |list: &mut Vec<String>, name: String| {
        if !list.contains(&name) {
            list.push(name);
        }
    };
    for line in held {
        let device = sys.join("dev/block").join(line.device);
        let device = device.canonicalize().map_err(|error| failed(&device, error))?;
        let name = device.file_name().unwrap_or_default();
        let id = id(&dev.join(name), line.kind)?;
        let (raid, drives) = if device.join("md").exists() {
            let (raid, drives) = Raid::describe(&device, dev)?;
            (Some(raid), drives)
        } else {
            (None, vec![device])
        };
        let together = raid.is_some();
        setting.mounts.push(Mount { at: line.at.into(), kind: line.kind.into(), id, raid });
        let ways = drives.iter().map(|drive| ways(drive, sys)).collect::<Result<Vec<_>, _>>()?;
        for way in ways.concat() {
            let mut card = None;
            for part in way.ancestors().take_while(|part| *part != sys).collect::<Vec<_>>().into_iter().rev() {
                let named = |link: &str| part.join(link).canonicalize().ok();
                if named("subsystem").is_some_and(|bus| bus.ends_with("bus/pci")) {
                    card = part.file_name().map(|name| name.to_string_lossy().into_owned());
                }
                // Only a module that was loaded says in which state it is; the others are a part of the kernel.
                if let Some(module) = named("driver/module").filter(|module| module.join("initstate").exists()) {
                    add(&mut setting.drivers, module.file_name().unwrap_or_default().to_string_lossy().into_owned());
                }
            }
            let card = card.ok_or_else(|| format!("{} is behind no card: {}", line.at.display(), way.display()))?;
            add(&mut setting.cards, card);
        }
        for module in [if together { raid::DRIVER } else { "" }, line.kind] {
            if !module.is_empty() && sys.join("module").join(module).join("initstate").exists() {
                add(&mut setting.drivers, module.into());
            }
        }
    }
    Ok(setting)
}

/// How this block device is reached. An NVMe drive may stand under its subsystem, which names its controllers.
fn ways(device: &Path, sys: &Path) -> Result<Vec<PathBuf>, String> {
    let Ok(rest) = device.strip_prefix(sys.join("devices/virtual")) else { return Ok(vec![device.into()]) };
    let mut parts = rest.components();
    let (kind, name) = (parts.next(), parts.next());
    let (Some(kind), Some(name)) = (kind, name) else { return Err(failed(device, "is no drive")) };
    if kind.as_os_str() != "nvme-subsystem" {
        // Who made it says so at the begin of its id: LVM, CRYPT and others.
        let maker = fs::read_to_string(device.join("dm/uuid")).unwrap_or_default();
        let maker = maker.split('-').next().filter(|maker| !maker.trim().is_empty()).unwrap_or("no plain drive");
        let name = device.file_name().unwrap_or_default().to_string_lossy();
        return Err(format!("{name} is {}, and this program cannot bring that back", maker.trim()));
    }
    let subsystem = sys.join("devices/virtual").join(kind).join(name);
    let all = fs::read_dir(&subsystem).map_err(|error| failed(&subsystem, error))?;
    let ways: Vec<PathBuf> = all
        .filter_map(|entry| entry.ok()?.path().canonicalize().ok())
        .filter(|path| !path.starts_with(sys.join("devices/virtual")) && path.starts_with(sys.join("devices")))
        .collect();
    if ways.is_empty() { Err(failed(&subsystem, "no controller leads to it")) } else { Ok(ways) }
}

/// The id of a file system, as blkid prints it.
fn id(device: &Path, kind: &str) -> Result<String, String> {
    let mut head = [0; 2048];
    File::open(device).and_then(|file| file.read_exact_at(&mut head, 0)).map_err(|error| failed(device, error))?;
    let bytes = match kind {
        "ext4" if head[0x438..0x43a] == [0x53, 0xef] => &head[0x468..0x478],
        "xfs" if head[..4] == *b"XFSB" => &head[32..48],
        "ext4" | "xfs" => return Err(failed(device, format!("there is no {kind} on it"))),
        _ => return Err(failed(device, format!("{kind} is not known to this program"))),
    };
    Ok(raid::text(bytes))
}

/// The device that has this file system now. It waits for it.
fn find(mount: &Mount) -> Result<PathBuf, String> {
    let since = Instant::now();
    loop {
        let blocks = fs::read_dir("/sys/class/block").map_err(|error| format!("/sys/class/block: {error}"))?;
        let device = blocks
            .filter_map(|entry| Some(Path::new("/dev").join(entry.ok()?.file_name())))
            .find(|device| id(device, &mount.kind).is_ok_and(|id| id == mount.id));
        if let Some(device) = device {
            return Ok(device);
        }
        if since.elapsed() > PATIENCE {
            let Mount { at, kind, id, .. } = mount;
            return Err(format!("no drive with the {kind} {id} of {} came up", at.display()));
        }
        std::thread::sleep(Duration::from_millis(2));
    }
}

impl Setting {
    pub fn read(path: &Path) -> Result<Self, String> {
        let bytes = fs::read(path).map_err(|error| failed(path, error))?;
        serde_json::from_slice(&bytes).map_err(|error| failed(path, error))
    }

    /// Brings the drives up and mounts what is on them under `REAL`. It starts nothing. What it gives back is wrong with
    /// them although they are there.
    pub fn mount(&self) -> Result<Vec<String>, String> {
        let mut trouble = Vec::new();
        match self.bring(&mut trouble) {
            Ok(()) => Ok(trouble),
            // Why a drive is not there may have been said long before.
            Err(why) => Err(trouble.into_iter().fold(why, |all, one| format!("{all}; {one}"))),
        }
    }

    fn bring(&self, trouble: &mut Vec<String>) -> Result<(), String> {
        let put = |path: PathBuf| fs::write(&path, "1").map_err(|error| failed(&path, error));
        let pci = Path::new("/sys/bus/pci");
        // The first program took the bus from them, and a card gets it back when it is found anew.
        for card in &self.cards {
            let at = pci.join("devices").join(card);
            if at.exists() {
                trouble.extend(put(at.join("remove")).err());
            }
        }
        put(pci.join("rescan"))?;
        if !self.drivers.is_empty() {
            for card in &self.cards {
                // The driver finds a card that has forgotten what the dead Linux asked of it.
                let reset = pci.join("devices").join(card).join("reset");
                if reset.exists() {
                    trouble.extend(put(reset).err());
                }
            }
        }
        for driver in &self.drivers {
            let list = Path::new(MODULES).join(driver);
            let names = fs::read_to_string(&list).map_err(|error| failed(&list, error))?;
            names.lines().try_for_each(|name| load(&Path::new(MODULES).join(name)))?;
        }
        for mount in &self.mounts {
            let device = match &mount.raid {
                Some(raid) => {
                    let (device, wrong) = raid.start(PATIENCE)?;
                    trouble.extend(wrong);
                    device
                }
                None => find(mount)?,
            };
            let there = id(&device, &mount.kind)?;
            if there != mount.id {
                return Err(format!("{} has the {} {there}, not {}", device.display(), mount.kind, mount.id));
            }
            let to = under(Path::new(REAL), &mount.at);
            if mount.at == Path::new("/") {
                fs::create_dir_all(&to).map_err(|error| failed(&to, error))?;
            }
            attach(&device, &to, &mount.kind, libc::MS_RELATIME)?;
        }
        Ok(())
    }

    /// Drives that lie together may be made equal again from now on, which is much work for them.
    pub fn release(&self) -> Result<(), String> {
        self.mounts.iter().filter_map(|mount| mount.raid.as_ref()).try_for_each(Raid::release)
    }
}

pub fn under(root: &Path, path: &Path) -> PathBuf {
    root.join(path.strip_prefix("/").unwrap_or(path))
}

pub fn attach(from: &Path, to: &Path, kind: &str, flags: libc::c_ulong) -> Result<(), String> {
    let text = |path: &Path| CString::new(path.as_os_str().as_encoded_bytes()).map_err(|error| failed(path, error));
    let [from_c, to_c, kind_c] = [text(from)?, text(to)?, text(Path::new(kind))?];
    // SAFETY: three texts that end with a zero and live until the call is over, and no options.
    let done = unsafe { libc::mount(from_c.as_ptr(), to_c.as_ptr(), kind_c.as_ptr(), flags, std::ptr::null()) };
    if done == 0 {
        Ok(())
    } else {
        Err(format!("{} on {}: {}", from.display(), to.display(), std::io::Error::last_os_error()))
    }
}

/// What a module is loaded with. This one says it for all SATA cards, as raise/arm/src/line.rs does for a module that the
/// server's own system loads: look at all ports at once. The drives run since before the crash.
fn words(module: &Path) -> &'static CStr {
    if module.file_stem().is_some_and(|name| name == "libahci") { c"ignore_sss=1" } else { c"" }
}

/// Loads a kernel module; one that is there already is fine.
fn load(path: &Path) -> Result<(), String> {
    let file = File::open(path).map_err(|error| failed(path, error))?;
    // SAFETY: an open file and a text that ends.
    if unsafe { libc::syscall(libc::SYS_finit_module, file.as_raw_fd(), words(path).as_ptr(), 0) } != 0 {
        let error = std::io::Error::last_os_error();
        if error.raw_os_error() != Some(libc::EEXIST) {
            return Err(failed(path, error));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn all_ports_of_a_sata_card_are_looked_at_together() {
        // As raise-next image names the files.
        let word = |name: &str| words(&Path::new(MODULES).join(name));
        assert_eq!((word("libahci.ko"), word("ahci.ko")), (c"ignore_sss=1", c""));
    }

    /// A server with its system on an NVMe drive with two ways to it, and /var on a drive behind a card of its own.
    struct Server(PathBuf);

    impl Server {
        fn new(name: &str) -> Self {
            let server = Self(std::env::temp_dir().join(format!("raise-next-{name}-{}", std::process::id())));
            let sys = server.sys();
            for (bus, module, loaded) in [
                ("pci", "nvme", true),
                ("pci", "ahci", true),
                ("scsi", "sd_mod", false),
                ("nvme-subsystem", "none", false),
            ] {
                fs::create_dir_all(sys.join("bus").join(bus)).expect("a folder");
                fs::create_dir_all(sys.join("module").join(module)).expect("a folder");
                if loaded {
                    fs::write(sys.join("module").join(module).join("initstate"), "live\n").expect("a file");
                }
            }
            let part = |path: &str, bus: &str, module: Option<&str>| {
                let folder = sys.join("devices").join(path);
                fs::create_dir_all(&folder).expect("a folder");
                symlink(sys.join("bus").join(bus), folder.join("subsystem")).expect("a link");
                if let Some(module) = module {
                    fs::create_dir_all(folder.join("driver")).expect("a folder");
                    symlink(sys.join("module").join(module), folder.join("driver/module")).expect("a link");
                }
            };
            for (bridge, card, controller) in [("1", "0000:01:00.0", "nvme0"), ("2", "0000:02:00.0", "nvme1")] {
                part(&format!("pci0000:00/0000:00:0{bridge}.0"), "pci", None);
                part(&format!("pci0000:00/0000:00:0{bridge}.0/{card}"), "pci", Some("nvme"));
                let to = format!("pci0000:00/0000:00:0{bridge}.0/{card}/nvme/{controller}");
                fs::create_dir_all(sys.join("devices").join(&to)).expect("a folder");
                let subsystem = sys.join("devices/virtual/nvme-subsystem/nvme-subsys0");
                fs::create_dir_all(subsystem.join("nvme0n1/nvme0n1p2")).expect("a folder");
                symlink(sys.join("devices").join(&to), subsystem.join(controller)).expect("a link");
            }
            part("pci0000:00/0000:00:1f.2", "pci", Some("ahci"));
            part("pci0000:00/0000:00:1f.2/ata1/host0/target0:0:0/0:0:0:0", "scsi", Some("sd_mod"));
            for (number, at) in [
                ("259:2", "devices/virtual/nvme-subsystem/nvme-subsys0/nvme0n1/nvme0n1p2"),
                ("8:1", "devices/pci0000:00/0000:00:1f.2/ata1/host0/target0:0:0/0:0:0:0/block/sda/sda1"),
                ("9:0", "devices/virtual/block/md0"),
                ("252:0", "devices/virtual/block/dm-0"),
                ("7:7", "devices/virtual/block/loop7"),
            ] {
                fs::create_dir_all(sys.join(at)).expect("a folder");
                fs::create_dir_all(sys.join("dev/block")).expect("a folder");
                symlink(sys.join(at), sys.join("dev/block").join(number)).expect("a link");
            }
            server.together(&["nvme0n1p2", "sda1"]);
            fs::create_dir_all(server.0.join("dev")).expect("a folder");
            let mut ext4 = vec![0; 2048];
            ext4[0x438..0x43a].copy_from_slice(&[0x53, 0xef]);
            ext4[0x468..0x478].copy_from_slice(&(1..17).collect::<Vec<u8>>());
            let mut xfs = vec![0; 2048];
            xfs[..4].copy_from_slice(b"XFSB");
            xfs[32..48].copy_from_slice(&[0xab; 16]);
            for (name, bytes) in
                [("nvme0n1p2", &ext4), ("sda1", &xfs), ("md0", &ext4), ("dm-0", &ext4), ("loop7", &ext4)]
            {
                fs::write(server.0.join("dev").join(name), bytes).expect("a drive");
            }
            server.record("nvme0n1p2", 1);
            server.record("sda1", 2);
            fs::create_dir_all(sys.join("devices/virtual/block/dm-0/dm")).expect("a folder");
            server
        }

        /// md0 is a RAID1 of these.
        fn together(&self, drives: &[&str]) {
            let md = self.sys().join("devices/virtual/block/md0/md");
            for (name, text) in
                [("level", "raid1"), ("metadata_version", "1.2"), ("reshape_position", "none"), ("raid_disks", "2")]
            {
                self.says(name, text);
            }
            for name in ["nvme0n1p2", "sda1"] {
                let part = md.join(format!("dev-{name}"));
                fs::create_dir_all(&part).expect("a folder");
                let state = if drives.contains(&name) { "in_sync\n" } else { "faulty\n" };
                fs::write(part.join("state"), state).expect("a file");
                let numbers = if name == "sda1" { "8:1" } else { "259:2" };
                let way = self.sys().join("dev/block").join(numbers).canonicalize().expect("a drive");
                if !part.join("block").exists() {
                    symlink(way, part.join("block")).expect("a link");
                }
            }
        }

        fn says(&self, name: &str, text: &str) {
            let md = self.sys().join("devices/virtual/block/md0/md");
            fs::create_dir_all(&md).expect("a folder");
            fs::write(md.join(name), format!("{text}\n")).expect("a file");
        }

        /// What md writes on each of its drives.
        fn record(&self, name: &str, own: u8) {
            let mut bytes = fs::read(self.0.join("dev").join(name)).expect("a drive");
            bytes.resize(8192, 0);
            bytes[4096..4104].copy_from_slice(&[0xfc, 0x4e, 0x2b, 0xa9, 1, 0, 0, 0]);
            bytes[4112..4128].copy_from_slice(&[0xaa; 16]);
            bytes[4264..4280].copy_from_slice(&[own; 16]);
            fs::write(self.0.join("dev").join(name), bytes).expect("a drive");
        }

        fn sys(&self) -> PathBuf {
            fs::create_dir_all(self.0.join("sys")).expect("a folder");
            self.0.canonicalize().expect("a folder").join("sys")
        }

        fn describe(&self, mountinfo: &str) -> Result<Setting, String> {
            describe(mountinfo, &["/", "/usr/bin", "/var/lib/virtax"], &self.sys(), &self.0.join("dev"))
        }
    }

    impl Drop for Server {
        fn drop(&mut self) {
            // ignored: the test has its answer
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    const ROOT: &str = "29 1 259:2 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw,errors=remount-ro\n\
                        31 29 0:5 / /dev rw - devtmpfs udev rw\n";
    const NVME: &str = "01020304-0506-0708-090a-0b0c0d0e0f10";

    #[test]
    fn a_drive_with_two_ways_is_brought_up_by_both() {
        let root = Mount { at: "/".into(), kind: "ext4".into(), id: NVME.into(), raid: None };
        let mut setting = Server::new("ways").describe(ROOT).expect("a server");
        setting.cards.sort();
        let cards = vec!["0000:01:00.0".into(), "0000:02:00.0".into()];
        assert_eq!(setting, Setting { mounts: vec![root], cards, drivers: vec!["nvme".into()] });
    }

    #[test]
    fn each_file_system_that_is_needed_is_named_once_and_after_what_it_lies_on() {
        let server = Server::new("var");
        // Something was mounted at /var before, and lies under the one that counts.
        let text = format!("40 29 9:0 / /var rw - ext4 /dev/md0 rw\n41 29 8:1 / /var rw - xfs /dev/sda1 rw\n{ROOT}");
        let mut setting = server.describe(&text).expect("a server");
        let id = "abababab-abab-abab-abab-abababababab".into();
        let var = Mount { at: "/var".into(), kind: "xfs".into(), id, raid: None };
        assert_eq!(setting.mounts.len(), 2);
        assert_eq!(setting.mounts.pop(), Some(var));
        assert_eq!(setting.cards.pop().as_deref(), Some("0000:00:1f.2"));
        // sd_mod is a part of the kernel, and so is xfs until it has a state.
        assert_eq!(setting.drivers, ["nvme", "ahci"]);
        fs::create_dir_all(server.sys().join("module/xfs")).expect("a folder");
        fs::write(server.sys().join("module/xfs/initstate"), "live\n").expect("a file");
        assert_eq!(server.describe(&text).expect("a server").drivers, ["nvme", "ahci", "xfs"]);
    }

    /// `raise grow` is there, and reads there which memory was kept, before the server's own system starts.
    #[test]
    fn a_file_system_with_nothing_but_our_own_files_is_needed_too() {
        let server = Server::new("own");
        for at in ["/usr/lib/raise", "/var/lib/raise"] {
            let text = format!("41 29 8:1 / {at} rw - xfs /dev/sda1 rw\n{ROOT}");
            let setting = describe(&text, &NEEDED, &server.sys(), &server.0.join("dev")).expect("a server");
            let mounts: Vec<_> = setting.mounts.iter().map(|mount| mount.at.as_path()).collect();
            assert_eq!(mounts, [Path::new("/"), Path::new(at)]);
        }
    }

    #[test]
    fn what_this_cannot_bring_up_is_refused_by_name() {
        let server = Server::new("not");
        for (text, reason) in [
            ("29 1 259:2 /@ / rw - ext4 /dev/nvme0n1p2 rw\n", "/ shows only /@ of its file system"),
            ("29 1 259:2 / / rw - xfs /dev/nvme0n1p2 rw\n", "nvme0n1p2: there is no xfs on it"),
            ("29 1 259:2 / / rw - btrfs /dev/nvme0n1p2 rw\n", "btrfs is not known"),
            ("29 1 7:7 / / rw - ext4 /dev/loop7 rw\n", "loop7 is no plain drive"),
            ("29 1 7:8 / / rw - ext4 /dev/loop8 rw\n", "dev/block/7:8: "),
            ("29 1 259:2 / /boot rw - ext4 /dev/nvme0n1p2 rw\n", "nothing is mounted for /"),
        ] {
            let why = server.describe(text).expect_err(text);
            assert!(why.contains(reason), "{text}: {why}");
        }
    }

    const TOGETHER: &str = "29 1 9:0 / / rw - ext4 /dev/md0 rw\n";

    #[test]
    fn two_drives_with_the_same_content_are_brought_up_both() {
        let server = Server::new("raid");
        let mut setting = server.describe(TOGETHER).expect("a server");
        let mut raid = setting.mounts[0].raid.take().expect("a RAID");
        raid.drives.sort();
        let ids = [1, 2].map(|own| raid::text(&[own; 16]));
        assert_eq!(raid.drives, ids);
        assert_eq!((raid.name, raid.version), ("md0".into(), "1.2".into()));
        assert_eq!(setting.mounts, [Mount { at: "/".into(), kind: "ext4".into(), id: NVME.into(), raid: None }]);
        setting.cards.sort();
        // Each drive's own cards, also both of the one with two ways to it.
        assert_eq!(setting.cards, ["0000:00:1f.2", "0000:01:00.0", "0000:02:00.0"]);
        setting.drivers.sort();
        assert_eq!(setting.drivers, ["ahci", "nvme"]);
        // When RAID1 is a module it comes after those of the drives.
        fs::create_dir_all(server.sys().join("module/raid1")).expect("a folder");
        fs::write(server.sys().join("module/raid1/initstate"), "live\n").expect("a file");
        assert_eq!(server.describe(TOGETHER).expect("a server").drivers.last().map(String::as_str), Some("raid1"));
    }

    #[test]
    fn a_setting_without_two_drives_reads_as_before() {
        let old = r#"{"mounts":[{"at":"/","kind":"ext4","id":"x"}],"cards":[],"drivers":[]}"#;
        let setting: Setting = serde_json::from_str(old).expect("a setting");
        assert_eq!(setting.mounts[0].raid, None);
        assert_eq!(serde_json::to_string(&setting).expect("a text"), old);
    }

    #[test]
    fn drives_that_lie_together_in_another_way_are_refused_by_name() {
        let server = Server::new("together");
        let refuses = |reason: &str| {
            let why = server.describe(TOGETHER).expect_err(reason);
            assert!(why.contains(reason), "{why}");
        };
        for level in ["raid0", "raid5", "raid6", "raid10", "linear"] {
            server.says("level", level);
            refuses(&format!("md0 is a {level}"));
        }
        server.says("level", "raid1");
        for version in ["0.90", "external:imsm", "none"] {
            server.says("metadata_version", version);
            refuses(&format!("md0 has its record in the form {version}"));
        }
        server.says("metadata_version", "1.2");
        server.says("reshape_position", "0");
        refuses("md0 is being given another shape");
        server.says("reshape_position", "none");
        server.together(&["sda1"]);
        refuses("md0 runs on 1 of its 2 drives");
        server.together(&["nvme0n1p2", "sda1"]);
        assert!(server.describe(TOGETHER).is_ok());
        fs::write(server.0.join("dev/sda1"), [0; 8192]).expect("a drive");
        refuses("sda1 has no record of md0");
        for maker in ["LVM", "CRYPT"] {
            let path = server.sys().join("devices/virtual/block/dm-0/dm/uuid");
            fs::write(path, format!("{maker}-LUKS2-0123\n")).expect("a file");
            let why = server.describe("29 1 252:0 / / rw - ext4 /dev/dm-0 rw\n").expect_err(maker);
            assert!(why.contains(&format!("dm-0 is {maker}, and")), "{why}");
        }
    }

    #[test]
    fn a_place_goes_under_the_new_root() {
        assert_eq!(under(Path::new("/real"), Path::new("/")), Path::new("/real"));
        assert_eq!(under(Path::new("/real"), Path::new("/var/lib")), Path::new("/real/var/lib"));
    }
}
