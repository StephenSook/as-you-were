//! A watchdog is a clock in the hardware that restarts the server when nobody winds it for a while. The dead Linux
//! winds it no more, so the second one has to take it over at once, or the server restarts with the machines on it. And
//! when the second Linux restarts the server itself, one that runs ends a driver that hangs in it.

use std::fs::{self, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::path::Path;

pub const SYS: &str = "/sys";

/// How a watchdog calls itself, and its driver. When one of these drivers loads and finds its watchdog running, it
/// stops it or has the kernel wind it from then on.
const KNOWN: [(&str, &str); 4] = [
    ("HPE iLO2+ HW Watchdog Timer", "hpwdt"),
    ("SP5100 TCO timer", "sp5100_tco"),
    ("i6300ESB timer", "i6300esb"),
    ("iTCO_wdt", "iTCO_wdt"),
];
/// The first one that Linux has found, and how long it waits when the server restarts: as in `raise/install/watchdog.conf`.
const DEVICE: &str = "/dev/watchdog0";
const WAITS: libc::c_int = 120;
/// `WDIOC_SETTIMEOUT` of `linux/watchdog.h`.
const SET_TIMEOUT: libc::Ioctl = libc::_IOWR::<libc::c_int>(b'W' as u32, 6);
/// Linux' own, which is no hardware and ends with it.
const SOFTWARE: &str = "Software Watchdog";

/// The drivers that the second Linux has to load, and every watchdog that would strike all the same.
pub fn drivers(sys: &Path) -> (Vec<&'static str>, Vec<String>) {
    let (mut drivers, mut reasons) = (Vec::new(), Vec::new());
    let folder = sys.join("class/watchdog");
    let mut unread =
        |error: io::Error| reasons.push(format!("{}: {error}, so which watchdogs run is not known", folder.display()));
    let entries: Vec<_> = match fs::read_dir(&folder) {
        Ok(entries) => entries.filter_map(|entry| entry.map_err(&mut unread).ok()).collect(),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Vec::new(),
        Err(error) => {
            unread(error);
            Vec::new()
        }
    };
    for entry in entries {
        let read = |name: &str| fs::read_to_string(entry.path().join(name)).unwrap_or_default().trim().to_owned();
        let identity = read("identity");
        match KNOWN.iter().find(|(name, _)| *name == identity) {
            Some((_, driver)) => drivers.push(*driver),
            None if identity == SOFTWARE || read("state") == "inactive" => {}
            None => {
                reasons.push(format!("the watchdog \"{identity}\" runs, and how to stop it after a crash is not known"))
            }
        }
    }
    // This one shows itself nowhere.
    if sys.join("module/ipmi_watchdog").exists() {
        reasons.push("the module ipmi_watchdog is loaded, and whether its watchdog runs cannot be seen".into());
    } else if sys.join("class/misc/watchdog").exists() && !folder.join("watchdog0").exists() {
        // The kernel's own part for watchdogs gives this name to the first of its list. A driver that has it without
        // being on the list does all by itself.
        reasons.push("a watchdog has a driver of the old kind, and whether it runs cannot be seen".into());
    }
    drivers.sort_unstable();
    drivers.dedup();
    reasons.sort();
    (drivers, reasons)
}

/// Has a watchdog of the hardware restart the server in two minutes, if nothing else has done so until then. Says which
/// one it is, or that there is none. `load` loads a driver.
pub fn strike(load: impl Fn(&str) -> Result<(), String>) -> Result<String, String> {
    let device = Path::new(DEVICE);
    let mut why = Vec::new();
    for (_, driver) in KNOWN {
        if device.exists() {
            break;
        }
        // Some of them do not load without their hardware.
        why.extend(load(driver).err());
    }
    if !device.exists() {
        return Err(why.join("; "));
    }
    // To open it starts it. It would stop only after a V, and `watchdog.stop_on_reboot=0` keeps Linux from stopping it.
    let watchdog = OpenOptions::new().write(true).open(device).map_err(|error| format!("{DEVICE}: {error}"))?;
    let mut waits = WAITS;
    // SAFETY: an open device, and a number that the kernel reads and writes during the call. One that does not take the
    // number runs with its own.
    unsafe { libc::ioctl(watchdog.as_raw_fd(), SET_TIMEOUT, &raw mut waits) };
    // Left open: the kernel complains about one that is closed and runs on.
    std::mem::forget(watchdog);
    let name = fs::read_to_string(Path::new(SYS).join("class/watchdog/watchdog0/identity"));
    Ok(name.map_or_else(|_| DEVICE.into(), |name| name.trim().to_owned()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_watchdog_has_a_driver_or_a_reason() {
        let sys = std::env::temp_dir().join(format!("raise-watchdogs-{}", std::process::id()));
        for (number, (identity, state)) in [
            ("iTCO_wdt", "inactive"),
            ("i6300ESB timer", "active"),
            ("Software Watchdog", "active"),
            ("Somebody's", "inactive"),
        ]
        .into_iter()
        .enumerate()
        {
            let folder = sys.join(format!("class/watchdog/watchdog{number}"));
            fs::create_dir_all(&folder).expect("a folder");
            fs::write(folder.join("identity"), format!("{identity}\n")).expect("written");
            fs::write(folder.join("state"), format!("{state}\n")).expect("written");
        }
        let quiet = drivers(&sys);
        fs::write(sys.join("class/watchdog/watchdog3/state"), "active\n").expect("written");
        fs::create_dir_all(sys.join("module/ipmi_watchdog")).expect("a folder");
        let loud = drivers(&sys);
        fs::remove_dir_all(&sys).expect("removed");
        assert_eq!(quiet, (vec!["i6300esb", "iTCO_wdt"], vec![]));
        assert_eq!(loud.0, quiet.0);
        assert_eq!(loud.1.len(), 2);
        assert!(loud.1.iter().any(|reason| reason.contains("\"Somebody's\" runs")), "{:?}", loud.1);
        assert_eq!(drivers(Path::new("/nowhere")), (vec![], vec![]));
    }

    #[test]
    fn a_watchdog_that_the_list_does_not_have_is_a_reason() {
        let sys = std::env::temp_dir().join(format!("raise-watchdogs-old-{}", std::process::id()));
        let (list, old) = (sys.join("class/watchdog"), sys.join("class/misc/watchdog"));
        fs::create_dir_all(&old).expect("a folder");
        let alone = drivers(&sys);
        fs::create_dir_all(list.join("watchdog0")).expect("a folder");
        fs::write(list.join("watchdog0/identity"), "iTCO_wdt\n").expect("written");
        let usual = drivers(&sys);
        // A list that cannot be read is no empty one.
        fs::remove_dir_all(&list).expect("removed");
        fs::remove_dir(&old).expect("removed");
        fs::write(&list, "").expect("written");
        let unread = drivers(&sys);
        fs::remove_dir_all(&sys).expect("removed");
        assert!(alone.0.is_empty() && alone.1.len() == 1 && alone.1[0].contains("of the old kind"), "{alone:?}");
        assert_eq!(usual, (vec!["iTCO_wdt"], vec![]));
        assert!(unread.1.len() == 1 && unread.1[0].contains("is not known"), "{unread:?}");
    }
}
