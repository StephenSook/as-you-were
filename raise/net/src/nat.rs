//! The connections that machines opened to the outside.
//!
//! They leave under the server's own address, and only the kernel's connection table knows which machine an answer is
//! for. It dies with the Linux. Each entry is given to the new kernel with the same translation, address and port, the
//! way one of a pair of firewalls hands its connections to the other.

use std::io;
use std::net::Ipv4Addr;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};

/// One entry as the crash path writes it down, in the order of its bytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Connection {
    pub from: End,
    pub to: End,
    /// Who the answers come from and where they go to: the server's address and the port it took for the machine.
    pub answers_from: End,
    pub answers_to: End,
    pub protocol: u8,
    pub state: u8,
    pub flags: [u8; 2],
    pub scale: [u8; 2],
    pub status: u32,
    pub mark: u32,
    /// Seconds until the entry would have been forgotten.
    pub left: u32,
}

/// An address and what stands for the port in the protocol, as they are on the wire.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct End {
    pub address: [u8; 4],
    pub port: [u8; 2],
}

/// Bytes of an entry.
pub const LENGTH: usize = 64;

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq, serde::Serialize)]
pub struct Counted {
    pub put: usize,
    /// Entries of the server itself and not of a machine: their other end was a program that is dead.
    pub not_a_machines: usize,
    /// Entries that were about to go.
    pub over: usize,
    pub refused: usize,
}

const TCP: u8 = 6;
const UDP: u8 = 17;
const ICMP: u8 = 1;
/// From linux/netfilter/nf_conntrack_common.h.
const SEEN_REPLY: u32 = 1 << 1;
const ASSURED: u32 = 1 << 2;
const CONFIRMED: u32 = 1 << 3;
const DYING: u32 = 1 << 9;
/// From linux/netfilter/nf_conntrack_tcp.h: do not judge packets by their numbers. The new kernel has not seen the
/// numbers that this connection is at, and a packet that it holds for wrong would leave untranslated.
const LIBERAL: u8 = 0x08;

impl Connection {
    pub fn read(bytes: &[u8; LENGTH]) -> Self {
        let end = |address: usize, port: usize| End {
            address: [bytes[address], bytes[address + 1], bytes[address + 2], bytes[address + 3]],
            port: [bytes[port], bytes[port + 1]],
        };
        let number = |at: usize| u32::from_ne_bytes([bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]]);
        Self {
            from: end(0, 8),
            to: end(4, 10),
            answers_from: end(12, 20),
            answers_to: end(16, 22),
            protocol: bytes[24],
            state: bytes[25],
            flags: [bytes[26], bytes[27]],
            scale: [bytes[28], bytes[29]],
            status: number(32),
            mark: number(36),
            left: number(40),
        }
    }

    fn is_of(&self, first: Ipv4Addr, length: u8) -> bool {
        let mask = u32::MAX.checked_shl(32 - u32::from(length)).unwrap_or(0);
        u32::from_be_bytes(self.from.address) & mask == u32::from(first) & mask
    }

    /// The message that makes this entry (IPCTNL_MSG_CT_NEW). The kernel is told the answers' way without the
    /// translation, and the translation by itself: only so it knows that there is one.
    fn message(&self, number: u32) -> Vec<u8> {
        let mut out = Message::new(number);
        out.nest(1, |out| self.tuple(out, self.from, self.to));
        out.nest(2, |out| self.tuple(out, self.to, self.from));
        out.put(3, &(self.status & (SEEN_REPLY | ASSURED) | CONFIRMED).to_be_bytes());
        out.put(7, &self.left.to_be_bytes());
        if self.mark != 0 {
            out.put(8, &self.mark.to_be_bytes());
        }
        if self.protocol == TCP {
            out.nest(4, |out| {
                out.nest(1, |out| {
                    out.put(1, &[self.state]);
                    out.put(2, &[self.scale[0]]);
                    out.put(3, &[self.scale[1]]);
                    out.put(4, &[self.flags[0] | LIBERAL, 0xff]);
                    out.put(5, &[self.flags[1] | LIBERAL, 0xff]);
                });
            });
        }
        if self.answers_to != self.from {
            out.nest(6, |out| {
                out.put(1, &self.answers_to.address);
                out.put(2, &self.answers_to.address);
                out.nest(3, |out| {
                    out.put(1, &self.answers_to.port);
                    out.put(2, &self.answers_to.port);
                });
            });
        }
        out.done()
    }

    fn tuple(&self, out: &mut Message, from: End, to: End) {
        out.nest(1, |out| {
            out.put(1, &from.address);
            out.put(2, &to.address);
        });
        out.nest(2, |out| {
            out.put(1, &[self.protocol]);
            if self.protocol == ICMP {
                // Not ports but the number of the caller, and the kind of the question or of its answer.
                let [kind, code] = self.to.port;
                let answer = to != self.to;
                out.put(4, &self.from.port);
                out.put(5, &[if answer { answer_to(kind) } else { kind }]);
                out.put(6, &[code]);
            } else {
                out.put(2, &from.port);
                out.put(3, &to.port);
            }
        });
    }
}

/// The ICMP message that answers one: echo, time stamp, information, address mask.
fn answer_to(kind: u8) -> u8 {
    match kind {
        8 => 0,
        13 | 15 | 17 => kind + 1,
        other => other,
    }
}

/// A netlink message for the kernel's connection table.
struct Message(Vec<u8>);

impl Message {
    fn new(number: u32) -> Self {
        /// The table's part of nfnetlink, and in it "a new entry".
        const NEW: u16 = 1 << 8;
        let flags = libc::NLM_F_REQUEST | libc::NLM_F_ACK | libc::NLM_F_CREATE | libc::NLM_F_EXCL;
        let mut out = vec![0; 4];
        out.extend(NEW.to_ne_bytes());
        out.extend(u16::try_from(flags).unwrap_or(0).to_ne_bytes());
        out.extend(number.to_ne_bytes());
        out.extend([0; 4]);
        out.extend([u8::try_from(libc::AF_INET).unwrap_or(0), 0, 0, 0]);
        Self(out)
    }

    fn put(&mut self, kind: u16, value: &[u8]) {
        let length = u16::try_from(4 + value.len()).unwrap_or(0);
        self.0.extend(length.to_ne_bytes());
        self.0.extend(kind.to_ne_bytes());
        self.0.extend(value);
        self.0.resize(self.0.len().next_multiple_of(4), 0);
    }

    fn nest(&mut self, kind: u16, inside: impl FnOnce(&mut Self)) {
        const NESTED: u16 = 1 << 15;
        let at = self.0.len();
        self.put(kind | NESTED, &[]);
        inside(self);
        let length = u16::try_from(self.0.len() - at).unwrap_or(0);
        self.0[at..at + 2].copy_from_slice(&length.to_ne_bytes());
    }

    fn done(mut self) -> Vec<u8> {
        let length = u32::try_from(self.0.len()).unwrap_or(0);
        self.0[..4].copy_from_slice(&length.to_ne_bytes());
        self.0
    }
}

/// Puts back every connection that a machine with an address in this block opened. Has to be done before the card is up:
/// the first packet that meets no entry is answered with a reset.
pub fn put(connections: &[Connection], (first, length): (Ipv4Addr, u8)) -> Result<Counted, String> {
    let failed = |error: io::Error| format!("the kernel's connection table: {error}");
    // SAFETY: only numbers go in, and the descriptor that comes out belongs to nobody else.
    let socket = unsafe {
        let fd = libc::socket(libc::AF_NETLINK, libc::SOCK_RAW | libc::SOCK_CLOEXEC, libc::NETLINK_NETFILTER);
        if fd < 0 {
            return Err(failed(io::Error::last_os_error()));
        }
        OwnedFd::from_raw_fd(fd)
    };
    let mut counted = Counted::default();
    let mut wanted = Vec::new();
    for one in connections {
        if !one.is_of(first, length) || ![TCP, UDP, ICMP].contains(&one.protocol) {
            counted.not_a_machines += 1;
        } else if one.status & DYING != 0 || one.left == 0 {
            counted.over += 1;
        } else {
            wanted.push(one);
        }
    }
    // The kernel answers each message, and its answers have to fit into what the socket holds.
    for some in wanted.chunks(64) {
        let messages: Vec<u8> = some.iter().zip(1..).flat_map(|(one, number)| one.message(number)).collect();
        // SAFETY: the buffer lives through the call, and its length goes with it.
        let sent = unsafe { libc::send(socket.as_raw_fd(), messages.as_ptr().cast(), messages.len(), 0) };
        if usize::try_from(sent) != Ok(messages.len()) {
            return Err(failed(io::Error::last_os_error()));
        }
        let mut answered = 0;
        while answered < some.len() {
            let mut answer = [0_u8; 32768];
            // SAFETY: the kernel writes at most as many bytes as the buffer has.
            let got = unsafe { libc::recv(socket.as_raw_fd(), answer.as_mut_ptr().cast(), answer.len(), 0) };
            let got = usize::try_from(got).map_err(|_| failed(io::Error::last_os_error()))?;
            for (number, error) in answers(&answer[..got]) {
                answered += 1;
                if error == 0 {
                    counted.put += 1;
                } else {
                    counted.refused += 1;
                    let which = usize::try_from(number).ok().and_then(|at| some.get(at.checked_sub(1)?));
                    eprintln!("raise-net: {} for {which:?}", io::Error::from_raw_os_error(-error));
                }
            }
        }
    }
    Ok(counted)
}

/// The number of each message that the kernel answers here, and its error or 0.
fn answers(bytes: &[u8]) -> Vec<(u32, i32)> {
    let four = |at: usize| bytes.get(at..at + 4).and_then(|four| <[u8; 4]>::try_from(four).ok());
    let mut found = Vec::new();
    let mut at = 0;
    while let (Some(length), Some(number), Some(error)) = (four(at), four(at + 8), four(at + 16)) {
        found.push((u32::from_ne_bytes(number), i32::from_ne_bytes(error)));
        let length = usize::try_from(u32::from_ne_bytes(length)).unwrap_or(0).next_multiple_of(4);
        if length < 16 {
            break;
        }
        at += length;
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    fn one() -> Connection {
        let mut bytes = [0; LENGTH];
        bytes[..4].copy_from_slice(&[10, 64, 0, 2]);
        bytes[4..8].copy_from_slice(&[192, 0, 2, 12]);
        bytes[8..12].copy_from_slice(&[0x1f, 0x90, 0x24, 0xb1]);
        bytes[12..16].copy_from_slice(&[192, 0, 2, 12]);
        bytes[16..20].copy_from_slice(&[192, 0, 2, 11]);
        bytes[20..24].copy_from_slice(&[0x24, 0xb1, 0x80, 0x01]);
        bytes[24..30].copy_from_slice(&[TCP, 3, 0x27, 0x23, 7, 8]);
        bytes[32..36].copy_from_slice(&(0x18e_u32).to_ne_bytes());
        bytes[40..44].copy_from_slice(&431_999_u32.to_ne_bytes());
        Connection::read(&bytes)
    }

    #[test]
    fn an_entry_is_read_as_the_crash_path_writes_it() {
        let one = one();
        assert_eq!(one.from, End { address: [10, 64, 0, 2], port: 8080_u16.to_be_bytes() });
        assert_eq!(one.answers_to, End { address: [192, 0, 2, 11], port: 32769_u16.to_be_bytes() });
        assert_eq!((one.protocol, one.state, one.flags, one.scale, one.left), (TCP, 3, [0x27, 0x23], [7, 8], 431_999));
        assert!(one.is_of(Ipv4Addr::new(10, 64, 0, 0), 10) && !one.is_of(Ipv4Addr::new(10, 128, 0, 0), 10));
    }

    #[test]
    fn the_message_says_the_translation_apart_from_the_way_back() {
        let message = one().message(7);
        assert_eq!(
            message.len(),
            usize::try_from(u32::from_ne_bytes([message[0], message[1], message[2], message[3]])).unwrap_or(0)
        );
        let has = |part: &[u8]| message.windows(part.len()).any(|at| at == part);
        // The answers' way: from the far end to the machine itself, not to the server.
        assert!(has(&[8, 0, 1, 0, 192, 0, 2, 12, 8, 0, 2, 0, 10, 64, 0, 2]));
        // The translation: from this address to this address, from this port to this port.
        assert!(has(&[8, 0, 1, 0, 192, 0, 2, 11, 8, 0, 2, 0, 192, 0, 2, 11]));
        assert!(has(&[6, 0, 1, 0, 0x80, 1, 0, 0, 6, 0, 2, 0, 0x80, 1]));
        // Judged by no number from now on, on either side.
        assert!(has(&[6, 0, 4, 0, 0x2f, 0xff]) && has(&[6, 0, 5, 0, 0x2b, 0xff]));
    }

    #[test]
    fn a_connection_without_a_translation_has_none_in_its_message() {
        let mut one = one();
        let with = one.message(1).len();
        one.answers_to = one.from;
        assert!(one.message(1).len() < with);
    }

    #[test]
    fn the_kernels_answers_are_told_apart() {
        let mut bytes = Vec::new();
        for (number, error) in [(1_u32, 0_i32), (2, -17)] {
            bytes.extend(36_u32.to_ne_bytes());
            bytes.extend([2, 0, 0, 0]);
            bytes.extend(number.to_ne_bytes());
            bytes.extend([0; 4]);
            bytes.extend(error.to_ne_bytes());
            bytes.extend([0; 16]);
        }
        assert_eq!(answers(&bytes), [(1, 0), (2, -17)]);
        assert_eq!(answers(&bytes[..10]), []);
    }
}
