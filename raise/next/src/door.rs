//! What stands at a tap behind which nothing of virtax is yet: a program that drops all that the machine sends. Without
//! it this server's own Linux would hear the machine. A tap that is down is no door: the kernel then refuses only what
//! is written to it, and what a machine sends comes from vhost-net, which does not ask (`tun_xdp_one` in
//! drivers/net/tun.c).
//!
//! A door is there for as long as its pin. virtax's worker takes the pin away once its own program is at the tap.

use std::ffi::{CStr, CString};
use std::fs;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::path::Path;

use virtax_network_maps::{DOORS, PIN_DIRECTORY};

/// Where the kernel's file system for pins is, as systemd mounts it.
const PINS: &CStr = c"/sys/fs/bpf";

// From the kernel's include/uapi/linux/bpf.h.
const PROGRAM_LOAD: libc::c_long = 5;
const OBJECT_PIN: libc::c_long = 6;
const LINK_CREATE: libc::c_long = 28;
const CLASSIFIER: u32 = 3;
const TCX_INGRESS: u32 = 46;
/// Before every other program at the tap, when it names none.
const BEFORE: u32 = 1 << 3;
/// "Answer 2", which is TCX_DROP, and "end".
const DROP: [u64; 2] = [0x0000_0002_0000_00b7, 0x95];

#[repr(C)]
#[derive(Default)]
struct Load {
    kind: u32,
    count: u32,
    code: u64,
    licence: u64,
    log_level: u32,
    log_size: u32,
    log: u64,
    kernel: u32,
    flags: u32,
    name: [u8; 16],
}

#[repr(C)]
#[derive(Default)]
struct Link {
    program: u32,
    device: u32,
    place: u32,
    flags: u32,
    beside: u32,
    padding: u32,
    revision: u64,
}

#[repr(C)]
#[derive(Default)]
struct Pin {
    path: u64,
    object: u32,
    flags: u32,
}

fn bpf<T>(command: libc::c_long, argument: &T) -> io::Result<libc::c_int> {
    // SAFETY: the argument is a structure that this command reads, and its size goes with it. Every address in it is that
    // of something of the caller that lives through the call.
    let done = unsafe { libc::syscall(libc::SYS_bpf, command, std::ptr::from_ref(argument), size_of::<T>()) };
    if done < 0 { Err(io::Error::last_os_error()) } else { Ok(done as libc::c_int) }
}

fn descriptor(command: libc::c_long, argument: &impl Sized) -> io::Result<OwnedFd> {
    // SAFETY: the kernel just made this descriptor for us, and nothing else has it.
    bpf(command, argument).map(|fd| unsafe { OwnedFd::from_raw_fd(fd) })
}

/// Has the place for pins, also when the network's own program did not come so far.
fn place() -> Result<(), String> {
    let failed = || format!("{}: {}", PINS.to_string_lossy(), io::Error::last_os_error());
    // SAFETY: a structure of numbers, for which zeros are a value.
    let mut about: libc::statfs = unsafe { std::mem::zeroed() };
    // SAFETY: the path ends with a zero, and the kernel writes one such structure.
    if unsafe { libc::statfs(PINS.as_ptr(), &raw mut about) } != 0 {
        return Err(failed());
    }
    if about.f_type == libc::BPF_FS_MAGIC {
        return Ok(());
    }
    let flags = libc::MS_NOSUID | libc::MS_NODEV | libc::MS_NOEXEC | libc::MS_RELATIME;
    // SAFETY: every text ends with a zero and lives through the call.
    match unsafe { libc::mount(c"bpf".as_ptr(), PINS.as_ptr(), c"bpf".as_ptr(), flags, c"mode=0700".as_ptr().cast()) } {
        0 => Ok(()),
        _ => Err(failed()),
    }
}

/// Puts a door at the tap of this name and number. A pin from before can be that of another tap that had the name.
pub fn shut(name: &str, device: u32) -> Result<(), String> {
    let failed = |what: &'static str| move |error: io::Error| format!("no door at {name}, {what}: {error}");
    place()?;
    let doors = Path::new(PIN_DIRECTORY).join(DOORS);
    fs::create_dir_all(&doors).map_err(failed("its place"))?;
    let pin = doors.join(name);
    match fs::remove_file(&pin) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(failed("the pin before it")(error)),
        _ => {}
    }
    let mut load = Load {
        kind: CLASSIFIER,
        count: DROP.len() as u32,
        code: DROP.as_ptr() as u64,
        licence: c"Apache-2.0".as_ptr() as u64,
        ..Load::default()
    };
    load.name[..10].copy_from_slice(b"raise_door");
    let program = descriptor(PROGRAM_LOAD, &load).map_err(failed("its program"))?;
    let link =
        Link { program: program.as_raw_fd() as u32, device, place: TCX_INGRESS, flags: BEFORE, ..Link::default() };
    let link = descriptor(LINK_CREATE, &link).map_err(failed("its place in the row"))?;
    let path = CString::new(pin.as_os_str().as_encoded_bytes()).map_err(|error| error.to_string())?;
    let pin = Pin { path: path.as_ptr() as u64, object: link.as_raw_fd() as u32, flags: 0 };
    bpf(OBJECT_PIN, &pin).map(drop).map_err(failed("its pin"))
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use crate::bare;
    use std::fs::File;
    use std::net::UdpSocket;
    use std::process::Command;
    use std::sync::Arc;
    use std::time::{Duration, Instant};
    use vhost::net::VhostNet;
    use vhost::vhost_kern::net::Net;
    use vhost::{VhostBackend, VhostUserMemoryRegionInfo, VringConfigData};
    use virtax_vmm::vm::virtio::tap::Queues;
    use vm_memory::{Bytes, GuestAddress, GuestMemoryBackend, GuestMemoryMmap, GuestMemoryRegion};
    use vmm_sys_util::eventfd::EventFd;

    /// What every program of this server hears that listens for it: "door" from 0.0.0.0 to everybody, port 6767, after the
    /// twelve bytes that vhost-net expects before a frame.
    const FRAME: &[u8] = b"\0\0\0\0\0\0\0\0\0\0\0\0\
        \xff\xff\xff\xff\xff\xff\x02\0\0\0\0\x01\x08\0\
        \x45\0\0\x20\0\0\0\0\x40\x11\x7a\xce\0\0\0\0\xff\xff\xff\xff\
        \x1a\x6f\x1a\x6f\0\x0c\0\0door\0\0\0\0\0\0\0\0\0\0\0\0\0\0";

    /// Sends the frame as a machine does: its monitor has given its transmit queue to vhost-net.
    fn send(tap: &File) {
        let [ring, asked, done, text] = [0_u64, 0x1000, 0x2000, 0x8000];
        let memory = Arc::new(GuestMemoryMmap::<()>::from_ranges(&[(GuestAddress(0), 0x10000)]).expect("memory"));
        let mut part = [0; 16];
        part[..8].copy_from_slice(&text.to_le_bytes());
        part[8..12].copy_from_slice(&(FRAME.len() as u32).to_le_bytes());
        for (what, at) in [(FRAME, text), (&part[..], ring), (&[0, 0, 1, 0, 0, 0], asked)] {
            memory.write_slice(what, GuestAddress(at)).expect("it lies in the memory");
        }
        let region = memory.iter().next().expect("one");
        let region = VhostUserMemoryRegionInfo {
            guest_phys_addr: 0,
            memory_size: region.len(),
            userspace_addr: region.as_ptr().addr() as u64,
            mmap_offset: 0,
            mmap_handle: -1,
        };
        let places = VringConfigData {
            queue_max_size: 256,
            queue_size: 256,
            flags: 0,
            desc_table_addr: ring,
            used_ring_addr: done,
            avail_ring_addr: asked,
            log_addr: None,
        };
        let kick = EventFd::new(0).expect("a bell");
        let machine = Net::new(memory.clone()).expect("/dev/vhost-net");
        machine.set_owner().expect("ours");
        machine.set_features(1 << 32).expect("a machine of today");
        machine.set_mem_table(&[region]).expect("its memory");
        // The second queue of a card is the one that sends.
        machine.set_vring_num(1, 256).expect("its size");
        machine.set_vring_addr(1, &places).expect("its places");
        machine.set_vring_base(1, 0).expect("its beginning");
        machine.set_vring_kick(1, &kick).expect("its bell");
        machine.set_backend(1, Some(tap)).expect("its tap");
        kick.write(1).expect("it rings");
        let since = Instant::now();
        while memory.read_obj::<u16>(GuestAddress(done + 2)).expect("in the memory") != 1 {
            assert!(since.elapsed() < Duration::from_secs(30), "vhost-net does not take the frame");
            std::thread::sleep(Duration::from_millis(1));
        }
    }

    fn ip(words: &str) {
        let done = Command::new("ip").args(words.split(' ')).status().expect("ip runs");
        assert!(done.success(), "ip {words}");
    }

    /// Gives this thread and the programs it starts a network and mounts of their own, and in these no place for pins.
    pub fn alone() {
        let (none, all) = (std::ptr::null(), libc::MS_REC | libc::MS_PRIVATE);
        // SAFETY: a call without memory, and texts that end with a zero.
        unsafe {
            assert_eq!(libc::unshare(libc::CLONE_NEWNET | libc::CLONE_NEWNS), 0, "{}", io::Error::last_os_error());
            assert_eq!(libc::mount(none, c"/".as_ptr(), none, all, none.cast()), 0, "{}", io::Error::last_os_error());
            for _ in 0..8 {
                libc::umount2(PINS.as_ptr(), libc::MNT_DETACH);
            }
        }
        assert!(!Path::new(PIN_DIRECTORY).exists());
    }

    #[test]
    #[ignore = "needs root, /dev/net/tun and /dev/vhost-net"]
    fn this_server_hears_a_machine_at_a_tap_without_a_door_also_when_it_is_down() {
        alone();
        let hears = UdpSocket::bind("0.0.0.0:6767").expect("a place to listen");
        hears.set_read_timeout(Some(Duration::from_millis(300))).expect("a limit");
        let taken = |tap: &str| Queues::open(tap, 1).expect("a monitor takes it");
        let heard = |tap: &Queues| {
            send(&tap.0[0]);
            hears.recv(&mut [0; 64]).is_ok_and(|length| length == 4)
        };
        for tap in ["open", "found"] {
            ip(&format!("tuntap add dev {tap} mode tap multi_queue vnet_hdr"));
        }
        ip("link set dev open up");
        let open = taken("open");
        assert!(heard(&open), "this shows nothing when a tap like any other is not heard");
        ip("link set dev open down");
        assert!(heard(&open), "a tap that is down would be a door too");

        let names = ["found", "made"].map(String::from);
        assert_eq!(bare::taps(&names), names.clone().map(|name| (name, Ok(()))));
        for tap in &names {
            let taken = taken(tap);
            assert!(!heard(&taken), "{tap}");
            fs::remove_file(Path::new(PIN_DIRECTORY).join(DOORS).join(tap)).expect("the door is pinned");
            // Linux takes the door away a little after its name is gone.
            let since = Instant::now();
            while !heard(&taken) {
                assert!(since.elapsed() < Duration::from_secs(30), "{tap}: it was not the door that kept it silent");
            }
        }
        // The door of a tap that is gone is none at the next one of its name.
        assert_eq!(bare::taps(&["again".into()]), [("again".to_owned(), Ok(()))]);
        ip("link del again");
        assert_eq!(bare::taps(&["again".into()]), [("again".to_owned(), Ok(()))]);
        assert!(!heard(&taken("again")), "it has the pin of the tap before it, and no door");

        // Without a door it does not go up, and so its machine does not go on.
        fs::create_dir_all(Path::new(PIN_DIRECTORY).join(DOORS).join("closed/x")).expect("something else at its place");
        let closed = bare::taps(&["closed".into()]);
        let why = closed[0].1.as_ref().expect_err("no door can be put there");
        assert!(why.starts_with("no door at closed"), "{why}");
        let there = Command::new("ip").args(["link", "show", "dev", "closed"]).output().expect("ip runs");
        let there = String::from_utf8_lossy(&there.stdout).into_owned();
        assert!(there.contains("closed") && !there.contains("UP"), "{there}");

        ip("tuntap add dev virtax mode tap multi_queue vnet_hdr");
        ip("link set dev virtax up");
        assert_eq!(bare::taps(&["virtax".into()]), [], "one that is up has virtax's program and needs no door");
        assert!(!Path::new(PIN_DIRECTORY).join(DOORS).join("virtax").exists());
    }
}
