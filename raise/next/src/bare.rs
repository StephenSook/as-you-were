//! The taps of machines whose server's network did not come back, or came back without them. A monitor takes only a tap
//! that is there and up, so without them no machine would go on. Nothing is behind such a tap: what a machine sends is
//! lost at its door until virtax's worker comes, which takes a tap that it finds and sets it up as one of its own. A tap
//! that `raise-net` made needs no door: it goes up as the last step, when virtax's program is there.

use crate::door;
use std::ffi::CString;
use std::fs::{self, File};
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::path::Path;

const TUN: &str = "/dev/net/tun";
/// For the case that no door can be put at the tap, and this server's own Linux hears what the machine sends. It takes
/// little of it: no source has its way back over this tap, and nothing that was sent to everybody is taken as sent to
/// this server. The worker sets the first two itself; the others change nothing for a tap that has its program.
const DEAF: [(&str, &str, &str); 4] = [
    ("ipv6", "disable_ipv6", "1"),
    ("ipv4", "rp_filter", "1"),
    ("ipv4", "arp_ignore", "8"),
    ("ipv4", "drop_unicast_in_l2_multicast", "1"),
];

fn asked(name: &str) -> Result<libc::ifreq, String> {
    // SAFETY: it is plain data, and all zeroes is a value of it.
    let mut request: libc::ifreq = unsafe { std::mem::zeroed() };
    // The last byte stays zero.
    if name.is_empty() || name.len() >= request.ifr_name.len() || name.contains(['/', '\0']) {
        return Err(format!("{name:?} is no name of a tap"));
    }
    for (slot, byte) in request.ifr_name.iter_mut().zip(name.bytes()) {
        *slot = byte as libc::c_char;
    }
    Ok(request)
}

fn is_up(any: &OwnedFd, name: &str) -> Result<bool, String> {
    let mut request = asked(name)?;
    // SAFETY: it reads the name and writes the flags, and the request lives across the call.
    match unsafe { libc::ioctl(any.as_raw_fd(), libc::SIOCGIFFLAGS, &raw mut request) } {
        // SAFETY: the call wrote the flags.
        0.. => Ok(i32::from(unsafe { request.ifr_ifru.ifru_flags }) & libc::IFF_UP != 0),
        _ => match io::Error::last_os_error() {
            error if error.raw_os_error() == Some(libc::ENODEV) => Ok(false),
            error => Err(format!("{name}: {error}")),
        },
    }
}

/// As virtax's worker makes one (virtax/worker/network/src/system.rs). One that is there already stays.
fn make(any: &OwnedFd, name: &str) -> Result<(), String> {
    let failed = |what: &str| format!("{what} {name}: {}", io::Error::last_os_error());
    let tap = File::options().read(true).write(true).open(TUN).map_err(|error| format!("{TUN}: {error}"))?;
    let mut request = asked(name)?;
    let flags = libc::IFF_TAP | libc::IFF_NO_PI | libc::IFF_VNET_HDR | libc::IFF_MULTI_QUEUE;
    request.ifr_ifru.ifru_flags = flags as libc::c_short;
    // SAFETY: both calls take what they are given here, and the request lives across the first.
    unsafe {
        if libc::ioctl(tap.as_raw_fd(), libc::TUNSETIFF, &raw mut request) < 0 {
            return Err(failed("making"));
        }
        if libc::ioctl(tap.as_raw_fd(), libc::TUNSETPERSIST, 1 as libc::c_ulong) < 0 {
            return Err(failed("keeping"));
        }
    }
    let path = CString::new(name).map_err(|error| error.to_string())?;
    // SAFETY: the name ends with a zero and lives through the call.
    let door = match unsafe { libc::if_nametoindex(path.as_ptr()) } {
        0 => Err(failed("finding")),
        device => door::shut(name, device),
    };
    for (family, setting, value) in DEAF {
        let path = format!("/proc/sys/net/{family}/conf/{name}/{setting}");
        // A Linux without IPv6 has no such setting and hears nothing of it.
        if Path::new(&path).exists() || family == "ipv4" {
            fs::write(&path, value).map_err(|error| format!("{path}: {error}"))?;
        }
    }
    request.ifr_ifru.ifru_flags = libc::IFF_UP as libc::c_short;
    // SAFETY: it reads the request, which lives across the call.
    match unsafe { libc::ioctl(any.as_raw_fd(), libc::SIOCSIFFLAGS, &raw const request) } {
        // The machine goes on also without a door, and it is said that there is none.
        0.. => door,
        _ => Err(failed("setting up")),
    }
}

/// A tap that was not there, and what became of it.
pub type Made = (String, Result<(), String>);

/// Makes each of these taps that is not there or not up.
pub fn taps(names: &[String]) -> Vec<Made> {
    // Which kind of socket it is does not matter to questions about devices.
    // SAFETY: a call without memory, and a new descriptor belongs to whoever asked.
    let any = unsafe {
        match libc::socket(libc::AF_INET, libc::SOCK_DGRAM | libc::SOCK_CLOEXEC, 0) {
            new @ 0.. => OwnedFd::from_raw_fd(new),
            _ => {
                let why = format!("no taps: {}", io::Error::last_os_error());
                return names.iter().map(|name| (name.clone(), Err(why.clone()))).collect();
            }
        }
    };
    let one = |name: &String| match is_up(&any, name) {
        Ok(true) => None,
        Ok(false) => Some((name.clone(), make(&any, name))),
        Err(why) => Some((name.clone(), Err(why))),
    };
    names.iter().filter_map(one).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_name_that_is_none_makes_no_tap() {
        for name in ["", "a/b", "../../etc", "sixteen-letters-"] {
            assert!(asked(name).is_err_and(|why| why.contains("is no name of a tap")), "{name}");
        }
        let request = asked("virtax-x0123456").expect("the longest one");
        assert_eq!(request.ifr_name[14] as u8, b'6');
        assert_eq!(request.ifr_name[15], 0);
    }

    /// Whether the monitor's own code takes it, and what this Linux says of it.
    #[test]
    #[ignore = "needs root and /dev/net/tun"]
    fn a_monitor_takes_such_a_tap_and_one_that_is_up_stays_as_it_is() {
        use std::process::Command;
        let ip = |words: &str| {
            let done = Command::new("ip").args(words.split(' ')).output().expect("ip runs");
            (done.status.success(), String::from_utf8_lossy(&done.stdout).into_owned())
        };
        door::tests::alone();
        assert!(ip("tuntap add dev ready mode tap multi_queue vnet_hdr").0);
        assert!(ip("link set dev ready up").0 && ip("tuntap add dev down mode tap multi_queue vnet_hdr").0);
        let names = ["ready", "down", "new"].map(String::from);
        assert_eq!(taps(&names), ["down", "new"].map(|name| (name.to_owned(), Ok(()))));
        assert_eq!(taps(&names), []);
        for name in &names {
            let (there, said) = ip(&format!("-d link show dev {name}"));
            assert!(there && said.contains(",UP") && said.contains("persist on"), "{said}");
            virtax_vmm::vm::virtio::tap::Queues::open(name, 1).expect("a monitor takes it");
        }
        let setting = |name: &str, setting: &str| {
            let path = format!("/proc/sys/net/ipv4/conf/{name}/{setting}");
            fs::read_to_string(&path).unwrap_or_else(|error| format!("{path}: {error}"))
        };
        assert_eq!(setting("new", "arp_ignore"), "8\n");
        assert_eq!(setting("down", "arp_ignore"), "8\n");
        assert_eq!(setting("ready", "arp_ignore"), "0\n");
        assert!(taps(&["no/name".into()])[0].1.is_err());
    }
}
