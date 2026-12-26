//! Lets the far ends of connections that came back repeat at once.
//!
//! An end of a TCP connection that has something unanswered waits twice as long after each try. When a machine is back
//! after two seconds, the far end tries again only after three. For each "host unreachable" that quotes its oldest
//! unanswered number, Linux takes one doubling back (RFC 6069), and that number stands in the machine's next packet as
//! the one that it waits for. While a machine says nothing, nobody knows that number, and its far ends wait as before.
//!
//! A message leaves a note in the far end's kernel, which a program there gets when it asks for SO_ERROR. nginx does so
//! before it uses a kept connection again, and would close it. Any ACK takes the note away whose own number is not an old
//! one. So the machine's last ACK is said once more behind each message. The two can change places on the way, so it is
//! said again a little later when the machine has said nothing new since the last message.
//!
//! Nothing here says anything about data, and into a tap nothing is sent. No machine waits for this, and without it
//! everything goes on, only later.

use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::io::{self, Write as _};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::fs::OpenOptionsExt as _;
use std::os::unix::process::CommandExt as _;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};

use crate::known::OWNERS;

/// The switch. Without this file nothing is sent. `tell` in it lets far ends be told.
pub const SWITCH: &str = "/keep/raise/nudge";
/// The connections, for the program that `put` leaves behind, and what that one says. The last line that `put` says itself
/// can be the reason for something, so nothing may come behind it.
const CONNECTIONS: &str = "/run/raise/net-nudge.json";
const SAID: &str = "/run/raise/net-nudge.txt";

/// When a far end is told, counted from the machine's first packet. Each time takes back one doubling. After a silence of
/// two seconds two of them were not enough for each connection, and a fourth one gained nothing.
const TOLD_AT: [Duration; 3] = [Duration::ZERO, Duration::from_millis(1), Duration::from_millis(4)];
/// So long after the last message the machine's last ACK is said once more.
const ONCE_MORE: Duration = Duration::from_millis(10);
/// A machine that had sent several packets repeats only the oldest one, and the far end can have confirmed them all. A packet
/// that ends before that is dropped, and its ACK takes no note away. So when the machine's last packet carried something,
/// its last ACK waits for the far end's answer, which says how far it has got, but no longer than this.
const ANSWER: Duration = Duration::from_millis(200);
/// After this nothing is begun any more, so that there is time to end it.
const MOST: Duration = Duration::from_millis(1500);
/// After this nothing is sent any more, also when this program was held up.
const END: Duration = Duration::from_millis(2000);
/// More connections than this are left to themselves.
const MOST_CONNECTIONS: usize = 4096;

const TCP: u8 = 6;
const ICMP: u8 = 1;
const IPV4: [u8; 2] = [8, 0];
const ETHERNET: usize = 14;
const FIN: u8 = 1;
const SYN: u8 = 2;
const RST: u8 = 4;
const ACK: u8 = 16;
/// The numbers go round. One that is less than this ahead of another one is the newer of the two.
const HALF: u32 = 1 << 31;

/// A connection that came back.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Connection {
    pub tap: String,
    pub machine: SocketAddrV4,
    pub other: SocketAddrV4,
    /// The address and port from which a packet to the other end has to leave this host. For a connection that the machine
    /// opened they are the machine's own, because the kernel's table translates them.
    pub from: SocketAddrV4,
}

/// Whether far ends are told.
pub fn switch(file: &Path) -> Result<bool, String> {
    let words = match fs::read_to_string(file) {
        Ok(words) => words,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(format!("{}: {error}", file.display())),
    };
    match words.trim() {
        "" => Ok(false),
        "tell" => Ok(true),
        _ => Err(format!("{}: it has something else in it than `tell`", file.display())),
    }
}

/// The part of a TCP packet that counts here.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Packet {
    from: SocketAddrV4,
    to: SocketAddrV4,
    /// The number after its last byte, and the one that its sender waits for.
    next: u32,
    waits_for: u32,
    flags: u8,
    window: [u8; 2],
    stamps: Option<[u8; 10]>,
    /// It carries something that has to be answered.
    carries: bool,
}

impl Packet {
    /// Reads what a tap gave: an Ethernet frame of any kind, perhaps without its end.
    fn read(frame: &[u8]) -> Option<Self> {
        let packet = frame.get(ETHERNET..).filter(|_| frame[ETHERNET - 2..ETHERNET] == IPV4)?;
        let two = |at: usize| Some(u16::from_be_bytes(packet.get(at..at + 2)?.try_into().ok()?));
        let four = |at: usize| Some(u32::from_be_bytes(packet.get(at..at + 4)?.try_into().ok()?));
        let head = usize::from(packet.first()? & 15) * 4;
        // TCP sends nothing in parts, and only the first part would have the numbers.
        if packet[0] >> 4 != 4 || head < 20 || two(6)? & 0x3fff != 0 || *packet.get(9)? != TCP {
            return None;
        }
        let (of_tcp, flags) = (usize::from(*packet.get(head + 12)? >> 4) * 4, *packet.get(head + 13)?);
        let carried = usize::from(two(2)?).checked_sub(head + of_tcp).filter(|_| of_tcp >= 20)?;
        let counted = u32::try_from(carried).ok()? + u32::from(flags & FIN);
        Some(Self {
            from: SocketAddrV4::new(four(12)?.into(), two(head)?),
            to: SocketAddrV4::new(four(16)?.into(), two(head + 2)?),
            next: four(head + 4)?.wrapping_add(counted),
            waits_for: four(head + 8)?,
            flags,
            window: two(head + 14)?.to_be_bytes(),
            stamps: stamps(packet.get(head + 20..head + of_tcp)?),
            carries: counted != 0,
        })
    }
}

/// Every Linux drops a frame that is shorter than its head says. So nothing that stands in it counts.
fn is_whole(frame: &[u8], length: usize) -> bool {
    let says = frame.get(ETHERNET + 2..ETHERNET + 4).map(|says| usize::from(u16::from_be_bytes([says[0], says[1]])));
    says.is_some_and(|says| ETHERNET + says <= length)
}

/// The time stamps among the options of TCP.
fn stamps(mut options: &[u8]) -> Option<[u8; 10]> {
    loop {
        match *options {
            [1, ref rest @ ..] => options = rest,
            [8, 10, ..] => return options.get(..10)?.try_into().ok(),
            [kind, length, ..] if kind != 0 && length >= 2 => options = options.get(usize::from(length)..)?,
            _ => return None,
        }
    }
}

/// What is known of a connection since the network is there.
#[derive(Debug)]
struct Talk {
    other: SocketAddrV4,
    from: SocketAddrV4,
    tap: usize,
    /// The machine's last packet, when it came, and when its first one did.
    said: Option<(Packet, Duration)>,
    began: Duration,
    /// How often the other end was told, and when it was the last time.
    told: usize,
    told_at: Duration,
    /// The other end has sent something by itself: it does not wait any more.
    repeated: bool,
    /// The newest number that the other end waits for, and whether it has said one since the machine's last packet.
    confirmed: Option<u32>,
    answered: bool,
    over: bool,
}

impl Talk {
    /// The number for an ACK that the other end does not take for an old one.
    fn newest(&self, said: &Packet) -> u32 {
        self.confirmed.filter(|confirmed| confirmed.wrapping_sub(said.next) < HALF).unwrap_or(said.next)
    }

    /// What comes next, and when.
    fn next(&self) -> Option<(Duration, Step)> {
        let (said, _) = self.said.filter(|_| !self.over)?;
        if self.told == 0 {
            return (!self.repeated && self.began < MOST).then_some((self.began, Step::Tell));
        }
        if self.told < TOLD_AT.len() && !self.repeated {
            return Some((self.began + TOLD_AT[self.told], Step::Tell));
        }
        let wait = if said.carries && !self.answered { ANSWER } else { ONCE_MORE };
        Some((self.told_at + wait, Step::OnceMore))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Step {
    Tell,
    OnceMore,
}

/// A packet that has to be sent now, and to whom.
type Say = (Ipv4Addr, Vec<u8>);

/// What was done, for the log.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Counted {
    pub connections: usize,
    /// Those whose machine has said something.
    pub spoke: usize,
    /// Messages, and ACKs that were said once more.
    pub told: usize,
    pub once_more: usize,
    /// Packets that this Linux did not take.
    pub refused: usize,
}

#[derive(Debug)]
struct Talks {
    taps: Vec<String>,
    talks: Vec<Talk>,
    /// Where the connection between a machine's end and the other one stands.
    places: HashMap<[SocketAddrV4; 2], usize>,
    counted: Counted,
}

impl Talks {
    fn new(connections: Vec<Connection>) -> Self {
        let mut taps = BTreeMap::new();
        let (mut talks, mut places) = (Vec::new(), HashMap::new());
        for Connection { tap, machine, other, from } in connections.into_iter().take(MOST_CONNECTIONS) {
            let next = taps.len();
            let tap = *taps.entry(tap).or_insert(next);
            places.entry([machine, other]).or_insert_with(|| {
                talks.push(Talk {
                    other,
                    from,
                    tap,
                    said: None,
                    began: Duration::ZERO,
                    told: 0,
                    told_at: Duration::ZERO,
                    repeated: false,
                    confirmed: None,
                    answered: false,
                    over: false,
                });
                talks.len() - 1
            });
        }
        let mut names = vec![String::new(); taps.len()];
        taps.into_iter().for_each(|(name, at)| names[at] = name);
        let counted = Counted { connections: talks.len(), ..Counted::default() };
        Self { taps: names, talks, places, counted }
    }

    /// Notes a packet that a tap gave: one of its machine, or one for it.
    fn hear(&mut self, tap: usize, of_machine: bool, frame: &[u8], now: Duration) {
        let Some(packet) = Packet::read(frame) else { return };
        let ends = if of_machine { [packet.from, packet.to] } else { [packet.to, packet.from] };
        let Some(talk) = self.places.get(&ends).map(|at| &mut self.talks[*at]).filter(|talk| talk.tap == tap) else {
            return;
        };
        // Whoever is just opening a connection gives up when it is told that there is no such host.
        talk.over |= packet.flags & (SYN | RST) != 0 || packet.flags & ACK == 0;
        if talk.over {
            return;
        }
        if !of_machine {
            talk.repeated |= packet.carries;
            // Its packets can change places on the way.
            let newer = talk.confirmed.filter(|before| before.wrapping_sub(packet.waits_for) < HALF);
            (talk.confirmed, talk.answered) = (newer.or(Some(packet.waits_for)), true);
            return;
        }
        talk.answered = false;
        if talk.said.replace((packet, now)).is_none() {
            talk.began = now;
            self.counted.spoke += 1;
        }
    }

    /// When there is something to do again.
    fn wakes(&self) -> Option<Duration> {
        self.talks.iter().filter_map(Talk::next).map(|(at, _)| at).min()
    }

    /// Everything that has to be sent by now.
    fn due(&mut self, now: Duration) -> Vec<Say> {
        if now >= END {
            self.talks.iter_mut().for_each(|talk| talk.over = true);
        }
        let mut say = Vec::new();
        for talk in &mut self.talks {
            let Some((_, step)) = talk.next().filter(|(due, _)| *due <= now) else { continue };
            let Some((packet, heard)) = talk.said else { continue };
            if step == Step::Tell {
                (talk.told, talk.told_at) = (talk.told + 1, now);
                self.counted.told += 1;
                say.push((*talk.other.ip(), unreachable(talk, packet.waits_for)));
            } else {
                talk.over = true;
                // A later packet of the machine has taken the note away already, unless it was an old one.
                if heard > talk.told_at && talk.newest(&packet) == packet.next {
                    continue;
                }
            }
            self.counted.once_more += 1;
            say.push((*talk.other.ip(), once_more(talk, &packet)));
        }
        say
    }

    /// Whether a packet of this tap can still change anything.
    fn listens(&self, tap: usize) -> bool {
        self.talks.iter().any(|talk| talk.tap == tap && !talk.over)
    }
}

/// The sum that the heads of IP, TCP and ICMP have. Each part but the last has an even length.
fn sum(parts: &[&[u8]]) -> [u8; 2] {
    let words = parts.iter().flat_map(|part| part.chunks(2));
    let mut all: u32 = words.map(|two| u32::from(two[0]) << 8 | u32::from(*two.get(1).unwrap_or(&0))).sum();
    while all > 0xffff {
        all = (all & 0xffff) + (all >> 16);
    }
    let [_, _, high, low] = (!all).to_be_bytes();
    [high, low]
}

fn ipv4(from: Ipv4Addr, to: Ipv4Addr, protocol: u8, inside: &[u8]) -> Vec<u8> {
    let [high, low] = u16::try_from(20 + inside.len()).unwrap_or(0).to_be_bytes();
    let mut packet = vec![0x45, 0, high, low, 0, 0, 0x40, 0, 64, protocol, 0, 0];
    packet.extend(from.octets().into_iter().chain(to.octets()));
    let sum = sum(&[&packet]);
    packet[10..12].copy_from_slice(&sum);
    packet.extend(inside);
    packet
}

/// An ACK without data. `options` have a length that is a multiple of four.
fn ack(from: SocketAddrV4, to: SocketAddrV4, numbers: [u32; 2], window: [u8; 2], options: &[u8]) -> Vec<u8> {
    let mut segment = [from.port().to_be_bytes(), to.port().to_be_bytes()].concat();
    numbers.iter().for_each(|number| segment.extend(number.to_be_bytes()));
    let head = u8::try_from(20 + options.len()).unwrap_or(0);
    segment.extend([head << 2, ACK, window[0], window[1], 0, 0, 0, 0]);
    segment.extend(options);
    let sum = sum(&[&from.ip().octets(), &to.ip().octets(), &[0, TCP, 0, head], &segment]);
    segment[16..18].copy_from_slice(&sum);
    ipv4(*from.ip(), *to.ip(), TCP, &segment)
}

/// "Host unreachable" for the packet that the other end sent with this number and that was lost.
fn unreachable(talk: &Talk, number: u32) -> Vec<u8> {
    let mut message = vec![3, 1, 0, 0, 0, 0, 0, 0];
    message.extend(ack(talk.other, talk.from, [number, 0], [0; 2], &[]));
    let sum = sum(&[&message]);
    message[2..4].copy_from_slice(&sum);
    ipv4(*talk.from.ip(), *talk.other.ip(), ICMP, &message)
}

/// What the machine's last packet said, without its data and with the number behind everything that was sent.
fn once_more(talk: &Talk, said: &Packet) -> Vec<u8> {
    let options = said.stamps.map_or_else(Vec::new, |stamps| [&[1, 1][..], &stamps].concat());
    ack(talk.from, talk.other, [talk.newest(said), said.waits_for], said.window, &options)
}

fn failed(what: &str) -> String {
    format!("{what}: {}", io::Error::last_os_error())
}

fn socket(family: i32, kind: i32, protocol: i32) -> Result<OwnedFd, String> {
    // SAFETY: only numbers go in, and the descriptor that comes out has no other owner.
    unsafe {
        let fd = libc::socket(family, kind | libc::SOCK_CLOEXEC | libc::SOCK_NONBLOCK, protocol);
        if fd < 0 { Err(failed("a socket")) } else { Ok(OwnedFd::from_raw_fd(fd)) }
    }
}

/// A tap as this host sees it. Nothing is ever sent through it.
struct Tap(OwnedFd);

impl Tap {
    /// virtax' own program on a tap can send a packet on before anybody who asks only for IPv4 has seen it. So this asks
    /// for every kind.
    fn open(name: &str) -> Result<Self, String> {
        const EVERY: u16 = (libc::ETH_P_ALL as u16).to_be();
        let index = fs::read_to_string(format!("/sys/class/net/{name}/ifindex"));
        let index = index.map_err(|error| format!("{name}: {error}"))?;
        let index = index.trim().parse().map_err(|_| format!("{name} has no number"))?;
        // Without a protocol it hears nothing before it is bound to its tap.
        let socket = socket(libc::AF_PACKET, libc::SOCK_RAW, 0)?;
        // SAFETY: all of it are numbers, and zero is one.
        let mut to: libc::sockaddr_ll = unsafe { std::mem::zeroed() };
        to.sll_family = libc::AF_PACKET as u16;
        to.sll_protocol = EVERY;
        to.sll_ifindex = index;
        let length = size_of::<libc::sockaddr_ll>() as libc::socklen_t;
        // SAFETY: the address lives through the call, and its length goes with it.
        if unsafe { libc::bind(socket.as_raw_fd(), (&raw const to).cast(), length) } != 0 {
            return Err(failed(name));
        }
        Ok(Self(socket))
    }

    /// The next frame, cut off behind its heads, and whether it came out of the machine. Nothing of one that is not whole.
    fn hear<'a>(&self, frame: &'a mut [u8]) -> Option<(bool, &'a [u8])> {
        // SAFETY: all of it are numbers, and zero is one.
        let mut from: libc::sockaddr_ll = unsafe { std::mem::zeroed() };
        let mut length = size_of::<libc::sockaddr_ll>() as libc::socklen_t;
        // SAFETY: the kernel writes at most as many bytes as the frame and the address have.
        let got = unsafe {
            let into = frame.as_mut_ptr().cast();
            let flags = libc::MSG_TRUNC; // it says how long the frame is, and not how much of it was read
            libc::recvfrom(self.0.as_raw_fd(), into, frame.len(), flags, (&raw mut from).cast(), &raw mut length)
        };
        let got = usize::try_from(got).ok()?;
        let read = got.min(frame.len());
        let frame = Some(&frame[..read]).filter(|frame| is_whole(frame, got)).unwrap_or_default();
        Some((from.sll_pkttype != libc::PACKET_OUTGOING, frame))
    }
}

/// Sends a whole packet from this host, by the way that its routes say.
fn say(socket: &OwnedFd, to: Ipv4Addr, packet: &[u8]) -> bool {
    // SAFETY: all of it are numbers, and zero is one.
    let mut address: libc::sockaddr_in = unsafe { std::mem::zeroed() };
    address.sin_family = libc::AF_INET as u16;
    address.sin_addr.s_addr = u32::from_ne_bytes(to.octets());
    let length = size_of::<libc::sockaddr_in>() as libc::socklen_t;
    // SAFETY: the packet and the address live through the call, and their lengths go with them.
    let sent = unsafe {
        let packet_at = packet.as_ptr().cast();
        libc::sendto(socket.as_raw_fd(), packet_at, packet.len(), 0, (&raw const address).cast(), length)
    };
    usize::try_from(sent) == Ok(packet.len())
}

/// Listens until everything is said, and for two seconds at most.
fn listen(connections: Vec<Connection>) -> Result<Counted, String> {
    /// So many frames of one tap are read before the others have their turn.
    const AT_ONCE: usize = 64;
    let begun = Instant::now();
    let mut talks = Talks::new(connections);
    let outside = socket(libc::AF_INET, libc::SOCK_RAW, libc::IPPROTO_RAW)?;
    let taps: Vec<_> = talks.taps.iter().map(|name| Tap::open(name)).collect();
    // One that is not there is no reason to leave out the others.
    taps.iter().filter_map(|tap| tap.as_ref().err()).for_each(|why| eprintln!("raise-net: {why}"));
    let mut frame = [0; 256];
    loop {
        let now = begun.elapsed();
        for (to, packet) in talks.due(now) {
            talks.counted.refused += usize::from(!say(&outside, to, &packet));
        }
        let wakes = talks.wakes();
        let listens: Vec<usize> = (0..taps.len()).filter(|tap| taps[*tap].is_ok() && talks.listens(*tap)).collect();
        if listens.is_empty() || wakes.is_none() && now >= MOST {
            return Ok(talks.counted);
        }
        let wait = wakes.unwrap_or(MOST).saturating_sub(begun.elapsed());
        let wait = libc::timespec { tv_sec: wait.as_secs().cast_signed(), tv_nsec: wait.subsec_nanos().into() };
        let ear = |tap: &usize| libc::pollfd {
            fd: taps[*tap].as_ref().map_or(-1, |tap| tap.0.as_raw_fd()),
            events: libc::POLLIN,
            revents: 0,
        };
        let mut ears: Vec<libc::pollfd> = listens.iter().map(ear).collect();
        // SAFETY: the list lives through the call, and its length goes with it.
        let heard =
            unsafe { libc::ppoll(ears.as_mut_ptr(), ears.len() as libc::nfds_t, &raw const wait, std::ptr::null()) };
        if heard < 0 {
            return Err(failed("to wait for the taps"));
        }
        for (_, tap) in ears.iter().zip(listens).filter(|(ear, _)| ear.revents != 0) {
            for _ in 0..AT_ONCE {
                let heard = taps[tap].as_ref().ok().and_then(|tap| tap.hear(&mut frame));
                let Some((of_machine, frame)) = heard else { break };
                talks.hear(tap, of_machine, frame, begun.elapsed());
            }
        }
    }
}

/// Leaves a program behind that listens. Nothing on the way of a machine waits for it.
pub fn start(connections: &[Connection]) -> Result<(), String> {
    let new = |path: &str| {
        let file = fs::File::options().write(true).create_new(true).mode(OWNERS).open(path);
        file.map_err(|error| format!("{path}: {error}"))
    };
    let text = serde_json::to_string(connections).map_err(|error| error.to_string())?;
    new(CONNECTIONS)?.write_all(text.as_bytes()).map_err(|error| format!("{CONNECTIONS}: {error}"))?;
    let said = new(SAID)?;
    let too = said.try_clone().map_err(|error| format!("{SAID}: {error}"))?;
    // By its name it cannot be found any more once the server's own drive is the root. A group of its own, because the
    // one of `put` is ended when `put` takes too long.
    let mut program = Command::new("/proc/self/exe");
    program.args(["nudge", CONNECTIONS]).stdin(Stdio::null()).stdout(said).stderr(too).process_group(0);
    program.spawn().map(drop).map_err(|error| format!("the program that listens: {error}"))
}

/// Does what the file says, once: the file is gone from the beginning.
pub fn run(file: &Path) -> Result<Counted, String> {
    let failed = |error: io::Error| format!("{}: {error}", file.display());
    let connections = fs::read(file).map_err(failed)?;
    fs::remove_file(file).map_err(failed)?;
    listen(serde_json::from_slice(&connections).map_err(|error| format!("{}: {error}", file.display()))?)
}

#[cfg(test)]
mod tests {
    use super::*;

    const MACHINE: SocketAddrV4 = SocketAddrV4::new(Ipv4Addr::new(10, 64, 0, 2), 8080);
    const OTHER: SocketAddrV4 = SocketAddrV4::new(Ipv4Addr::new(198, 51, 100, 9), 40000);
    const PUBLIC: SocketAddrV4 = SocketAddrV4::new(Ipv4Addr::new(203, 0, 113, 7), 31080);
    /// A segment that Linux 6.18.58 could not lead on, and what it said to the sender ("ip route add unreachable").
    const LOST: &str = "4500003f000040004006d474c6336409cb0071079c40796889abcdef01234567801801f65b8b00000101080a0a0b0c0d01020304\
                        7175657374696f6e20370a";
    const OF_LINUX: &str = "45c0005b16d10000400176d3c0000201c633640903016375000000004500003f000040004006d474c6336409cb007107\
                            9c40796889abcdef01234567801801f65b8b00000101080a0a0b0c0d010203047175657374696f6e20370a";

    fn ms(number: u64) -> Duration {
        Duration::from_millis(number)
    }

    fn bytes(hex: &str) -> Vec<u8> {
        (0..hex.len()).step_by(2).map(|at| u8::from_str_radix(&hex[at..at + 2], 16).expect("two digits")).collect()
    }

    fn talks() -> Talks {
        Talks::new(vec![Connection { tap: "one".to_owned(), machine: MACHINE, other: OTHER, from: PUBLIC }])
    }

    /// A frame with these flags, data and options.
    fn frame(from: SocketAddrV4, to: SocketAddrV4, flags: u8, options: &[u8], data: &[u8]) -> Vec<u8> {
        let mut packet = ack(from, to, [1000, 2000], [1, 2], options);
        packet[33] = flags;
        packet.extend(data);
        let length = u16::try_from(packet.len()).expect("short").to_be_bytes();
        packet[2..4].copy_from_slice(&length);
        [&[0; 12][..], &IPV4, &packet].concat()
    }

    fn of_machine(flags: u8, data: &[u8]) -> Vec<u8> {
        frame(MACHINE, OTHER, flags, &[], data)
    }

    fn of_other(flags: u8, data: &[u8]) -> Vec<u8> {
        frame(OTHER, MACHINE, flags, &[], data)
    }

    /// The same frame with these numbers: its own, and the one that its sender waits for.
    fn numbered(mut frame: Vec<u8>, own: u32, waits_for: u32) -> Vec<u8> {
        frame[38..42].copy_from_slice(&own.to_be_bytes());
        frame[42..46].copy_from_slice(&waits_for.to_be_bytes());
        frame
    }

    /// Everything that is said from here on, with its time.
    fn rest(talks: &mut Talks) -> Vec<(Duration, Say)> {
        let mut said = Vec::new();
        while let Some(at) = talks.wakes() {
            assert!(said.len() < 100 && at < MOST + ms(1000), "it does not end");
            said.extend(talks.due(at).into_iter().map(|say| (at, say)));
        }
        said
    }

    fn is_told((to, packet): &Say) -> bool {
        to == OTHER.ip() && packet[9] == ICMP
    }

    #[test]
    fn a_frame_is_read_whole_or_not_at_all() {
        let stamps = [1, 1, 8, 10, 1, 2, 3, 4, 5, 6, 7, 8];
        let good = frame(MACHINE, OTHER, ACK | 8, &stamps, b"answer");
        let read = Packet::read(&good).expect("it is one");
        assert_eq!((read.from, read.to, read.next, read.waits_for, read.window), (MACHINE, OTHER, 1006, 2000, [1, 2]));
        assert_eq!((read.stamps, read.carries), (Some([8, 10, 1, 2, 3, 4, 5, 6, 7, 8]), true));
        // A tap gives long frames without their end. The heads alone are enough.
        let heads = ETHERNET + 20 + 32;
        for cut in 0..good.len() {
            assert_eq!(Packet::read(&good[..cut]), (cut >= heads).then_some(read), "{cut} bytes");
        }
        let end = Packet::read(&of_machine(ACK | FIN, b"")).expect("it is one");
        assert_eq!((end.next, end.carries), (1001, true), "the end of a connection counts as one byte");
        assert!(!Packet::read(&of_machine(ACK, b"")).expect("it is one").carries);
        for (what, at, byte) in [
            ("another kind of frame", 13, 6),
            ("IPv6", 14, 0x65),
            ("a head that is too short", 14, 0x44),
            ("a part of a packet", 21, 1),
            ("UDP", 23, 17),
            ("a head of TCP that is too short", 46, 4 << 4),
            ("a head of TCP behind the end", 46, 15 << 4),
        ] {
            let mut other = good.clone();
            other[at] = byte;
            assert_eq!(Packet::read(&other), None, "{what}");
        }
    }

    #[test]
    fn options_that_are_broken_end_the_search() {
        for options in
            [&[][..], &[0, 8, 10], &[2], &[2, 0, 0], &[2, 1], &[2, 200, 1], &[8, 10, 1], &[8, 4, 1, 1], &[1, 1]]
        {
            assert_eq!(stamps(options), None, "{options:?}");
        }
        assert!(stamps(&[2, 4, 5, 180, 4, 2, 8, 10, 1, 2, 3, 4, 5, 6, 7, 8]).is_some(), "behind other ones");
    }

    #[test]
    fn a_message_says_what_linux_says() {
        let (lost, of_linux) = (bytes(LOST), bytes(OF_LINUX));
        let talks = talks();
        let ours = unreachable(&talks.talks[0], 0x89ab_cdef);
        assert_eq!(ours[20..22], of_linux[20..22], "its kind");
        assert_eq!(ours[24..28], of_linux[24..28], "nothing more");
        // Of the packet that it is about: protocol, addresses, ports and number. A receiver looks at nothing else.
        for (what, part) in [("protocol", 37..38), ("addresses", 40..48), ("ports and number", 48..56)] {
            assert_eq!(ours[part.clone()], of_linux[part.clone()], "{what}");
            assert_eq!(ours[part.clone()], lost[part.start - 28..part.end - 28], "{what} of the packet itself");
        }
        assert_eq!((ours[9], &ours[12..20]), (ICMP, &[203, 0, 113, 7, 198, 51, 100, 9][..]));
        for (whose, packet) in [("ours", &ours), ("that of Linux", &of_linux)] {
            assert_eq!(usize::from(packet[2]) << 8 | usize::from(packet[3]), packet.len(), "{whose}");
            for part in [&packet[..20], &packet[20..], &packet[28..48]] {
                assert_eq!(sum(&[part]), [0, 0], "{whose}");
            }
        }
    }

    #[test]
    fn a_far_end_is_told_some_times_and_then_no_note_stays() {
        let mut talks = talks();
        talks.hear(0, true, &of_machine(ACK, b"answer"), ms(30));
        talks.hear(0, false, &numbered(of_other(ACK, b""), 2000, 1006), ms(31));
        // What the machine has said without its data: the same place behind the data, and the same number that it waits for.
        let last_ack = (*OTHER.ip(), ack(PUBLIC, OTHER, [1006, 2000], [1, 2], &[]));
        let message = (*OTHER.ip(), unreachable(&talks.talks[0], 2000));
        let mut wanted = Vec::new();
        for at in TOLD_AT.map(|after| ms(30) + after) {
            wanted.extend([(at, message.clone()), (at, last_ack.clone())]);
        }
        wanted.push((ms(30) + TOLD_AT[TOLD_AT.len() - 1] + ONCE_MORE, last_ack));
        assert_eq!(rest(&mut talks), wanted, "behind each message its ACK, and one at the end");
        let acks = TOLD_AT.len() + 1;
        let done = Counted { connections: 1, spoke: 1, told: TOLD_AT.len(), once_more: acks, ..Counted::default() };
        assert_eq!((talks.counted, talks.listens(0)), (done, false));
    }

    #[test]
    fn a_far_end_that_repeats_is_told_no_more() {
        for (what, frame, stops) in [
            ("data", of_other(ACK, b"question"), true),
            ("its end", of_other(ACK | FIN, b""), true),
            ("an ACK alone", of_other(ACK, b""), false),
        ] {
            let mut before = talks();
            before.hear(0, false, &frame, ms(10));
            before.hear(0, true, &of_machine(ACK, b""), ms(11));
            assert_eq!(rest(&mut before).is_empty(), stops, "{what} before the machine");

            let mut after = talks();
            after.hear(0, true, &of_machine(ACK, b""), ms(10));
            assert_eq!(after.due(ms(10)).len(), 2);
            after.hear(0, false, &frame, ms(11));
            let said = rest(&mut after);
            assert_eq!(said.iter().filter(|(_, say)| is_told(say)).count(), if stops { 0 } else { TOLD_AT.len() - 1 });
            assert!(said.last().is_some_and(|(_, say)| !is_told(say)), "{what}: the note would stay");
        }
    }

    #[test]
    fn an_ack_is_not_said_once_more_when_the_machine_has_spoken_since() {
        let mut talks = talks();
        talks.hear(0, true, &of_machine(ACK, b""), ms(10));
        while talks.counted.told < TOLD_AT.len() {
            let at = talks.wakes().expect("not yet done");
            talks.due(at);
        }
        talks.hear(0, true, &of_machine(ACK, b"more"), ms(10) + TOLD_AT[TOLD_AT.len() - 1] + ms(1));
        assert_eq!(rest(&mut talks), []);
        assert_eq!((talks.counted.once_more, talks.listens(0)), (TOLD_AT.len(), false), "only behind the messages");
    }

    /// A far end drops a packet that ends before what it has confirmed, and does not look at its ACK.
    #[test]
    fn the_last_ack_is_never_an_old_one() {
        let top = u32::MAX;
        for (what, flags, data, own, confirmed, wanted) in [
            ("an ACK alone", ACK, &b""[..], 1000, 1000, 1000),
            ("data", ACK, b"answer", 1000, 1006, 1006),
            ("the end", ACK | FIN, b"", 1000, 1001, 1001),
            ("data and the end", ACK | FIN, b"answer", 1000, 1007, 1007),
            ("the oldest of several packets", ACK, b"answer", 1000, 5000, 5000),
            ("data that never arrived", ACK, b"answer", 1000, 1000, 1006),
            ("the oldest of several, past the last number", ACK, b"answer", top - 9, 20, 20),
            ("data that never arrived, past the last number", ACK, b"answer", top - 2, top - 2, 3),
        ] {
            let mut talks = talks();
            talks.hear(0, true, &numbered(of_machine(flags, data), own, 2000), ms(10));
            talks.hear(0, false, &numbered(of_other(ACK, b""), 2000, confirmed), ms(11));
            let (at, last) = rest(&mut talks).pop().expect("something");
            assert_eq!(last, (*OTHER.ip(), ack(PUBLIC, OTHER, [wanted, 2000], [1, 2], &[])), "{what}");
            assert_eq!(at, ms(10) + TOLD_AT[TOLD_AT.len() - 1] + ONCE_MORE, "{what}");
        }
    }

    #[test]
    fn the_last_ack_waits_until_the_far_end_says_how_far_it_has_got() {
        let last = |talks: &mut Talks| rest(talks).pop().expect("something");
        let told_at = ms(10) + TOLD_AT[TOLD_AT.len() - 1];
        let mut silent = talks();
        silent.hear(0, true, &of_machine(ACK, b"answer"), ms(10));
        let at_last = (*OTHER.ip(), ack(PUBLIC, OTHER, [1006, 2000], [1, 2], &[]));
        assert_eq!(last(&mut silent), (told_at + ANSWER, at_last), "but not for ever");

        let mut far = talks();
        far.hear(0, true, &of_machine(ACK, b"answer"), ms(10));
        while far.counted.told < TOLD_AT.len() {
            let at = far.wakes().expect("not yet done");
            far.due(at);
        }
        assert_eq!(far.due(told_at + ms(80)), []);
        far.hear(0, false, &numbered(of_other(ACK, b""), 2000, 5000), told_at + ms(81));
        let at_once = (*OTHER.ip(), ack(PUBLIC, OTHER, [5000, 2000], [1, 2], &[]));
        assert_eq!(far.due(told_at + ms(81)), [at_once]);
        assert!(!far.listens(0));

        // A machine that repeats an old packet after the last message takes no note away.
        let mut again = talks();
        again.hear(0, true, &of_machine(ACK, b"answer"), ms(10));
        again.hear(0, false, &numbered(of_other(ACK, b""), 2000, 5000), ms(11));
        while again.counted.told < TOLD_AT.len() {
            let at = again.wakes().expect("not yet done");
            again.due(at);
        }
        again.hear(0, true, &of_machine(ACK, b"answer"), told_at + ms(1));
        again.hear(0, false, &numbered(of_other(ACK, b""), 2000, 5000), told_at + ms(2));
        assert_eq!((last(&mut again).0, again.counted.once_more), (told_at + ONCE_MORE, TOLD_AT.len() + 1));
    }

    #[test]
    fn everything_is_over_after_two_seconds() {
        assert!(
            MOST + TOLD_AT[TOLD_AT.len() - 1] + ANSWER + ms(250) < END,
            "some time is left for a program that is held up"
        );
        assert_eq!(END, ms(2000));
        for already in [0, 1, TOLD_AT.len()] {
            let mut talks = talks();
            talks.hear(0, true, &of_machine(ACK, b""), MOST - ms(1));
            while talks.counted.told < already {
                let at = talks.wakes().expect("not yet done");
                talks.due(at);
            }
            assert!(talks.wakes().is_some());
            assert_eq!(talks.due(END), [], "after {already} messages");
            assert_eq!((talks.wakes(), talks.listens(0)), (None, false));
        }
    }

    #[test]
    fn a_frame_that_is_shorter_than_its_head_says_does_not_count() {
        let frame = of_machine(ACK, b"answer");
        assert!(is_whole(&frame, frame.len()) && is_whole(&frame, frame.len() + 20), "a short one is filled up");
        assert!(is_whole(&frame[..40], frame.len()), "only a part of it was read");
        assert!(!is_whole(&frame, frame.len() - 1));
        assert!(!is_whole(&frame[..ETHERNET + 3], frame.len()) && !is_whole(&[], 0));
    }

    #[test]
    fn an_older_answer_of_the_far_end_does_not_count() {
        for (newest, older) in [(5000, 1000), (20, u32::MAX - 9)] {
            let mut talks = talks();
            talks.hear(0, true, &numbered(of_machine(ACK, b"answer"), older, 2000), ms(10));
            for confirmed in [older, newest, older] {
                talks.hear(0, false, &numbered(of_other(ACK, b""), 2000, confirmed), ms(11));
            }
            let (_, last) = rest(&mut talks).pop().expect("something");
            assert_eq!(last, (*OTHER.ip(), ack(PUBLIC, OTHER, [newest, 2000], [1, 2], &[])));
        }
    }

    #[test]
    fn a_message_has_the_newest_number() {
        let mut talks = talks();
        talks.hear(0, true, &of_machine(ACK, b""), ms(10));
        talks.due(ms(10));
        let mut newer = of_machine(ACK, b"");
        newer[42..46].copy_from_slice(&7777_u32.to_be_bytes());
        talks.hear(0, true, &newer, ms(10));
        let (_, second) = rest(&mut talks).swap_remove(0);
        assert_eq!(second, (*OTHER.ip(), unreachable(&talks.talks[0], 7777)));
    }

    #[test]
    fn while_a_machine_says_nothing_its_far_end_is_told_nothing() {
        let mut talks = talks();
        assert_eq!((talks.wakes(), talks.due(ms(1000))), (None, vec![]));
        talks.hear(0, false, &of_other(ACK, b""), ms(1001));
        assert_eq!(rest(&mut talks), [], "nor when only the far end speaks");
        assert!(talks.listens(0), "it is still waited for");
        assert_eq!(talks.counted, Counted { connections: 1, ..Counted::default() });
    }

    #[test]
    fn whoever_opens_or_breaks_off_a_connection_is_told_nothing() {
        for (what, flags) in
            [("opens", SYN), ("opens", SYN | ACK), ("breaks off", RST), ("breaks off", RST | ACK), ("neither", 0)]
        {
            for of_machine in [true, false] {
                let frame = |flags| if of_machine { self::of_machine(flags, b"") } else { of_other(flags, b"") };
                let mut before = talks();
                before.hear(0, of_machine, &frame(flags), ms(10));
                assert_eq!(rest(&mut before), [], "{what} {of_machine}");
                let mut after = talks();
                after.hear(0, true, &self::of_machine(ACK, b""), ms(10));
                assert_eq!(after.due(ms(10)).len(), 2);
                after.hear(0, of_machine, &frame(flags), ms(11));
                assert_eq!(rest(&mut after), [], "{what} {of_machine}, in the middle");
            }
        }
    }

    #[test]
    fn a_connection_that_is_not_in_the_list_is_left_alone() {
        let elsewhere = |end: SocketAddrV4, port| SocketAddrV4::new(*end.ip(), port);
        let mut talks = talks();
        for (what, tap, from, to) in [
            ("another port of the machine", 0, elsewhere(MACHINE, 22), OTHER),
            ("another port there", 0, MACHINE, elsewhere(OTHER, 40001)),
            ("another far end", 0, MACHINE, PUBLIC),
            ("the other way round", 0, OTHER, MACHINE),
            ("another machine's tap", 1, MACHINE, OTHER),
        ] {
            talks.hear(tap, true, &frame(from, to, ACK, &[], b""), ms(10));
            assert_eq!(rest(&mut talks), [], "{what}");
        }
        assert_eq!(talks.counted, Counted { connections: 1, ..Counted::default() });
        talks.hear(0, true, &of_machine(ACK, b""), ms(10));
        assert!(!rest(&mut talks).is_empty(), "the right one is heard");
    }

    #[test]
    fn nothing_is_begun_when_the_time_is_over() {
        let mut late = talks();
        late.hear(0, true, &of_machine(ACK, b""), MOST);
        assert_eq!(rest(&mut late), []);
        // What was begun in time comes to its end.
        let mut just = talks();
        just.hear(0, true, &of_machine(ACK, b""), MOST - ms(1));
        assert_eq!(rest(&mut just).len(), 2 * TOLD_AT.len() + 1);
    }

    /// Whatever comes in whatever order: for each connection at most as many messages as there are times and one ACK more
    /// than that, and nothing to an address that has none.
    #[test]
    fn it_is_never_a_flood() {
        let mut seed = 1_u64;
        let mut chance = |most: u64| {
            seed = seed.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
            (seed >> 33) % most
        };
        let other = |number: u8| SocketAddrV4::new(Ipv4Addr::new(198, 51, 100, number), 40000);
        let tap = |number: u8| usize::from(number % 3);
        let (mut told, mut once_more) = (0, 0);
        for _ in 0..200 {
            let connections = (0..20).map(|number| Connection {
                tap: format!("tap {}", tap(number)),
                machine: MACHINE,
                other: other(number),
                from: PUBLIC,
            });
            let mut talks = Talks::new(connections.collect());
            let mut sent: BTreeMap<(Ipv4Addr, u8), usize> = BTreeMap::new();
            for step in 0..300 {
                let now = ms(step);
                // One in five is of a connection that is not in the list.
                let number = u8::try_from(chance(25)).expect("small");
                let flags = [ACK, ACK, ACK, ACK, ACK | FIN, RST][usize::try_from(chance(6)).expect("small")];
                let (of_machine, data) =
                    (chance(2) == 0, [&b""[..], b"data"][usize::try_from(chance(2)).expect("small")]);
                let ends = if of_machine { [MACHINE, other(number)] } else { [other(number), MACHINE] };
                if chance(3) == 0 {
                    talks.hear(tap(number), of_machine, &frame(ends[0], ends[1], flags, &[], data), now);
                }
                for (to, packet) in talks.due(now) {
                    *sent.entry((to, packet[9])).or_default() += 1;
                }
            }
            for ((to, kind), times) in sent {
                assert!(to.octets()[..3] == [198, 51, 100] && to.octets()[3] < 20, "{to} has no connection");
                let (all, most) =
                    if kind == ICMP { (&mut told, TOLD_AT.len()) } else { (&mut once_more, TOLD_AT.len() + 1) };
                assert!(times <= most, "{times} of kind {kind} to {to}");
                *all += times;
            }
        }
        assert!(told > 1000 && once_more > 100, "it shows nothing: {told}, {once_more}");
    }

    #[test]
    fn a_connection_that_stands_twice_in_the_list_counts_once() {
        let one = Connection { tap: "one".to_owned(), machine: MACHINE, other: OTHER, from: PUBLIC };
        let mut talks = Talks::new(vec![one.clone(), one]);
        talks.hear(0, true, &of_machine(ACK, b""), ms(10));
        assert_eq!((talks.counted.connections, rest(&mut talks).len()), (1, 2 * TOLD_AT.len() + 1));
    }

    #[test]
    fn without_a_word_nothing_is_sent() {
        let file = std::env::temp_dir().join(format!("raise-net-nudge-{}", std::process::id()));
        assert_eq!(switch(&file), Ok(false), "no file");
        for (words, wanted) in [("", false), ("\n", false), ("tell", true), ("tell\n", true)] {
            fs::write(&file, words).expect("written");
            assert_eq!(switch(&file), Ok(wanted), "{words:?}");
        }
        for words in ["on", "tell tell", "tell ask"] {
            fs::write(&file, words).expect("written");
            assert!(switch(&file).is_err(), "{words:?}");
        }
        fs::remove_file(&file).expect("removed");
    }
}
