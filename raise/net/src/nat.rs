//! The connections that machines opened to the outside.
//!
//! They leave under the server's own address, and only the kernel's connection table knows which machine an answer is
//! for. It dies with the Linux. Each entry is given to the new kernel with the same translation, address and port, the
//! way one of a pair of firewalls hands its connections to the other.

use std::collections::{HashMap, HashSet};
use std::fs;
#[expect(deprecated, reason = "see `sip`")]
use std::hash::{Hasher, SipHasher};
use std::io;
use std::net::{Ipv4Addr, SocketAddrV4};
use std::ops::RangeInclusive;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};

use raise_dead::{Dead, Memory, Vmcore};

use crate::known::{CONNECTION_ROWS, Known, MOST_CONNECTIONS};
use crate::left::LeftOut;
use crate::rows::{self, Broken};
use crate::shape::{Shape, Wanted};

/// One entry.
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
    /// Whether both directions stand in the rows to which the kernel's own hash leads for them. Something that wrote over
    /// an address or a port has moved it to another row.
    pub fits: bool,
}

/// An address and what stands for the port in the protocol, as they are on the wire.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct End {
    pub address: [u8; 4],
    pub port: [u8; 2],
}

#[derive(Debug, Default, Clone, PartialEq, Eq, serde::Serialize)]
pub struct Counted {
    pub put: usize,
    /// Entries of the server itself and not of a machine: their other end was a program that is dead.
    pub not_a_machines: usize,
    pub other_kinds: usize,
    /// Entries of machines that do not go on.
    pub away: usize,
    /// Entries that were about to go.
    pub over: usize,
    /// Entries that something wrote over: in a row that is not theirs, with answers that go where virtax leads no machine's
    /// connection out, or two of which only one can be.
    pub unfit: usize,
    pub refused: usize,
    /// Rows of the dead kernel's table that break off. What was behind that is lost.
    pub broken: usize,
    /// The first reason for one that is broken or refused.
    pub why: Option<String>,
    /// The machine's end and the other one of each TCP connection that was open and is here again.
    #[serde(skip)]
    pub open: Vec<[SocketAddrV4; 2]>,
}

const TCP: u8 = 6;
const UDP: u8 = 17;
/// From linux/netfilter/nf_conntrack_common.h.
const SEEN_REPLY: u32 = 1 << 1;
const ASSURED: u32 = 1 << 2;
const CONFIRMED: u32 = 1 << 3;
const DYING: u32 = 1 << 9;
/// From linux/netfilter/nf_conntrack_tcp.h: do not judge packets by their numbers. The new kernel has not seen the
/// numbers that this connection is at, and a packet that it holds for wrong would leave untranslated.
const LIBERAL: u8 = 0x08;
/// Seconds that every entry gets at least. Its time runs from here on, but no packet can come before the cards are found,
/// and `ground::wait` gives them ten seconds: one that ended meanwhile would be missing when the next packet comes.
const LEAST: u32 = 20;

impl Connection {
    /// The message that makes this entry (IPCTNL_MSG_CT_NEW). The kernel is told the answers' way without the
    /// translation, and the translation by itself: only so it knows that there is one.
    fn message(&self, number: u32) -> Vec<u8> {
        let mut out = Message::new(NEW, libc::NLM_F_CREATE | libc::NLM_F_EXCL, number);
        out.nest(1, |out| self.tuple(out, self.from, self.to));
        out.nest(2, |out| self.tuple(out, self.to, self.from));
        out.put(3, &(self.status & (SEEN_REPLY | ASSURED) | CONFIRMED).to_be_bytes());
        out.put(7, &self.left.max(LEAST).to_be_bytes());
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

    /// Both ends know of each other, and one of them at least can still have something to say.
    fn is_open(&self) -> bool {
        /// From linux/netfilter/nf_conntrack_tcp.h: from ESTABLISHED to LAST_ACK.
        const OPEN: RangeInclusive<u8> = 3..=6;
        self.protocol == TCP && OPEN.contains(&self.state)
    }

    fn tuple(&self, out: &mut Message, from: End, to: End) {
        out.nest(1, |out| {
            out.put(1, &from.address);
            out.put(2, &to.address);
        });
        out.nest(2, |out| {
            out.put(1, &[self.protocol]);
            out.put(2, &from.port);
            out.put(3, &to.port);
        });
    }
}

impl From<End> for SocketAddrV4 {
    fn from(end: End) -> Self {
        Self::new(end.address.into(), u16::from_be_bytes(end.port))
    }
}

/// The kernel's part that keeps the table.
pub const MODULE: &str = "nf_conntrack";

/// What `find` has to know about the kernel before it dies.
pub const WANTED: [Wanted; 2] = [
    Wanted {
        module: None,
        variables: &["init_net", "jiffies_64"],
        members: &["net.hash_mix", "seqcount_spinlock.seqcount.sequence"],
    },
    Wanted {
        module: Some(MODULE),
        variables: &[
            "nf_conntrack_hash",
            "nf_conntrack_htable_size",
            "nf_conntrack_hash_rnd",
            "nf_conntrack_generation",
        ],
        members: &[
            "nf_conn",
            "nf_conn.tuplehash",
            "nf_conn.timeout",
            "nf_conn.status",
            "nf_conn.ct_net",
            "nf_conn.mark",
            "nf_conn.proto.tcp.state",
            "nf_conn.proto.tcp.seen.flags",
            "nf_conn.proto.tcp.seen.td_scale",
            "ip_ct_tcp_state",
            "nf_conntrack_tuple_hash",
            "nf_conntrack_tuple_hash.hnnode",
            "nf_conntrack_tuple_hash.tuple",
            "nf_conntrack_tuple.src.u3",
            "nf_conntrack_tuple.src.u",
            "nf_conntrack_tuple.src.l3num",
            "nf_conntrack_tuple.dst.u3",
            "nf_conntrack_tuple.dst.u",
            "nf_conntrack_tuple.dst.protonum",
            "nf_conntrack_tuple.dst.dir",
        ],
    },
];

/// The connections in a dead kernel's table.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Found {
    pub connections: Vec<Connection>,
    /// Entries of other networks of that server and of IPv6.
    pub others: usize,
    pub broken: Broken,
}

/// Bytes at their places in what was read as one piece.
struct Piece(Vec<u8>);

impl Piece {
    fn at<const N: usize>(&self, at: usize) -> Result<[u8; N], String> {
        let bytes = self.0.get(at..at + N).and_then(|bytes| bytes.try_into().ok());
        bytes.ok_or(format!("a member at byte {at} is outside of its structure"))
    }
}

/// Reads the table of a dead kernel. A chain of it ends at the first entry that cannot be one, and that is counted.
/// `most` is how many connections that kernel would have kept.
pub fn find<M: Memory>(dead: &Dead<M>, shape: &Shape, most: u32) -> Result<Found, String> {
    /// More rows than any server has.
    const ROWS: u32 = 1 << 24;
    let rows = dead.u32(shape.address("nf_conntrack_htable_size")?)?;
    if !(1..=ROWS).contains(&rows) {
        return Err(format!("the table of connections says that it has {rows} rows"));
    }
    // The kernel makes this number odd before it moves the entries into a table of another size, and even when it is done.
    // In between some of them are in neither.
    let moving = shape.place("seqcount_spinlock.seqcount.sequence")? as u64;
    if dead.u32(shape.address("nf_conntrack_generation")?.wrapping_add(moving))? & 1 == 1 {
        return Err("the table of connections was changing its size".to_owned());
    }
    let mut table = vec![0; rows as usize * 8];
    dead.read(dead.u64(shape.address("nf_conntrack_hash")?)?, &mut table)?;
    let now = dead.u64(shape.address("jiffies_64")?)?;
    let walk = Walk::new(dead, shape, now, rows)?;
    let mut found = Found::default();
    // Those of the ways back that stand in their row, and where that of each connection is.
    let (mut backs, mut of) = (HashSet::new(), Vec::new());
    // Each connection is in the table twice, once for each direction.
    let first = table.as_chunks::<8>().0.iter().map(|first| u64::from_ne_bytes(*first));
    found.broken = rows::walk(first, 4 * u64::from(rows.max(most)), |row, link| {
        walk.step(row, link, &mut found, &mut backs, &mut of)
    });
    for (one, back) in found.connections.iter_mut().zip(of) {
        one.fits &= backs.contains(&back);
    }
    Ok(found)
}

/// The row of a table with so many of them in which the kernel looks for one direction of a connection.
fn row_of(seed: [u64; 2], tuple: &[u8], rows: u32) -> u64 {
    ((sip(seed, tuple) & u64::from(u32::MAX)) * u64::from(rows)) >> 32
}

/// SipHash-2-4, as the kernel's siphash() has it.
#[expect(deprecated, reason = "it is deprecated because it is not chosen by its name, and here it has to be this one")]
fn sip([one, two]: [u64; 2], bytes: &[u8]) -> u64 {
    let mut hash = SipHasher::new_with_keys(one, two);
    hash.write(bytes);
    hash.finish()
}

struct Walk<'a, M> {
    dead: &'a Dead<M>,
    now: u64,
    ticks: u64,
    own: u64,
    rows: u32,
    seed: [u64; 2],
    // Places in one direction of an entry.
    half: usize,
    next: usize,
    tuple: usize,
    from: [usize; 2],
    to: [usize; 2],
    family: usize,
    protocol: usize,
    direction: usize,
    // Places in an entry.
    whole: usize,
    halves: usize,
    timeout: usize,
    status: usize,
    net: usize,
    mark: usize,
    state: usize,
    flags: usize,
    scale: usize,
    side: usize,
}

impl<'a, M: Memory> Walk<'a, M> {
    fn new(dead: &'a Dead<M>, shape: &Shape, now: u64, rows: u32) -> Result<Self, String> {
        let begins = shape.place("nf_conntrack_tuple_hash.tuple")?;
        let tuple = |name: &str| Ok::<_, String>(begins + shape.place(&format!("nf_conntrack_tuple.{name}"))?);
        let own = shape.address("init_net")?;
        let seed = shape.address("nf_conntrack_hash_rnd")?;
        let mix = dead.u32(own.wrapping_add(shape.place("net.hash_mix")? as u64))?;
        let tcp = |name: &str| shape.place(&format!("nf_conn.proto.tcp.{name}"));
        Ok(Self {
            dead,
            now,
            ticks: shape.ticks.max(1),
            own,
            rows,
            // The kernel mixes the zone into the first half too. virtax' connections are in none.
            seed: [dead.u64(seed)?, dead.u64(seed.wrapping_add(8))? ^ u64::from(mix)],
            half: shape.place("nf_conntrack_tuple_hash")?,
            next: shape.place("nf_conntrack_tuple_hash.hnnode")?,
            tuple: begins,
            from: [tuple("src.u3")?, tuple("src.u")?],
            to: [tuple("dst.u3")?, tuple("dst.u")?],
            family: tuple("src.l3num")?,
            protocol: tuple("dst.protonum")?,
            direction: tuple("dst.dir")?,
            whole: shape.place("nf_conn")?,
            halves: shape.place("nf_conn.tuplehash")?,
            timeout: shape.place("nf_conn.timeout")?,
            status: shape.place("nf_conn.status")?,
            net: shape.place("nf_conn.ct_net")?,
            mark: shape.place("nf_conn.mark")?,
            state: tcp("state")?,
            flags: tcp("seen.flags")?,
            scale: tcp("seen.td_scale")?,
            side: shape.place("ip_ct_tcp_state")?,
        })
    }

    fn piece(&self, address: u64, length: usize) -> Result<Piece, String> {
        let mut bytes = vec![0; length];
        self.dead.read(address, &mut bytes)?;
        Ok(Piece(bytes))
    }

    /// Looks at the entry whose link is at this address. Returns what its link leads to.
    fn step(
        &self,
        row: u64,
        link: u64,
        found: &mut Found,
        backs: &mut HashSet<u64>,
        of: &mut Vec<u64>,
    ) -> Result<u64, String> {
        let address = link.wrapping_sub(self.next as u64);
        let half = self.piece(address, self.half)?;
        let next = u64::from_ne_bytes(half.at(self.next)?);
        // What the kernel hashes is all of it that comes before the direction.
        let tuple = half.0.get(self.tuple..self.direction).unwrap_or_default();
        let stands = row_of(self.seed, tuple, self.rows) == row;
        match half.at::<1>(self.direction)? {
            // The way back: the same entry stands in the table a second time with the way there.
            [1] => {
                if stands {
                    backs.insert(address);
                }
                return Ok(next);
            }
            [0] => {}
            [other] => return Err(format!("an entry for direction {other}")),
        }
        let whole = self.piece(address.wrapping_sub(self.halves as u64), self.whole)?;
        let status = u32::from_ne_bytes(whole.at(self.status)?);
        if status & CONFIRMED == 0 {
            return Err(format!("an entry in state {status:#x}, which is never in the table"));
        }
        let net = u64::from_ne_bytes(whole.at(self.net)?);
        if net != self.own || half.at(self.family)? != u16::try_from(libc::AF_INET).unwrap_or(0).to_ne_bytes() {
            found.others += 1;
            return Ok(next);
        }
        let back = Piece(whole.0.get(self.halves + self.half..).unwrap_or_default().to_vec());
        let same = [self.family, self.family + 1, self.protocol].iter().all(|at| half.0.get(*at) == back.0.get(*at));
        of.push(address.wrapping_add(self.half as u64));
        let end = |piece: &Piece, [address, port]: [usize; 2]| {
            Ok::<_, String>(End { address: piece.at(address)?, port: piece.at(port)? })
        };
        let [protocol] = half.at(self.protocol)?;
        let tcp = |place: usize| if protocol == TCP { whole.at::<1>(place).map(|[byte]| byte) } else { Ok(0) };
        // The kernel keeps the lower half of its clock's ticks, and compares them in a circle.
        let until = u32::from_ne_bytes(whole.at(self.timeout)?);
        #[expect(clippy::cast_possible_truncation, reason = "the lower half of the clock")]
        let left = until.wrapping_sub(self.now as u32).cast_signed();
        found.connections.push(Connection {
            from: end(&half, self.from)?,
            to: end(&half, self.to)?,
            answers_from: end(&back, self.from)?,
            answers_to: end(&back, self.to)?,
            protocol,
            state: tcp(self.state)?,
            flags: [tcp(self.flags)?, tcp(self.flags + self.side)?],
            scale: [tcp(self.scale)?, tcp(self.scale + self.side)?],
            status,
            mark: u32::from_ne_bytes(whole.at(self.mark)?),
            left: u32::try_from(i64::from(left) / i64::try_from(self.ticks).unwrap_or(1)).unwrap_or(0),
            fits: stands && same,
        });
        Ok(next)
    }
}

/// A netlink message for the kernel's connection table.
struct Message(Vec<u8>);

/// The table's part of nfnetlink, and in it "a new entry", "all entries" and "an entry goes".
const NEW: u16 = 1 << 8;
const LIST: u16 = 1 << 8 | 1;
const DELETE: u16 = 1 << 8 | 2;

impl Message {
    fn new(what: u16, flags: i32, number: u32) -> Self {
        let flags = libc::NLM_F_REQUEST | libc::NLM_F_ACK | flags;
        let mut out = vec![0; 4];
        out.extend(what.to_ne_bytes());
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

/// Takes the connections of machines out of the dead kernel's table and gives them to this one. `machines` knows their
/// addresses. Has to be done before the card is up: the first packet that meets no entry is answered with a reset.
pub fn carry(
    dead: &Dead<Vmcore>,
    known: &Known,
    machines: impl Fn(Ipv4Addr) -> bool,
    left_out: &mut LeftOut,
) -> Result<Counted, String> {
    let Some([most, _]) = known.connections else { return Ok(Counted::default()) };
    let found = find(dead, &known.kernel, most)?;
    dead.is_untouched()?;
    let (mut counted, wanted) = sort(&found.connections, machines, &known.way_out(), left_out);
    (counted.broken, counted.why) = (found.broken.rows.len(), found.broken.why);
    ask(
        &wanted,
        |one, number| one.message(number),
        |one, error| {
            let Some(error) = error else {
                counted.put += 1;
                counted.open.extend(one.is_open().then(|| [one.from, one.to].map(SocketAddrV4::from)));
                return;
            };
            counted.refused += 1;
            left_out.add(one.from.address.into(), "this Linux refused them");
            counted.why.get_or_insert_with(|| format!("{error} for {one:?}"));
        },
    )?;
    Ok(counted)
}

/// Takes the connections of one machine out of this kernel's table, whoever put them there. Their far ends are told with
/// the next packet that they send. The dead Linux' memory is not needed: machines may use it by now.
pub fn end(machine: Ipv4Addr) -> Result<usize, String> {
    let socket = socket()?;
    send(&socket, &Message::new(LIST, libc::NLM_F_DUMP, 0).done())?;
    let mut opened = Vec::new();
    while !opened_by(machine, &receive(&socket)?, &mut opened)? {}
    let (mut ended, mut refused) = (0, None);
    ask(
        &opened,
        |tuple, number| {
            let mut out = Message::new(DELETE, 0, number);
            out.0.extend(tuple);
            out.done()
        },
        |_, error| match error {
            None => ended += 1,
            // It was over in the meantime.
            Some(error) if error.kind() == io::ErrorKind::NotFound => {}
            Some(error) => drop(refused.get_or_insert_with(|| format!("the kernel's connection table: {error}"))),
        },
    )?;
    refused.map_or(Ok(ended), Err)
}

/// Finds the entries of a machine in a part of the kernel's list, each as the attribute by which the kernel finds it
/// again. True when the list ends with this part.
fn opened_by(machine: Ipv4Addr, mut bytes: &[u8], opened: &mut Vec<Vec<u8>>) -> Result<bool, String> {
    const ERROR: u16 = 2;
    const DONE: u16 = 3;
    let broken = || "the kernel's list of connections breaks off".to_owned();
    let number = |bytes: &[u8], at: usize| Some(u32::from_ne_bytes(bytes.get(at..at + 4)?.try_into().ok()?));
    loop {
        let length = number(bytes, 0).and_then(|length| usize::try_from(length).ok()).ok_or_else(broken)?;
        let one = bytes.get(..length).filter(|_| length >= 20).ok_or_else(broken)?;
        match u16::from_ne_bytes([one[4], one[5]]) {
            kind @ (ERROR | DONE) => {
                return match number(one, 16).map(u32::cast_signed) {
                    Some(0) if kind == DONE => Ok(true),
                    error => Err(failed(io::Error::from_raw_os_error(-error.unwrap_or(0)))),
                };
            }
            NEW => {
                let tuple = attribute(&one[20..], 1).ok_or_else(broken)?;
                let from = attribute(&tuple[4..], 1).and_then(|addresses| attribute(&addresses[4..], 1));
                if from.is_some_and(|from| from[4..] == machine.octets()) {
                    opened.push(tuple.to_vec());
                }
            }
            _ => {}
        }
        bytes = bytes.get(length.next_multiple_of(4)..).unwrap_or_default();
        if bytes.is_empty() {
            return Ok(false);
        }
    }
}

/// The first attribute of this kind, with its head.
fn attribute(mut bytes: &[u8], kind: u16) -> Option<&[u8]> {
    /// Two bits of the kind say how to read what is inside.
    const KIND: u16 = 0x3fff;
    loop {
        let length = usize::from(u16::from_ne_bytes(bytes.get(..2)?.try_into().ok()?));
        let one = bytes.get(..length).filter(|_| length >= 4)?;
        if u16::from_ne_bytes([one[2], one[3]]) & KIND == kind {
            return Some(one);
        }
        bytes = bytes.get(length.next_multiple_of(4)..)?;
    }
}

/// This Linux has less memory than the other one had, and by itself would refuse connections long before that one did.
pub fn make_room(known: &Known) -> Result<(), String> {
    let Some([most, rows]) = known.connections else { return Ok(()) };
    for (path, number) in [(CONNECTION_ROWS, rows), (MOST_CONNECTIONS, most)] {
        fs::write(path, number.to_string()).map_err(|error| format!("{path}: {error}"))?;
    }
    Ok(())
}

/// Where virtax leads the connections of machines out: under one of these addresses, by one of these ports.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Way {
    pub addresses: Vec<Ipv4Addr>,
    pub ports: Option<RangeInclusive<u16>>,
}

impl Way {
    /// Without a translation the answers go to the machine itself.
    fn is_of(&self, one: &Connection) -> bool {
        let End { address, port } = one.answers_to;
        one.answers_to == one.from
            || self.addresses.contains(&address.into())
                && self.ports.as_ref().is_none_or(|ports| ports.contains(&u16::from_be_bytes(port)))
    }
}

/// Those connections that a machine opened and that can go on, and what became of the others.
fn sort<'a>(
    connections: &'a [Connection],
    machines: impl Fn(Ipv4Addr) -> bool,
    way: &Way,
    left_out: &mut LeftOut,
) -> (Counted, Vec<&'a Connection>) {
    let mut counted = Counted::default();
    let mut wanted = Vec::new();
    // The kernel has a connection only once, and an answer goes to one of them alone.
    let mut times: HashMap<(u8, [End; 2]), usize> = HashMap::new();
    let ways = |one: &Connection| {
        let (there, back) = ([one.from, one.to], [one.answers_from, one.answers_to]);
        [there, back].map(|ends| (one.protocol, ends))
    };
    connections.iter().flat_map(ways).for_each(|way| *times.entry(way).or_default() += 1);
    for one in connections {
        let machine = one.from.address.into();
        if !machines(machine) {
            counted.not_a_machines += 1;
        } else if ![TCP, UDP].contains(&one.protocol) || one.to != one.answers_from {
            // A ping gets a new entry with the next one that the machine sends. The second is a connection that was led
            // to another place than the machine asked for. virtax does no such thing in the kernel's own table.
            counted.other_kinds += 1;
        } else if one.status & DYING != 0 || one.left == 0 {
            counted.over += 1;
        } else if !one.fits || !way.is_of(one) || ways(one).iter().any(|way| times[way] > 1) {
            counted.unfit += 1;
            left_out.add(machine, "what stands in them cannot be right");
        } else if left_out.is_away(machine) {
            counted.away += 1;
        } else {
            wanted.push(one);
        }
    }
    (counted, wanted)
}

fn failed(error: io::Error) -> String {
    format!("the kernel's connection table: {error}")
}

fn socket() -> Result<OwnedFd, String> {
    // SAFETY: only numbers go in, and the descriptor that comes out belongs to nobody else.
    unsafe {
        let fd = libc::socket(libc::AF_NETLINK, libc::SOCK_RAW | libc::SOCK_CLOEXEC, libc::NETLINK_NETFILTER);
        if fd < 0 {
            return Err(failed(io::Error::last_os_error()));
        }
        Ok(OwnedFd::from_raw_fd(fd))
    }
}

fn send(socket: &OwnedFd, messages: &[u8]) -> Result<(), String> {
    // SAFETY: the buffer lives through the call, and its length goes with it.
    let sent = unsafe { libc::send(socket.as_raw_fd(), messages.as_ptr().cast(), messages.len(), 0) };
    if usize::try_from(sent) != Ok(messages.len()) {
        return Err(failed(io::Error::last_os_error()));
    }
    Ok(())
}

/// One packet of answers. The kernel makes none longer than 32 KiB.
fn receive(socket: &OwnedFd) -> Result<Vec<u8>, String> {
    let mut answer = vec![0_u8; 32768];
    // SAFETY: the kernel writes at most as many bytes as the buffer has.
    let got = unsafe { libc::recv(socket.as_raw_fd(), answer.as_mut_ptr().cast(), answer.len(), 0) };
    answer.truncate(usize::try_from(got).map_err(|_| failed(io::Error::last_os_error()))?);
    Ok(answer)
}

/// Sends the kernel one message for each one. `answered` hears of each, with the error if it was refused.
fn ask<T>(
    wanted: &[T],
    message: impl Fn(&T, u32) -> Vec<u8>,
    mut answered: impl FnMut(&T, Option<io::Error>),
) -> Result<(), String> {
    let socket = socket()?;
    // The kernel answers each message, and its answers have to fit into what the socket holds.
    for some in wanted.chunks(64) {
        let messages: Vec<u8> = some.iter().zip(1..).flat_map(|(one, number)| message(one, number)).collect();
        send(&socket, &messages)?;
        let mut left = some.len();
        while left > 0 {
            for (number, error) in answers(&receive(&socket)?) {
                left = left.saturating_sub(1);
                let which = usize::try_from(number).ok().and_then(|at| some.get(at.checked_sub(1)?));
                let which = which.ok_or_else(|| format!("the kernel's connection table answers message {number}"))?;
                answered(which, (error != 0).then(|| io::Error::from_raw_os_error(-error)));
            }
        }
    }
    Ok(())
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
    use raise_dead::made_up::*;

    fn one() -> Connection {
        let end = |address: [u8; 4], port: u16| End { address, port: port.to_be_bytes() };
        Connection {
            from: end([10, 64, 0, 2], 8080),
            to: end([192, 0, 2, 12], 9393),
            answers_from: end([192, 0, 2, 12], 9393),
            answers_to: end([192, 0, 2, 11], 32769),
            protocol: TCP,
            state: 3,
            flags: [0x27, 0x23],
            scale: [7, 8],
            status: 0x18e,
            mark: 0,
            left: 431_999,
            fits: true,
        }
    }

    /// Entry `number` of a made-up table lies here, and so do its two links.
    const fn entry(number: u64) -> u64 {
        IN_LARGE + 0x1000 + number * 0x100
    }
    const SEED: [u64; 2] = [0x1234_5678_9abc_def0, 0x0fed_cba9_8765_4321];
    const THERE: u64 = 0x10;
    const BACK: u64 = 0x10 + 0x38;

    /// A dead kernel with a table of four rows. `links` are the first link of each row, and then the link of each
    /// direction of each entry.
    fn table(rows: [u64; 4], entries: &[[u64; 2]]) -> (Pages, Shape) {
        let pages = pages();
        pages.write(SMALL_AT, &4_u32.to_ne_bytes());
        pages.write(SMALL_AT + 8, &(IN_LARGE + 0x20).to_ne_bytes());
        pages.write(SMALL_AT + 16, &0x1_0000_1000_u64.to_ne_bytes());
        // The kernel mixes the number of its network into the second half of the key.
        pages.write(SMALL_AT + 24, &[SEED[0].to_ne_bytes(), (SEED[1] ^ 77).to_ne_bytes()].concat());
        pages.write(SMALL_AT + 40, &77_u32.to_ne_bytes());
        pages.write(SMALL_AT + 48, &6_u32.to_ne_bytes());
        for (at, link) in (0..).zip(rows) {
            pages.write(LARGE_AT + 0x20 + at * 8, &link.to_ne_bytes());
        }
        let this = one();
        for (number, links) in (0..).zip(entries) {
            let at = entry(number) - IN_LARGE + LARGE_AT;
            let ends = [(this.from, this.to), (this.answers_from, this.answers_to)];
            for ((half, link), (direction, (from, to))) in [THERE, BACK].into_iter().zip(links).zip((0_u8..).zip(ends))
            {
                pages.write(at + half, &link.to_ne_bytes());
                pages.write(at + half + 16, &from.address);
                pages.write(at + half + 32, &from.port);
                pages.write(at + half + 34, &2_u16.to_ne_bytes());
                pages.write(at + half + 36, &to.address);
                pages.write(at + half + 52, &to.port);
                pages.write(at + half + 54, &[TCP, direction]);
            }
            pages.write(at, &(0x1000_u32 + 5000).to_ne_bytes());
            pages.write(at + 0x80, &0x18e_u32.to_ne_bytes());
            pages.write(at + 0x88, &SMALL.to_ne_bytes());
            pages.write(at + 0xa0, &[0, 0, 7, 0x27, 0, 0, 8, 0x23, 3]);
        }
        let shape = Shape::of(
            &[
                ("nf_conntrack_htable_size", SMALL),
                ("nf_conntrack_hash", SMALL + 8),
                ("jiffies_64", SMALL + 16),
                ("init_net", SMALL),
                ("nf_conntrack_hash_rnd", SMALL + 24),
                ("nf_conntrack_generation", SMALL + 48),
            ],
            &[
                ("net.hash_mix", 40),
                ("seqcount_spinlock.seqcount.sequence", 0),
                ("nf_conntrack_tuple_hash", 0x38),
                ("nf_conntrack_tuple_hash.hnnode", 0),
                ("nf_conntrack_tuple_hash.tuple", 16),
                ("nf_conntrack_tuple.src.u3", 0),
                ("nf_conntrack_tuple.src.u", 16),
                ("nf_conntrack_tuple.src.l3num", 18),
                ("nf_conntrack_tuple.dst.u3", 20),
                ("nf_conntrack_tuple.dst.u", 36),
                ("nf_conntrack_tuple.dst.protonum", 38),
                ("nf_conntrack_tuple.dst.dir", 39),
                ("nf_conn", 0xf8),
                ("nf_conn.tuplehash", 0x10),
                ("nf_conn.timeout", 0),
                ("nf_conn.status", 0x80),
                ("nf_conn.ct_net", 0x88),
                ("nf_conn.mark", 0x90),
                ("nf_conn.proto.tcp.seen.td_scale", 0xa2),
                ("nf_conn.proto.tcp.seen.flags", 0xa3),
                ("nf_conn.proto.tcp.state", 0xa8),
                ("ip_ct_tcp_state", 4),
            ],
        );
        (pages, shape)
    }

    fn found(pages: &Pages, shape: &Shape) -> Found {
        let dead = Dead::new(pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        find(&dead, shape, 8).expect("it has a table")
    }

    /// The end of the chain in a row.
    const fn end(row: u64) -> u64 {
        row << 1 | 1
    }

    #[test]
    fn a_connection_is_open_from_when_both_ends_know_of_it_until_both_have_ended_it() {
        // All states that linux/netfilter/nf_conntrack_tcp.h counts.
        let open = (0..=9).filter(|state| Connection { state: *state, ..one() }.is_open());
        assert_eq!(open.collect::<Vec<_>>(), [3, 4, 5, 6]);
        assert!(!Connection { protocol: UDP, ..one() }.is_open());
        assert_eq!(SocketAddrV4::from(one().from), "10.64.0.2:8080".parse().expect("an address"));
    }

    #[test]
    fn a_dead_kernels_table_is_read_once_for_each_connection() {
        // Row 0 leads to the way there of entry 0 and then of entry 1, row 2 to their ways back.
        let rows = [entry(0) + THERE, end(1), entry(1) + BACK, end(3)];
        let entries = [[entry(1) + THERE, end(2)], [end(0), entry(0) + BACK]];
        let (pages, shape) = table(rows, &entries);
        let all = found(&pages, &shape);
        assert_eq!((all.broken, all.others), (Broken::default(), 0));
        // The clock's lower half stands at 0x1000, and the entry was to end 5000 ticks later.
        let all = all.connections.iter().map(|one| Connection { fits: true, ..*one });
        assert_eq!(all.collect::<Vec<_>>(), [Connection { left: 5, ..one() }; 2]);
    }

    #[test]
    fn a_broken_chain_ends_there_and_is_counted() {
        let whole = [end(0), end(2)];
        for (what, rows, entries) in [
            ("a link to nowhere", [entry(0) + THERE, SMALL + 0x1000, end(2), end(3)], [whole, whole]),
            ("a link that is no address", [entry(0) + THERE, 0x4142_4344_4546_4748, end(2), end(3)], [whole, whole]),
            ("the end of another row", [entry(0) + THERE, end(3), end(2), end(3)], [whole, whole]),
            ("no entry at all", [entry(0) + THERE, IN_LARGE + 0x8000, end(2), end(3)], [whole, whole]),
            ("a circle", [entry(0) + THERE, entry(1) + BACK, end(2), end(3)], [whole, [end(1), entry(1) + BACK]]),
        ] {
            let (pages, shape) = table(rows, &entries);
            let all = found(&pages, &shape);
            assert_eq!((all.connections.len(), all.broken.rows.len()), (1, 1), "{what}: {all:?}");
            assert!(all.broken.why.as_deref().is_some_and(|why| why.starts_with("row 1: ")), "{what}: {all:?}");
        }
    }

    #[test]
    fn a_connection_in_a_circle_is_found_once() {
        let rows = [entry(0) + THERE, end(1), end(2), end(3)];
        let (pages, shape) = table(rows, &[[entry(0) + THERE, end(2)]]);
        let all = found(&pages, &shape);
        assert_eq!((all.connections.len(), all.broken.rows.len()), (1, 1), "{all:?}");
    }

    #[test]
    fn a_table_of_an_absurd_size_is_refused() {
        let (pages, shape) = table([end(0), end(1), end(2), end(3)], &[]);
        for rows in [0, u32::MAX] {
            pages.write(SMALL_AT, &rows.to_ne_bytes());
            let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
            assert!(find(&dead, &shape, 8).expect_err("no table").contains("rows"));
        }
    }

    /// The way to the outside of the server that `one` is of.
    fn way() -> Way {
        Way { addresses: vec![[192, 0, 2, 11].into()], ports: Some(32768..=65535) }
    }

    #[test]
    fn answers_go_only_to_where_virtax_leads_them_out() {
        let machine = Ipv4Addr::new(10, 64, 0, 2);
        let with =
            |address: [u8; 4], port: u16| Connection { answers_to: End { address, port: port.to_be_bytes() }, ..one() };
        // The last one goes from one machine to another, and nothing is translated.
        let all = [
            one(),
            with([192, 0, 2, 99], 32769),
            with([0; 4], 32769),
            with([192, 0, 2, 11], 30888),
            Connection { answers_to: one().from, ..one() },
        ];
        let sorted = |all: &[Connection], way: &Way| {
            let mut left_out = LeftOut::default();
            let (counted, wanted) = sort(all, |from| from == machine, way, &mut left_out);
            (counted, wanted.into_iter().copied().collect::<Vec<_>>(), left_out.lines(&[], Vec::new()))
        };
        for (at, right) in [true, false, false, false, true].into_iter().enumerate() {
            let (counted, wanted, lines) = sorted(&all[at..=at], &way());
            assert_eq!((counted.unfit, wanted.len()), if right { (0, 1) } else { (1, 0) }, "{at}: {:?}", all[at]);
            let why = "machine 10.64.0.2: 1 entries of its connections did not come back: \
                       what stands in them cannot be right";
            assert_eq!(lines, if right { vec![] } else { vec![why.to_owned()] });
        }
        // Without a span of its own virtax takes any port.
        assert_eq!(sorted(&all[3..4], &Way { ports: None, ..way() }).1, [all[3]]);
    }

    #[test]
    fn a_ping_and_what_is_led_elsewhere_stay_behind_and_are_not_damage() {
        let elsewhere = End { address: [192, 0, 2, 13], ..one().to };
        for one in [Connection { protocol: 1, ..one() }, Connection { answers_from: elsewhere, ..one() }] {
            let mut left_out = LeftOut::default();
            let all = [one];
            let (counted, wanted) = sort(&all, |_| true, &way(), &mut left_out);
            assert_eq!((counted, wanted.len()), (Counted { other_kinds: 1, ..Counted::default() }, 0));
            assert!(left_out.lines(&[], Vec::new()).is_empty());
        }
    }

    #[test]
    fn of_two_that_cannot_both_be_neither_comes_back() {
        let machine = |last: u8| End { address: [10, 64, 0, last], ..one().from };
        let sorted = |all: &[Connection]| {
            let (counted, wanted) = sort(all, |from| from.octets()[0] == 10, &way(), &mut LeftOut::default());
            (counted.unfit, wanted.len())
        };
        let other = End { port: 32770_u16.to_be_bytes(), ..one().answers_to };
        assert_eq!(sorted(&[one(), Connection { from: machine(3), answers_to: other, ..one() }]), (0, 2));
        assert_eq!(sorted(&[one(), Connection { from: machine(3), ..one() }]), (2, 0), "answers for two machines");
        assert_eq!(sorted(&[one(), Connection { answers_to: other, ..one() }]), (2, 0), "two answers for one");
        // The same port for a program of the server itself.
        assert_eq!(sorted(&[one(), Connection { from: one().answers_to, ..one() }]), (1, 0));
    }

    #[test]
    fn an_entry_is_right_only_if_both_its_halves_stand_where_the_kernel_looks_for_them() {
        let this = one();
        let row = |from: End, to: End, direction: u8| {
            let mut tuple = [0; 40];
            for (at, bytes) in
                [(0, &from.address[..]), (16, &from.port), (18, &[2, 0]), (20, &to.address), (36, &to.port)]
            {
                tuple[at..at + bytes.len()].copy_from_slice(bytes);
            }
            (tuple[38], tuple[39]) = (TCP, direction);
            row_of(SEED, &tuple[..39], 4)
        };
        let (there, back) = (row(this.from, this.to, 0), row(this.answers_from, this.answers_to, 1));
        let one_entry = |there: u64, back: u64, change: &dyn Fn(&Pages)| {
            // Where both halves are in one row, the one leads to the other.
            let links = if there == back { [entry(0) + BACK, end(back)] } else { [end(there), end(back)] };
            let mut rows = [end(0), end(1), end(2), end(3)];
            rows[usize::try_from(back).expect("small")] = entry(0) + BACK;
            rows[usize::try_from(there).expect("small")] = entry(0) + THERE;
            let (pages, shape) = table(rows, &[links]);
            change(&pages);
            let all = found(&pages, &shape);
            assert_eq!((all.broken, all.connections.len()), (Broken::default(), 1));
            all.connections[0].fits
        };
        let half = |half: u64, at: u64| entry(0) - IN_LARGE + LARGE_AT + half + 16 + at;
        assert!(one_entry(there, back, &|_| {}), "as the kernel had it");
        assert!(!one_entry((there + 1) % 4, back, &|_| {}), "the way there is in another row");
        assert!(!one_entry(there, (back + 1) % 4, &|_| {}), "the way back is in another row");
        for (what, at) in [("another protocol", half(BACK, 38)), ("another family", half(BACK, 18))] {
            assert!(!one_entry(there, back, &|pages| pages.write(at, &[UDP])), "{what} on the way back");
        }
        // One bit in an address or a port moves the entry to another row, here in three of four cases.
        let bits = (0..16).chain(16 * 8..18 * 8).filter(|bit| {
            let at = half(BACK, 20 + bit / 8);
            !one_entry(there, back, &|pages| {
                let mut byte = [0];
                pages.read(at, &mut byte).expect("it is there");
                pages.write(at, &[byte[0] ^ 1 << (bit % 8)]);
            })
        });
        assert!((16..=32).contains(&bits.count()));
    }

    #[test]
    fn the_kernels_hash_is_the_one_of_its_makers() {
        // The example in the paper on SipHash: these keys and the bytes from 0 to 14.
        let bytes: Vec<u8> = (0..15).collect();
        let hash = sip([0x0706_0504_0302_0100, 0x0f0e_0d0c_0b0a_0908], &bytes);
        assert_eq!(hash, 0xa129_ca61_49be_45e5);
        // Of a table with 2^18 rows the upper 18 of the lower 32 bits count.
        assert_eq!(row_of([0x0706_0504_0302_0100, 0x0f0e_0d0c_0b0a_0908], &bytes, 1 << 18), 0x49be_45e5 >> 14);
    }

    #[test]
    fn a_table_that_was_changing_its_size_is_refused() {
        let (pages, shape) = table([end(0), end(1), end(2), end(3)], &[]);
        assert_eq!(found(&pages, &shape), Found::default());
        pages.write(SMALL_AT + 48, &7_u32.to_ne_bytes());
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        assert!(find(&dead, &shape, 8).expect_err("half of it is elsewhere").contains("size"));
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
    fn a_connection_does_not_end_while_the_cards_are_looked_for() {
        let of = |left| Connection { left, ..one() }.message(1);
        assert_eq!(of(1), of(LEAST));
        assert_ne!(of(LEAST), of(LEAST + 1));
    }

    #[test]
    fn a_connection_without_a_translation_has_none_in_its_message() {
        let mut one = one();
        let with = one.message(1).len();
        one.answers_to = one.from;
        assert!(one.message(1).len() < with);
    }

    #[test]
    fn a_machines_entries_are_found_in_the_kernels_list() {
        let machine = Ipv4Addr::from(one().from.address);
        let from = |address, port| Connection { from: End { address, port }, ..one() };
        // The kernel lists an entry in the form in which it takes a new one.
        let list = [from([10, 64, 0, 2], [0, 80]), from([10, 64, 0, 3], [0, 80]), from([10, 64, 0, 2], [0, 81])];
        let bytes: Vec<u8> = list.iter().flat_map(|one| one.message(0)).collect();
        let mut opened = Vec::new();
        assert_eq!(opened_by(machine, &bytes, &mut opened), Ok(false));
        let tuple = |of: &Connection| {
            let mut out = Message(Vec::new());
            out.nest(1, |out| of.tuple(out, of.from, of.to));
            out.0
        };
        assert_eq!(opened, [tuple(&list[0]), tuple(&list[2])]);

        let done = |kind: u16, error: i32| {
            let head =
                [20_u32.to_ne_bytes(), [kind.to_ne_bytes(), [0; 2]].concat().try_into().expect("four"), [0; 4], [0; 4]];
            [head.concat(), error.to_ne_bytes().to_vec()].concat()
        };
        assert_eq!(opened_by(machine, &[list[0].message(0), done(3, 0)].concat(), &mut opened), Ok(true));
        assert_eq!(opened.len(), 3);
        assert!(opened_by(machine, &done(2, -1), &mut opened).expect_err("refused").contains("not permitted"));
        // One that says it is longer than what came, and nothing at all: neither may be asked for again for ever.
        for cut in [&bytes[..bytes.len() - 4], &[][..]] {
            assert!(opened_by(machine, cut, &mut opened).is_err(), "{} bytes", cut.len());
        }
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
