//! A strict machine's frames: a vmm that ends in the middle of the write
//! that sends one, and the tap from outside, frame by frame.

use std::collections::HashMap;
use std::fs::File;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tonic::transport::Channel;
use virtax_vmm::proto::gate::gate_client::GateClient;
use virtax_vmm::proto::gate::{LookRequest, OpenRequest, Standing, Upto};

use crate::crash::{Frozen, Traced, read, registers_of, threads, traced, waited};

/// The thread that sends a strict machine's frames, by its name.
const SENDS: &str = "virtax-net-held";
/// What comes before each frame on its way to the tap.
const HEADER: usize = 12;
const LARGEST: usize = HEADER + 65_535 + 14;
const PATIENCE: Duration = Duration::from_secs(20);

/// Where a vmm that sends a frame ends.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Edge {
    /// At the entry of its write: the frame has not left.
    Before,
    /// At the return: it has.
    After,
}

/// A vmm whose sending thread stands at an edge of one write to the tap.
pub struct Sending {
    of: Traced,
    pub frame: Vec<u8>,
}

impl Sending {
    pub fn at(process: u32, edge: Edge) -> Self {
        let process = libc::pid_t::try_from(process).unwrap();
        let named = |thread: &libc::pid_t| {
            std::fs::read_to_string(format!("/proc/{process}/task/{thread}/comm"))
                .is_ok_and(|name| name.trim_end() == SENDS)
        };
        let sending: Vec<_> = threads(process).into_iter().filter(named).collect();
        assert!(!sending.is_empty(), "no thread is named {SENDS}");
        let memory = File::open(format!("/proc/{process}/mem")).unwrap();
        let mut of = Traced {
            process,
            threads: Vec::new(),
        };
        let seen = libc::PTRACE_O_TRACESYSGOOD.cast_unsigned() as usize;
        for thread in sending {
            traced(libc::PTRACE_SEIZE, thread, 0, seen);
            of.threads.push(thread);
            traced(libc::PTRACE_INTERRUPT, thread, 0, 0);
            waited(thread);
            traced(libc::PTRACE_SYSCALL, thread, 0, 0);
        }
        let since = Instant::now();
        loop {
            assert!(since.elapsed() < PATIENCE, "no frame is sent");
            for &thread in &of.threads.clone() {
                let mut status = 0;
                // SAFETY: `status` is a valid place for the answer.
                let is =
                    unsafe { libc::waitpid(thread, &raw mut status, libc::__WALL | libc::WNOHANG) };
                if is != thread {
                    continue;
                }
                assert!(libc::WIFSTOPPED(status), "the vmm ended: {status:#x}");
                let signal = libc::WSTOPSIG(status);
                if signal == libc::SIGTRAP | 0x80
                    && let Some(frame) = sends(process, thread, &memory, edge)
                {
                    // The others stop as they come.
                    for &other in of.threads.iter().filter(|it| **it != thread) {
                        traced(libc::PTRACE_INTERRUPT, other, 0, 0);
                        waited(other);
                    }
                    return Self { of, frame };
                }
                let own = status >> 16 == 0 && signal != libc::SIGTRAP | 0x80;
                let signal = usize::try_from(if own { signal } else { 0 }).unwrap();
                traced(libc::PTRACE_SYSCALL, thread, 0, signal);
            }
            std::thread::yield_now();
        }
    }

    /// Stops the rest of the vmm too.
    pub fn freeze(self) -> Frozen {
        Frozen::with(self.of)
    }
}

/// The frame, when the thread stands at `edge` of a write to a tap.
fn sends(process: libc::pid_t, thread: libc::pid_t, memory: &File, edge: Edge) -> Option<Vec<u8>> {
    let registers = registers_of(thread);
    let to = std::fs::read_link(format!("/proc/{process}/fd/{}", registers.rdi));
    let answer = registers.rax.cast_signed();
    let enters = answer == -i64::from(libc::ENOSYS);
    let length = usize::try_from(registers.rdx).unwrap();
    let here = registers.orig_rax.cast_signed() == libc::SYS_write
        && to.is_ok_and(|to| to == std::path::Path::new("/dev/net/tun"))
        && match edge {
            Edge::Before => enters,
            Edge::After => answer == length as i64,
        };
    here.then(|| read(memory, registers.rsi, length)[HEADER..].to_vec())
}

/// Each frame that a machine's tap took from its vmm, and how often.
pub struct Tap {
    each: Arc<Mutex<HashMap<Vec<u8>, u64>>>,
    /// How many frames were read here, those that go to the machine too.
    read: Arc<AtomicU64>,
    /// How many the kernel had for this to read, and how many it left out.
    shown: Mutex<(u64, u64)>,
    socket: Arc<OwnedFd>,
    ends: Arc<AtomicBool>,
}

impl Tap {
    pub fn watch(name: &str) -> Self {
        let all = u16::try_from(libc::ETH_P_ALL).unwrap().to_be();
        let index = std::fs::read_to_string(format!("/sys/class/net/{name}/ifindex")).unwrap();
        // SAFETY: plain calls whose pointers are to values that outlive them.
        let socket = unsafe {
            let socket = libc::socket(libc::AF_PACKET, libc::SOCK_RAW, 0);
            assert!(socket >= 0, "{}", std::io::Error::last_os_error());
            let socket = OwnedFd::from_raw_fd(socket);
            let room: libc::c_int = 256 << 20;
            let wait = libc::timeval {
                tv_sec: 0,
                tv_usec: 50_000,
            };
            set(&socket, libc::SOL_SOCKET, libc::SO_RCVBUFFORCE, &room);
            set(&socket, libc::SOL_SOCKET, libc::SO_RCVTIMEO, &wait);
            let mut at: libc::sockaddr_ll = std::mem::zeroed();
            at.sll_family = libc::AF_PACKET as u16;
            at.sll_protocol = all;
            at.sll_ifindex = index.trim().parse().unwrap();
            let length = size_of_val(&at) as libc::socklen_t;
            let bound = libc::bind(socket.as_raw_fd(), (&raw const at).cast(), length);
            assert_eq!(bound, 0, "{}", std::io::Error::last_os_error());
            Arc::new(socket)
        };
        let each: Arc<Mutex<HashMap<Vec<u8>, u64>>> = Arc::default();
        let (read, ends) = (Arc::<AtomicU64>::default(), Arc::<AtomicBool>::default());
        std::thread::spawn({
            let (socket, each) = (socket.clone(), each.clone());
            let (read, ends) = (read.clone(), ends.clone());
            move || {
                let mut frame = vec![0; LARGEST];
                while !ends.load(Ordering::Relaxed) {
                    // SAFETY: both places are this thread's own and as long as is said.
                    let (length, from) = unsafe {
                        let mut from: libc::sockaddr_ll = std::mem::zeroed();
                        let mut size = size_of_val(&from) as libc::socklen_t;
                        let length = libc::recvfrom(
                            socket.as_raw_fd(),
                            frame.as_mut_ptr().cast(),
                            frame.len(),
                            0,
                            (&raw mut from).cast(),
                            &raw mut size,
                        );
                        (length, from)
                    };
                    // What goes to the machine passes here too.
                    let Ok(length) = usize::try_from(length) else {
                        continue;
                    };
                    if from.sll_pkttype != libc::PACKET_OUTGOING {
                        let frame = frame[..length].to_vec();
                        *each.lock().unwrap().entry(frame).or_default() += 1;
                    }
                    read.fetch_add(1, Ordering::Release);
                }
            }
        });
        let shown = Mutex::default();
        Self {
            each,
            read,
            shown,
            socket,
            ends,
        }
    }

    /// Waits until every frame that passed the tap before this was asked is
    /// counted: on a busy computer they are read a good while later.
    pub fn catch_up(&self) {
        let (shown, _) = self.shown();
        let since = Instant::now();
        while self.read.load(Ordering::Acquire) < shown {
            assert!(since.elapsed() < PATIENCE, "the tap's frames are not read");
            std::thread::sleep(Duration::from_millis(1));
        }
    }

    /// How often the tap took this very frame.
    pub fn took(&self, frame: &[u8]) -> u64 {
        self.each.lock().unwrap().get(frame).copied().unwrap_or(0)
    }

    pub fn all(&self) -> u64 {
        self.each.lock().unwrap().values().sum()
    }

    /// The frames of the machine's connections that the tap took more than
    /// once, each in a few words, and how many more there were that have no
    /// number of their own. Linux numbers each segment that a connection of
    /// its own sends (the identity of IPv4), also when it sends the same bytes
    /// again. When it refuses one that it does not know, as each fresh machine
    /// is asked for the connection of the one before it, that number is 0, and
    /// two such answers can be alike. So one of these that the vmm itself sent
    /// twice is not seen here.
    pub fn twice(&self) -> (Vec<String>, usize) {
        let ipv4 = |frame: &[u8]| frame.get(12..14) == Some(&[8, 0]);
        let word = |frame: &[u8], at: usize| u16::from_be_bytes([frame[at], frame[at + 1]]);
        let each = self.each.lock().unwrap();
        let more = each
            .iter()
            .filter(|(frame, times)| ipv4(frame) && **times > 1);
        let (numbered, others): (Vec<_>, Vec<_>) =
            more.partition(|(frame, _)| word(frame, 18) != 0);
        let said = numbered.iter().map(|(frame, times)| {
            format!(
                "{times} times {} bytes with the number {}: {:02x?}",
                frame.len(),
                word(frame, 18),
                &frame[14..frame.len().min(74)],
            )
        });
        (said.collect(), others.len())
    }

    /// How many frames passed that nothing here could read.
    pub fn missed(&self) -> u64 {
        self.shown().1
    }

    /// The kernel counts them anew each time it is asked.
    fn shown(&self) -> (u64, u64) {
        let mut shown = self.shown.lock().unwrap();
        // SAFETY: a tpacket_stats is plain numbers, and its length is said.
        unsafe {
            let mut counts: libc::tpacket_stats = std::mem::zeroed();
            let mut size = size_of_val(&counts) as libc::socklen_t;
            let asked = libc::getsockopt(
                self.socket.as_raw_fd(),
                libc::SOL_PACKET,
                libc::PACKET_STATISTICS,
                (&raw mut counts).cast(),
                &raw mut size,
            );
            assert_eq!(asked, 0, "{}", std::io::Error::last_os_error());
            shown.0 += u64::from(counts.tp_packets - counts.tp_drops);
            shown.1 += u64::from(counts.tp_drops);
        }
        *shown
    }
}

impl Drop for Tap {
    fn drop(&mut self) {
        self.ends.store(true, Ordering::Relaxed);
    }
}

/// # Safety
/// `value` has to be what `option` takes.
unsafe fn set<T>(socket: &OwnedFd, level: libc::c_int, option: libc::c_int, value: &T) {
    let length = size_of::<T>() as libc::socklen_t;
    // SAFETY: the value outlives the call, and its length is said.
    let done = unsafe {
        libc::setsockopt(
            socket.as_raw_fd(),
            level,
            option,
            (&raw const *value).cast(),
            length,
        )
    };
    assert_eq!(done, 0, "{}", std::io::Error::last_os_error());
}

/// Lets each frame leave as soon as it waits, for as long as the vmm lives,
/// as the saver does once a save is agreed.
pub fn open(mut gate: GateClient<Channel>, owner: u64) {
    tokio::spawn(async move {
        while let Ok(standing) = gate.look(LookRequest {}).await {
            let upto: Vec<_> = standing
                .into_inner()
                .lanes
                .into_iter()
                .filter(|lane| lane.waiting_to > lane.open_to)
                .map(|lane| Upto {
                    net: lane.net,
                    queue: lane.queue,
                    place: lane.waiting_to,
                })
                .collect();
            if !upto.is_empty() && gate.open(OpenRequest { owner, upto }).await.is_err() {
                return;
            }
            tokio::time::sleep(Duration::from_micros(300)).await;
        }
    });
}

pub async fn standing(gate: &mut GateClient<Channel>) -> Standing {
    gate.look(LookRequest {}).await.unwrap().into_inner()
}
