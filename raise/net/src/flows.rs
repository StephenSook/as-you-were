//! The connections that virtax' packet programs lead themselves: a caller's through a public port, and what they noted
//! about a connection that a machine opened.
//!
//! None of it is in the kernel's own table. Without it a caller waits for a machine that has something to say until the
//! caller speaks itself, and many a caller never does.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::time::Duration;

use raise_dead::{Dead, Memory};
use virtax_network::{Block, Connections, Flow, OutsideFlow, PublicFlow, Transport};
use virtax_network_maps::{host, names, protocol};

use crate::hash::{self, Entry};
use crate::known::{Known, Node};
use crate::last::Waits;
use crate::left::LeftOut;
use crate::shape::{Shape, Wanted};

/// The maps with them, of the worker and of the ingress node. Every value in them is an address, a port or a time: a
/// number of a device or of a map would mean nothing here.
pub const OF_WORKER: [&str; 4] = [names::FLOWS, names::ANSWERS, names::OPENED, names::LEFT];
pub const OF_INGRESS: [&str; 2] = [names::ENTERED, names::FLOWS];

/// How long virtax remembers a connection that a machine opened and then left alone, when it moves the machine.
pub const REMEMBERED: Duration = Duration::from_secs(3600);

/// The clock that the programs read, as the kernel's last tick left it.
pub const WANTED: Wanted = Wanted {
    module: None,
    variables: &["timekeeper_data"],
    members: &[
        "tk_data.timekeeper.tkr_mono.base",
        "tk_data.timekeeper.tkr_mono.xtime_nsec",
        "tk_data.timekeeper.tkr_mono.shift",
    ],
};

/// What one of the two networks gets back.
#[derive(Debug, Default)]
pub struct Flows {
    pub connections: Connections,
    /// The public address and port by which each caller came in, as entries of the ingress node's map.
    pub entered: Vec<Entry>,
    /// Where each connection of a caller stands in the list.
    places: HashMap<Flow, usize>,
}

/// The key of each entry that a map had no place for.
pub type NoRoom = Vec<(&'static str, Vec<Vec<u8>>)>;

/// What became of the entries of one map.
#[derive(Debug, Default, Clone, PartialEq, Eq, serde::Serialize)]
pub struct Counted {
    pub map: String,
    pub kept: usize,
    /// Entries that cannot be right: of no machine, by no public port, from no node, or of a time that was not yet.
    pub unfit: usize,
    /// Connections that were over, or not used for so long that virtax itself would forget them.
    pub over: usize,
    /// Entries for which the map of this Linux has no place, because it is smaller than that of the dead one.
    pub no_room: usize,
    /// Entries of machines that do not go on.
    pub away: usize,
    /// Rows of the map that break off. What was behind that is lost.
    pub broken: usize,
    /// The first reason for one that is unfit or broken.
    pub why: Option<String>,
    /// Why nothing of this map could be read.
    pub lost: Option<String>,
}

/// The machine's end, the other one, and the public address and port of each TCP connection of a caller, by its key in the
/// maps. One whose public port this server does not know is left out.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Called(BTreeMap<Vec<u8>, [SocketAddrV4; 3]>);

impl Called {
    pub fn new(worker: &Flows, ingress: &Flows) -> Self {
        let entered = ingress.entered.iter().filter_map(|(key, value)| {
            let ([address @ .., high, low], key) = (part::<6>(value, 0)?, key.as_slice());
            let address: [u8; 4] = address;
            Some((key, SocketAddrV4::new(address.into(), u16::from_be_bytes([high, low]))))
        });
        let entered: HashMap<&[u8], SocketAddrV4> = entered.collect();
        let of_tcp = worker.connections.public.iter().filter(|one| one.flow.transport == Transport::Tcp);
        let ends = of_tcp.filter_map(|PublicFlow { flow, answers, .. }| {
            let key = key(flow);
            let public = answers.or_else(|| entered.get(key.as_slice()).copied())?;
            let machine = SocketAddrV4::new(flow.machine, flow.machine_port);
            Some((key, [machine, SocketAddrV4::new(flow.other, flow.other_port), public]))
        });
        Self(ends.collect())
    }

    /// Takes out what a map has no place for. In whichever map one is missing, it is not whole.
    pub fn without(&mut self, keys: &[Vec<u8>]) {
        for key in keys {
            self.0.remove(key);
        }
    }

    pub fn into_ends(self) -> impl Iterator<Item = [SocketAddrV4; 3]> {
        self.0.into_values()
    }
}

/// The machine of a key in these maps.
pub fn machine_of(key: &[u8]) -> Option<Ipv4Addr> {
    part::<4>(key, 0).map(Ipv4Addr::from)
}

impl Flows {
    /// Leaves out what the maps of this Linux have no place for, and says of which machines. A full map takes an entry
    /// more all the same and forgets another one without a word.
    pub fn fit(&mut self, room: impl Fn(&str) -> Result<u32, String>) -> Result<NoRoom, String> {
        let mut beyond = NoRoom::new();
        let places = |map: &str, have: usize| if have == 0 { Ok(0) } else { room(map).map(|room| room as usize) };
        let mut without = |map: &'static str, keys: Vec<Vec<u8>>| {
            if !keys.is_empty() {
                beyond.push((map, keys));
            }
        };
        let Connections { public, outside } = &mut self.connections;
        let fit = places(names::FLOWS, public.len())?.min(public.len());
        without(names::FLOWS, public.drain(fit..).map(|flow| key(&flow.flow)).collect());

        let fit = places(names::ANSWERS, public.iter().filter(|flow| flow.answers.is_some()).count())?;
        let more = public.iter_mut().filter(|flow| flow.answers.is_some()).skip(fit);
        let silent = |flow: &mut PublicFlow| {
            flow.answers = None;
            key(&flow.flow)
        };
        without(names::ANSWERS, more.map(silent).collect());

        for (map, moved) in [(names::OPENED, false), (names::LEFT, true)] {
            let fit = places(map, outside.iter().filter(|flow| flow.left.is_some() == moved).count())?;
            let mut have = 0;
            let more = outside.extract_if(.., |flow| {
                let of = flow.left.is_some() == moved;
                have += usize::from(of);
                of && have > fit
            });
            without(map, more.map(|flow| key(&flow.flow)).collect());
        }

        let fit = places(names::ENTERED, self.entered.len())?.min(self.entered.len());
        without(names::ENTERED, self.entered.drain(fit..).map(|(key, _)| key).collect());
        Ok(beyond)
    }

    /// Those entries that are not in this Linux' maps, for after they were put there: a map of this kind begins to forget
    /// entries a little before it is full.
    pub fn forgotten(&self, mut has: impl FnMut(&str, &[u8]) -> Result<bool, String>) -> Result<NoRoom, String> {
        let Connections { public, outside } = &self.connections;
        let moved = |moved: bool| outside.iter().filter(move |flow| flow.left.is_some() == moved);
        let with_answers = public.iter().filter(|flow| flow.answers.is_some());
        let keys: [(_, Vec<Vec<u8>>); 5] = [
            (names::FLOWS, public.iter().map(|flow| key(&flow.flow)).collect()),
            (names::ANSWERS, with_answers.map(|flow| key(&flow.flow)).collect()),
            (names::OPENED, moved(false).map(|flow| key(&flow.flow)).collect()),
            (names::LEFT, moved(true).map(|flow| key(&flow.flow)).collect()),
            (names::ENTERED, self.entered.iter().map(|(key, _)| key.clone()).collect()),
        ];
        let mut forgotten = NoRoom::new();
        for (map, keys) in keys {
            let mut gone = Vec::new();
            for key in keys {
                if !has(map, &key)? {
                    gone.push(key);
                }
            }
            if !gone.is_empty() {
                forgotten.push((map, gone));
            }
        }
        Ok(forgotten)
    }
}

/// The key of a connection in the maps of virtax' programs.
fn key(flow: &Flow) -> Vec<u8> {
    let of = match flow.transport {
        Transport::Tcp => protocol::TCP,
        Transport::Udp => protocol::UDP,
    };
    let ports = [flow.machine_port, flow.other_port].map(u16::to_be_bytes).concat();
    [&flow.machine.octets()[..], &flow.other.octets(), &ports, &[of, 0, 0, 0]].concat()
}

impl Counted {
    /// Counts what had no place after all.
    pub fn without(&mut self, no_room: usize) {
        self.kept = self.kept.saturating_sub(no_room);
        self.no_room += no_room;
    }
}

/// Reads the maps of both networks. A map that cannot be read is no reason to leave out the others. A connection of a
/// machine or by a port that `waits` is found too: it goes on once virtax has said where its packets go. To leave those
/// out would end good connections. What it would keep away is an entry whose value is damaged into another public port of
/// the same machine and port: then the caller, who stands in the key, gets answers from a port that he did not ask.
pub fn find<M: Memory>(
    dead: &Dead<M>,
    known: &Known,
    waits: &Waits,
    left_out: &mut LeftOut,
) -> Result<([Flows; 2], Vec<Counted>), String> {
    let fits = Fits::new(known, waits, now(dead, &known.kernel)?)?;
    let mut counted = Vec::new();
    let found = [("worker", &known.worker), ("ingress", &known.ingress)].map(|(whose, node)| {
        let mut flows = Flows::default();
        let Some(node) = node else { return flows };
        for map in &node.flows {
            let mut count = Counted { map: format!("{whose}: {}", map.name), ..Counted::default() };
            match hash::read(dead, &known.kernel, map) {
                Ok(held) => {
                    (count.broken, count.why) = (held.broken.rows.len(), held.broken.why);
                    fits.sort(node, &map.name, held.entries, &mut flows, &mut count, left_out);
                }
                Err(why) => count.lost = Some(why),
            }
            counted.push(count);
        }
        flows
    });
    Ok((found, counted))
}

/// Nanoseconds since the start of the dead kernel, at the last tick of its clock.
pub(crate) fn now<M: Memory>(dead: &Dead<M>, shape: &Shape) -> Result<u64, String> {
    let clock = shape.address("timekeeper_data")?;
    let place = |name: &str| {
        let place = shape.place(&format!("tk_data.timekeeper.tkr_mono.{name}"))?;
        Ok::<_, String>(clock.wrapping_add(place as u64))
    };
    let parts = dead.u64(place("xtime_nsec")?)?.checked_shr(dead.u32(place("shift")?)?).unwrap_or(0);
    Ok(dead.u64(place("base")?)?.saturating_add(parts))
}

/// What an entry has to agree with.
struct Fits {
    machines: HashSet<[u8; 4]>,
    /// The machine's address and port behind each public address, port and protocol, on a server that knows them: a worker
    /// of a cluster has no list of public ports. A port that waits can have two.
    public: Option<HashMap<[u8; 7], Vec<[u8; 6]>>>,
    /// Those public addresses for which such a worker answers by itself.
    answered_from: Vec<Block>,
    reached: HashSet<([u8; 6], u8)>,
    nodes: HashMap<[u8; 4], u8>,
    now: u64,
}

/// Bytes that a map of another build of virtax may not have.
fn part<const N: usize>(bytes: &[u8], at: usize) -> Option<[u8; N]> {
    bytes.get(at..at + N)?.try_into().ok()
}

impl Fits {
    fn new(known: &Known, waits: &Waits, now: u64) -> Result<Self, String> {
        let entries = |node: &'_ Node, name: &str| {
            let of = node.tables.iter().find(|table| table.map.name == name).map(|table| table.entries.clone());
            of.ok_or(format!("{name} is not known"))
        };
        let public = known.ingress.as_ref().map(|node| {
            let mut ports: HashMap<_, Vec<_>> = HashMap::new();
            for (key, value) in entries(node, names::PUBLIC)?.iter().chain(&waits.public) {
                if let (Some(from), Some(to)) = (part::<7>(key, 0), part::<6>(value, 0)) {
                    ports.entry(from).or_default().push(to);
                }
            }
            Ok::<_, String>(ports)
        });
        let public = public.transpose()?;
        // The machines that an ingress node leads to are on other servers.
        let (node, mut machines): (_, HashSet<_>) = match (&known.worker, &known.ingress) {
            (Some(node), _) => (node, known.taps.iter().map(|tap| tap.address.octets()).collect()),
            (None, Some(node)) => {
                (node, entries(node, names::NETS)?.iter().filter_map(|(key, _)| part::<4>(key, 0)).collect())
            }
            (None, None) => return Err("no network of virtax is known".to_owned()),
        };
        machines.extend(waits.machines.keys().map(Ipv4Addr::octets));
        let answered_from = node.answered_from.iter().map(|block| block.parse());
        Ok(Self {
            machines,
            reached: public.iter().flatten().flat_map(|(from, to)| to.iter().map(|to| (*to, from[6]))).collect(),
            public,
            answered_from: answered_from
                .collect::<Result<_, _>>()
                .map_err(|error: virtax_network::Error| error.to_string())?,
            nodes: entries(node, names::HOSTS)?
                .iter()
                .filter_map(|(key, value)| Some((part::<4>(key, 0)?, *value.get(4)?)))
                .collect(),
            now,
        })
    }

    /// The connection that a key names, if it can be one of a machine here.
    fn flow(&self, key: &[u8]) -> Result<Flow, String> {
        let wrong = || format!("{key:?} names no connection of a machine");
        let [m0, m1, m2, m3, c0, c1, c2, c3, p0, p1, q0, q1, of, 0, 0, 0] = key[..] else { return Err(wrong()) };
        let (machine, other) = ([m0, m1, m2, m3], [c0, c1, c2, c3]);
        let (machine_port, other_port) = (u16::from_be_bytes([p0, p1]), u16::from_be_bytes([q0, q1]));
        let transport = match of {
            protocol::TCP => Transport::Tcp,
            protocol::UDP => Transport::Udp,
            _ => return Err(wrong()),
        };
        if !self.machines.contains(&machine) || other == [0; 4] || machine_port == 0 || other_port == 0 {
            return Err(wrong());
        }
        Ok(Flow { machine: machine.into(), machine_port, other: other.into(), other_port, transport })
    }

    /// The machine's address and port in a key that `flow` has looked at.
    fn machine(key: &[u8]) -> [u8; 6] {
        [key[0], key[1], key[2], key[3], key[8], key[9]]
    }

    /// Whether this public address and port leads to the machine and port of this key.
    fn leads(&self, public: [u8; 6], key: &[u8]) -> bool {
        let [a, b, c, d, high, low] = public;
        match &self.public {
            Some(ports) => {
                ports.get(&[a, b, c, d, high, low, key[12]]).is_some_and(|to| to.contains(&Self::machine(key)))
            }
            None => self.answered_from.iter().any(|block| block.contains(Ipv4Addr::new(a, b, c, d))),
        }
    }

    fn is(&self, address: [u8; 4], kinds: &[u8]) -> Result<Ipv4Addr, String> {
        let kind = self.nodes.get(&address).ok_or_else(|| format!("{address:?} is no node"))?;
        if kinds.contains(kind) { Ok(address.into()) } else { Err(format!("{address:?} is a node of kind {kind}")) }
    }

    /// Puts the entries of a map where they belong, and counts those that are left out.
    fn sort(
        &self,
        node: &Node,
        map: &str,
        entries: Vec<Entry>,
        to: &mut Flows,
        count: &mut Counted,
        left_out: &mut LeftOut,
    ) {
        for (key, value) in entries {
            let machine = part::<4>(&key, 0).filter(|machine| self.machines.contains(machine)).map(Ipv4Addr::from);
            if machine.is_some_and(|machine| left_out.is_away(machine)) {
                count.away += 1;
                continue;
            }
            match self.take(node, map, &key, &value, to) {
                Ok(true) => count.kept += 1,
                Ok(false) => count.over += 1,
                Err(why) => {
                    count.unfit += 1;
                    if let Some(machine) = machine {
                        left_out.add(machine, "what stands in them cannot be right");
                    }
                    count.why.get_or_insert(why);
                }
            }
        }
    }

    /// One entry. False if its connection is over.
    fn take(&self, node: &Node, map: &str, key: &[u8], value: &[u8], to: &mut Flows) -> Result<bool, String> {
        let flow = self.flow(key)?;
        let short = || format!("an entry with a value of {} bytes", value.len());
        let public = || {
            let public = part::<6>(value, 0).ok_or_else(short)?;
            let ip = Ipv4Addr::new(public[0], public[1], public[2], public[3]);
            let public_port = u16::from_be_bytes([public[4], public[5]]);
            let at = std::net::SocketAddrV4::new(ip, public_port);
            if self.leads(public, key) { Ok(at) } else { Err(format!("{at} does not lead to {}", flow.machine)) }
        };
        match map {
            names::FLOWS => {
                let ingress = self.is(part::<4>(value, 0).ok_or_else(short)?, &[host::INGRESS])?;
                if self.public.is_some() && !self.reached.contains(&(Self::machine(key), key[12])) {
                    return Err(format!("no public port leads to {} port {}", flow.machine, flow.machine_port));
                }
                to.places.insert(flow, to.connections.public.len());
                to.connections.public.push(PublicFlow { flow, ingress, answers: None });
            }
            names::ANSWERS => {
                let public = public()?;
                // The programs write the way of a connection before the port of its answers, and it is read before it.
                let of = to.places.get(&flow).and_then(|at| to.connections.public.get_mut(*at));
                of.ok_or_else(|| format!("answers of a connection that did not come in: {flow:?}"))?.answers =
                    Some(public);
            }
            names::ENTERED => {
                public()?;
                to.entered.push((key.to_vec(), value.to_vec()));
            }
            names::OPENED => {
                let last = part::<8>(value, 0).map(u64::from_ne_bytes).ok_or_else(short)?;
                let idle = self.since(last)?;
                if idle >= REMEMBERED {
                    return Ok(false);
                }
                to.connections.outside.push(OutsideFlow { flow, card_of: node.underlay, idle, left: None });
            }
            names::LEFT => {
                let card_of = self.is(part::<4>(value, 0).ok_or_else(short)?, &[host::WORKER])?;
                let until = part::<8>(value, 8).map(u64::from_ne_bytes).ok_or_else(short)?;
                let left = Duration::from_nanos(until.saturating_sub(self.now));
                if left.is_zero() {
                    return Ok(false);
                }
                to.connections.outside.push(OutsideFlow { flow, card_of, idle: Duration::ZERO, left: Some(left) });
            }
            other => return Err(format!("{other} is no map of connections")),
        }
        Ok(true)
    }

    /// How long ago something was. The packet programs read the clock between its ticks, so it can be a little after the
    /// last one.
    fn since(&self, time: u64) -> Result<Duration, String> {
        const BETWEEN: u64 = 60_000_000_000;
        if time > self.now.saturating_add(BETWEEN) {
            return Err(format!("a packet at {time} ns, and the clock stood at {} ns", self.now));
        }
        Ok(Duration::from_nanos(self.now.saturating_sub(time)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::known::Tap;
    use std::collections::BTreeSet;

    const MACHINE: [u8; 4] = [10, 64, 0, 2];
    const INGRESS: [u8; 4] = [10, 255, 255, 250];
    const WORKER: [u8; 4] = [10, 255, 255, 249];
    const PUBLIC: [u8; 4] = [192, 0, 2, 7];
    const SECOND: u64 = 1_000_000_000;

    /// A server with one machine, whose port 8080 is reached by port 30888, a hundred seconds after its start.
    fn fits() -> Fits {
        let to = [10, 64, 0, 2, 0x1f, 0x90];
        Fits {
            machines: HashSet::from([MACHINE]),
            public: Some(HashMap::from([([192, 0, 2, 7, 0x78, 0xa8, protocol::TCP], vec![to])])),
            answered_from: Vec::new(),
            reached: HashSet::from([(to, protocol::TCP)]),
            nodes: HashMap::from([(WORKER, host::WORKER), (INGRESS, host::INGRESS)]),
            now: 100 * SECOND,
        }
    }

    fn node() -> Node {
        let this = Ipv4Addr::from(WORKER);
        Node {
            addresses: "10.64.0.0/10".into(),
            gateway: Ipv4Addr::new(10, 64, 0, 1),
            this,
            underlay: this,
            mtu: 1500,
            name_servers: Vec::new(),
            outside: None,
            edges: Vec::new(),
            answered_from: Vec::new(),
            tables: Vec::new(),
            flows: Vec::new(),
        }
    }

    /// The key of a caller's connection with this machine and port.
    fn key(machine: [u8; 4], port: u16, of: u8) -> Vec<u8> {
        [&machine[..], &[198, 51, 100, 9], &port.to_be_bytes(), &[0x9c, 0x40, of, 0, 0, 0]].concat()
    }

    fn sorted(map: &str, entries: &[(Vec<u8>, Vec<u8>)]) -> (Flows, Counted) {
        let (mut flows, mut count) = (Flows::default(), Counted::default());
        fits().sort(&node(), map, entries.to_vec(), &mut flows, &mut count, &mut LeftOut::default());
        (flows, count)
    }

    #[test]
    fn a_callers_connection_is_kept_with_its_way_back() {
        let good = key(MACHINE, 8080, protocol::TCP);
        let (flows, count) = sorted(names::FLOWS, &[(good.clone(), INGRESS.to_vec())]);
        assert_eq!((count.kept, count.unfit), (1, 0));
        let [one] = flows.connections.public[..] else { panic!("one connection") };
        assert_eq!((one.flow.machine_port, one.flow.other_port, one.ingress), (8080, 40000, INGRESS.into()));

        let public = [&PUBLIC[..], &[0x78, 0xa8, 0, 0]].concat();
        let (flows, count) = sorted(names::ENTERED, &[(good.clone(), public.clone())]);
        assert_eq!((count.kept, count.unfit), (1, 0));
        assert_eq!(flows.entered, [(good, public)]);
    }

    #[test]
    fn what_would_send_packets_to_a_wrong_place_is_left_out() {
        let good = key(MACHINE, 8080, protocol::TCP);
        let ingress = INGRESS.to_vec();
        let public = |address: [u8; 4], port: u16| [&address[..], &port.to_be_bytes(), &[0, 0]].concat();
        let mut half = good.clone();
        half[13] = 1;
        for (what, map, key, value) in [
            ("no machine here", names::FLOWS, key([10, 64, 0, 3], 8080, protocol::TCP), ingress.clone()),
            ("a port that is not public", names::FLOWS, key(MACHINE, 22, protocol::TCP), ingress.clone()),
            ("the same port of another protocol", names::FLOWS, key(MACHINE, 8080, protocol::UDP), ingress.clone()),
            ("no connection", names::FLOWS, key(MACHINE, 8080, protocol::ICMP), ingress.clone()),
            ("bytes that are never set", names::FLOWS, half, ingress.clone()),
            ("a short key", names::FLOWS, good[..12].to_vec(), ingress),
            ("back through no node", names::FLOWS, good.clone(), vec![192, 0, 2, 99]),
            ("back through a worker", names::FLOWS, good.clone(), WORKER.to_vec()),
            ("no value", names::FLOWS, good.clone(), Vec::new()),
            ("in by another port", names::ENTERED, good.clone(), public(PUBLIC, 30889)),
            ("in by another address", names::ENTERED, good.clone(), public([192, 0, 2, 8], 30888)),
            ("answers without a way", names::ANSWERS, good.clone(), public(PUBLIC, 30888)),
            ("a time that was not yet", names::OPENED, good.clone(), (161 * SECOND).to_ne_bytes().to_vec()),
            ("moved to no worker", names::LEFT, good, [&INGRESS[..], &[0; 4], &[0xff; 8]].concat()),
        ] {
            let (flows, count) = sorted(map, &[(key, value)]);
            assert_eq!((count.kept, count.unfit, count.why.is_some()), (0, 1, true), "{what}");
            assert!(flows.connections == Connections::default() && flows.entered.is_empty(), "{what}");
        }
    }

    #[test]
    fn a_worker_of_a_cluster_takes_a_connection_without_a_list_of_public_ports() {
        let fits = Fits { public: None, reached: HashSet::new(), ..fits() };
        let take = |map: &str, key: Vec<u8>, value: &[u8], fits: &Fits, flows: &mut Flows| {
            let mut count = Counted::default();
            fits.sort(&node(), map, vec![(key, value.to_vec())], flows, &mut count, &mut LeftOut::default());
            (count.kept, count.unfit)
        };
        let mut flows = Flows::default();
        let good = key(MACHINE, 8080, protocol::TCP);
        assert_eq!(take(names::FLOWS, good.clone(), &INGRESS, &fits, &mut flows), (1, 0));
        assert_eq!(take(names::FLOWS, good.clone(), &WORKER, &fits, &mut flows), (0, 1));
        assert_eq!(take(names::FLOWS, key([10, 64, 0, 3], 8080, protocol::TCP), &INGRESS, &fits, &mut flows), (0, 1));
        // It answers by itself only for the blocks that it was told.
        let public = [&PUBLIC[..], &[0x78, 0xa8, 0, 0]].concat();
        assert_eq!(take(names::ANSWERS, good.clone(), &public, &fits, &mut flows), (0, 1));
        let fits = Fits { answered_from: vec!["192.0.2.0/24".parse().expect("a block")], ..fits };
        assert_eq!(take(names::ANSWERS, good, &public, &fits, &mut flows), (1, 0));
        assert_eq!(flows.connections.public[0].answers, Some("192.0.2.7:30888".parse().expect("an address")));
    }

    #[test]
    fn a_caller_that_came_back_is_named_with_the_address_to_which_it_came() {
        let caller = |port: u16, of: u8| {
            let mut key = key(MACHINE, 8080, of);
            key[10..12].copy_from_slice(&port.to_be_bytes());
            key
        };
        let public = |port: u16| [&PUBLIC[..], &port.to_be_bytes(), &[0, 0]].concat();
        let blocks = vec!["192.0.2.0/24".parse().expect("a block")];
        let fits = Fits { public: None, reached: HashSet::new(), answered_from: blocks, ..fits() };
        let mut worker = Flows::default();
        let known = [
            (names::FLOWS, caller(40000, protocol::TCP), INGRESS.to_vec()),
            (names::FLOWS, caller(40001, protocol::TCP), INGRESS.to_vec()),
            (names::ANSWERS, caller(40001, protocol::TCP), public(30889)),
            (names::FLOWS, caller(40002, protocol::TCP), INGRESS.to_vec()),
            (names::FLOWS, caller(40003, protocol::UDP), INGRESS.to_vec()),
        ];
        for (map, key, value) in known {
            let mut count = Counted::default();
            fits.sort(&node(), map, vec![(key, value)], &mut worker, &mut count, &mut LeftOut::default());
            assert_eq!((count.kept, count.why), (1, None));
        }
        let entered =
            [(40000, protocol::TCP), (40003, protocol::UDP)].map(|(port, of)| (caller(port, of), public(30888)));
        let ingress = Flows { entered: entered.to_vec(), ..Flows::default() };
        // The first came in by the ingress node, the second is answered by the worker, and of the third nothing is known.
        let called: Vec<_> = Called::new(&worker, &ingress).into_ends().collect();
        let wanted = [("198.51.100.9:40000", "192.0.2.7:30888"), ("198.51.100.9:40001", "192.0.2.7:30889")];
        let end = |text: &str| text.parse::<SocketAddrV4>().expect("an address");
        assert_eq!(called, wanted.map(|(other, public)| [end("10.64.0.2:8080"), end(other), end(public)]));
    }

    /// Each of these maps has less room than that of the dead kernel, and has forgotten one more by the time that it is read.
    #[test]
    fn a_caller_that_a_map_has_no_place_for_is_not_named() {
        let caller = |number: u16| {
            let mut key = key(MACHINE, 8080, protocol::TCP);
            key[10..12].copy_from_slice(&number.to_be_bytes());
            key
        };
        let public = [&PUBLIC[..], &[0x78, 0xa8, 0, 0]].concat();
        let (mut worker, mut ingress, mut count) = (Flows::default(), Flows::default(), Counted::default());
        for (flows, map, value) in
            [(&mut worker, names::FLOWS, INGRESS.to_vec()), (&mut ingress, names::ENTERED, public)]
        {
            let entries = (1..=6).map(|number| (caller(number), value.clone())).collect();
            fits().sort(&node(), map, entries, flows, &mut count, &mut LeftOut::default());
        }
        let ports = |called: &Called| called.clone().into_ends().map(|[_, other, _]| other.port()).collect::<Vec<_>>();
        let mut called = Called::new(&worker, &ingress);
        assert_eq!(ports(&called), [1, 2, 3, 4, 5, 6]);
        for (flows, room, forgets, left) in [(&mut worker, 5, 1, &[2, 3, 4, 5][..]), (&mut ingress, 4, 2, &[3, 4])] {
            let mut lost = flows.fit(|_| Ok(room)).expect("each map is known");
            lost.extend(flows.forgotten(|_, key| Ok(key != caller(forgets))).expect("it can be read"));
            lost.iter().for_each(|(_, keys)| called.without(keys));
            assert_eq!(ports(&called), left);
        }
    }

    /// The dead kernel had these connections, and the list knows nothing of them.
    #[test]
    fn a_connection_goes_on_that_only_the_memory_has() {
        use crate::hash::{Map, made_up};
        use crate::known::made_up::a_list;
        use crate::last::{self, End};
        use crate::tables::Table;
        use raise_dead::made_up::{BEGINS, BUILD, TOLD};
        use virtax_network_maps::place;

        const LATER: [u8; 4] = [10, 64, 0, 3];
        let table = |id: u32, name: &str, entries: &[(Vec<u8>, Vec<u8>)]| {
            let (key, value) = (entries[0].0.len(), entries[0].1.len());
            Table { map: Map { name: name.to_owned(), id, key, value, most: 8 }, entries: entries.to_vec() }
        };
        let net = |tap: u8| [&[0; 16][..], &[tap, 0, 0, 0, place::HERE, 0, 0, 0]].concat();
        let public = |low: u8, machine: [u8; 4]| {
            ([&PUBLIC[..], &[0x78, low, protocol::TCP, 0]].concat(), [&machine[..], &[0x1f, 0x90, 1, 0]].concat())
        };
        let entered = |low: u8| [&PUBLIC[..], &[0x78, low, 0, 0]].concat();
        let nets = table(64, names::NETS, &[(MACHINE.to_vec(), net(7)), (LATER.to_vec(), net(8))]);
        let ports = table(65, names::PUBLIC, &[public(0xa8, MACHINE), public(0xa9, LATER)]);
        let tapped =
            table(66, names::TAPS, &[(vec![7, 0, 0, 0], MACHINE.to_vec()), (vec![8, 0, 0, 0], LATER.to_vec())]);
        let hosts = table(67, names::HOSTS, &[(INGRESS.to_vec(), vec![0, 0, 0, 0, host::INGRESS, 0, 0, 0])]);
        let [one, later] = [MACHINE, LATER].map(|machine| key(machine, 8080, protocol::TCP));
        let flows = table(68, names::FLOWS, &[(one.clone(), INGRESS.to_vec()), (later.clone(), INGRESS.to_vec())]);
        let callers = table(69, names::ENTERED, &[(one, entered(0xa8)), (later, entered(0xa9))]);

        let every = [&nets, &ports, &tapped, &hosts, &flows, &callers];
        let (pages, shape) = made_up::kernel(&every.map(|table| (table.map.clone(), table.entries.clone())));
        let mut list = a_list(shape);
        // The second machine and its port came after the list.
        let first = |table: &Table| Table { entries: table.entries[..1].to_vec(), ..table.clone() };
        let worker = list.worker.as_mut().expect("it has one");
        (worker.tables, worker.flows) = (vec![first(&nets), hosts.clone()], vec![flows.map.clone()]);
        let ingress = list.ingress.as_mut().expect("it has one");
        (ingress.tables, ingress.flows) = (vec![first(&nets), hosts.clone(), first(&ports)], vec![callers.map]);
        list.tapped = Some(first(&tapped));
        list.taps = vec![Tap { name: "one".into(), address: MACHINE.into(), device: 7 }];

        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let End { known, waits, .. } = last::at_the_end(&list, &Ok(&dead));
        assert_eq!((known.taps.len(), waits.machines.len(), waits.public.len()), (1, 1, 1));
        let fits = Fits::new(&known, &waits, 0).expect("everything is known");
        let sorted = |back: &[&str]| {
            [&known.worker, &known.ingress].map(|node| {
                let (node, mut flows) = (node.as_ref().expect("it has one"), Flows::default());
                let (map, mut count) = (&node.flows[0], Counted::default());
                let held = hash::read(&dead, &list.kernel, map).expect("it can be read");
                let mut left_out = LeftOut::new(&list.taps, &waits.unnamed, crate::left::back(back));
                fits.sort(node, &map.name, held.entries, &mut flows, &mut count, &mut left_out);
                (flows.connections.public.len() + flows.entered.len(), count.away, count.unfit)
            })
        };
        // That of the second one waits with its machine: nobody else puts it back later.
        assert_eq!(sorted(&[]), [(2, 0, 0); 2]);
        // Whoever says which machines go on cannot have named one that is not in the list.
        assert_eq!(sorted(&["one"]), [(1, 1, 0); 2]);
        assert_eq!(sorted(&["--none"]), [(0, 2, 0); 2]);

        // The machines behind an ingress node are on other servers. Those did not crash, whatever became of this one's.
        (list.worker, list.tapped, list.taps) = (None, None, Vec::new());
        let End { known, waits, .. } = last::at_the_end(&list, &Ok(&dead));
        let fits = Fits::new(&known, &waits, 0).expect("everything is known");
        let node = known.ingress.as_ref().expect("it has one");
        for back in [&[][..], &["--none"]] {
            let (mut flows, mut count) = (Flows::default(), Counted::default());
            let held = hash::read(&dead, &list.kernel, &node.flows[0]).expect("it can be read");
            let mut left_out = LeftOut::new(&list.taps, &waits.unnamed, crate::left::back(back));
            fits.sort(node, names::ENTERED, held.entries, &mut flows, &mut count, &mut left_out);
            assert_eq!((flows.entered.len(), count.away, count.unfit), (2, 0, 0), "{back:?}");
        }
    }

    #[test]
    fn answers_that_leave_straight_from_the_worker_join_their_connection() {
        let (fits, node) = (fits(), node());
        let (mut flows, mut count) = (Flows::default(), Counted::default());
        let good = key(MACHINE, 8080, protocol::TCP);
        fits.sort(
            &node,
            names::FLOWS,
            vec![(good.clone(), INGRESS.to_vec())],
            &mut flows,
            &mut count,
            &mut LeftOut::default(),
        );
        let public = [&PUBLIC[..], &[0x78, 0xa8, 0, 0]].concat();
        fits.sort(&node, names::ANSWERS, vec![(good, public)], &mut flows, &mut count, &mut LeftOut::default());
        assert_eq!((count.kept, count.unfit), (2, 0));
        assert_eq!(flows.connections.public[0].answers, Some("192.0.2.7:30888".parse().expect("an address")));
    }

    #[test]
    fn what_a_smaller_map_has_no_place_for_is_left_out_and_counted() {
        let caller = |number: u16| {
            let mut key = key(MACHINE, 8080, protocol::TCP);
            key[10..12].copy_from_slice(&number.to_be_bytes());
            key
        };
        let public = [&PUBLIC[..], &[0x78, 0xa8, 0, 0]].concat();
        let full = || {
            let (fits, node) = (fits(), node());
            let (mut flows, mut count) = (Flows::default(), Counted::default());
            let mut sort = |map: &str, value: &[u8]| {
                let entries = (1..=5).map(|number| (caller(number), value.to_vec())).collect();
                fits.sort(&node, map, entries, &mut flows, &mut count, &mut LeftOut::default());
            };
            sort(names::FLOWS, &INGRESS);
            sort(names::ANSWERS, &public);
            sort(names::ENTERED, &public);
            sort(names::OPENED, &(90 * SECOND).to_ne_bytes());
            sort(names::LEFT, &[&WORKER[..], &[0; 4], &(160 * SECOND).to_ne_bytes()].concat());
            assert_eq!((count.kept, count.unfit), (25, 0));
            flows
        };
        let sizes = |flows: &Flows| {
            let Connections { public, outside } = &flows.connections;
            let answers = public.iter().filter(|flow| flow.answers.is_some()).count();
            let left = outside.iter().filter(|flow| flow.left.is_some()).count();
            [public.len(), answers, flows.entered.len(), outside.len() - left, left]
        };
        let mut flows = full();
        assert_eq!((flows.fit(|_| Ok(5)), sizes(&flows)), (Ok(vec![]), [5; 5]));

        let room = |map: &str| {
            Ok(match map {
                names::FLOWS => 4,
                names::ANSWERS => 3,
                names::ENTERED => 2,
                names::OPENED => 1,
                _ => 0,
            })
        };
        let beyond = flows.fit(room).expect("each map is known");
        let expected = [
            (names::FLOWS, 5..=5),
            (names::ANSWERS, 4..=4),
            (names::OPENED, 2..=5),
            (names::LEFT, 1..=5),
            (names::ENTERED, 3..=5),
        ]
        .map(|(map, callers)| (map, callers.map(caller).collect::<Vec<_>>()));
        assert_eq!((&beyond[..], sizes(&flows)), (&expected[..], [4, 3, 2, 1, 0]));

        // One of each kind that is not there although there was a place for it. The first caller is in all of them.
        let mut flows = full();
        flows.fit(|_| Ok(5)).expect("each map is known");
        assert_eq!(flows.forgotten(|_, _| Ok(true)), Ok(vec![]));
        let of_each = [names::FLOWS, names::ANSWERS, names::OPENED, names::LEFT, names::ENTERED]
            .map(|map| (map, vec![caller(1)]));
        assert_eq!(flows.forgotten(|_, key| Ok(key != caller(1))).as_deref(), Ok(&of_each[..]));
        assert!(flows.forgotten(|map, _| Err(format!("no {map}"))).is_err());

        assert!(full().fit(|map| Err(format!("no {map}"))).is_err());
        assert_eq!(Flows::default().fit(|map| Err(format!("no {map}"))), Ok(vec![]), "nothing needs no place");

        let mut count = Counted { kept: 5, ..Counted::default() };
        count.without(3);
        assert_eq!((count.kept, count.no_room), (2, 3));
    }

    #[test]
    fn a_machine_that_does_not_go_on_gets_no_connection_and_each_lost_one_is_said() {
        const OTHER: [u8; 4] = [10, 64, 0, 3];
        let fits = Fits { machines: HashSet::from([MACHINE, OTHER]), public: None, ..fits() };
        let taps = [("one", MACHINE), ("two", OTHER)];
        let taps = taps.map(|(name, at)| Tap { name: name.into(), address: at.into(), device: 7 });
        let entries = [
            (key(MACHINE, 8080, protocol::TCP), INGRESS.to_vec()),
            (key(OTHER, 8080, protocol::TCP), INGRESS.to_vec()),
            (key(OTHER, 8081, protocol::TCP), INGRESS.to_vec()),
            (key(MACHINE, 8081, protocol::TCP), WORKER.to_vec()),
        ];
        let sorted = |back: &[&str]| {
            let (mut flows, mut count, mut left_out) =
                (Flows::default(), Counted::default(), LeftOut::new(&taps, &BTreeSet::new(), crate::left::back(back)));
            fits.sort(&node(), names::FLOWS, entries.to_vec(), &mut flows, &mut count, &mut left_out);
            (flows.connections.public.len(), [count.kept, count.away, count.unfit], left_out.lines(&taps, []))
        };
        // Who called is for root alone, so the line has no address but that of the machine.
        let wrong = "machine 10.64.0.2 (one): 1 entries of its connections did not come back: \
                     what stands in them cannot be right";
        let away =
            "machine 10.64.0.3 (two): 2 entries of its connections did not come back: the machine does not go on";
        assert_eq!(sorted(&["one"]), (1, [1, 2, 1], vec![wrong.to_owned(), away.to_owned()]));
        assert_eq!(sorted(&[]), (3, [3, 0, 1], vec![wrong.to_owned()]));
    }

    #[test]
    fn times_are_told_as_how_long_ago_and_how_much_longer() {
        let good = key(MACHINE, 40001, protocol::TCP);
        let opened = |last: u64| sorted(names::OPENED, &[(good.clone(), last.to_ne_bytes().to_vec())]);
        for (last, idle) in [(90 * SECOND, 10), (100 * SECOND, 0), (101 * SECOND, 0)] {
            let (flows, count) = opened(last);
            assert_eq!((count.kept, flows.connections.outside[0].idle), (1, Duration::from_secs(idle)));
        }
        let left = |until: u64| {
            let value = [&WORKER[..], &[0; 4], &until.to_ne_bytes()].concat();
            sorted(names::LEFT, &[(good.clone(), value)])
        };
        assert_eq!(left(160 * SECOND).0.connections.outside[0].left, Some(Duration::from_secs(60)));
        assert_eq!((left(99 * SECOND).1.over, left(99 * SECOND).1.unfit), (1, 0));
    }
}
