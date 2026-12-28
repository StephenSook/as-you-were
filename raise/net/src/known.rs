//! What the second Linux has to know to make the network again, taken from the one that runs.

use std::collections::BTreeSet;
use std::fs;
use std::io::Write as _;
use std::net::Ipv4Addr;
use std::ops::RangeInclusive;
use std::os::unix::fs::OpenOptionsExt as _;
use std::path::Path;
use std::process::{Command, Stdio};

use raise_dead::{Dead, Memory};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use virtax_network_maps::{Config, PIN_DIRECTORY, SINGLE_NODE_PIN_DIRECTORY, names, place};

use crate::flows;
use crate::ground;
use crate::hash::{self, Entry, Map};
use crate::nat;
use crate::shape::{Shape, Wanted};
use crate::tables::{self, Pinned, Table};

/// Where the ingress node of a single server pins its own network.
pub const INGRESS_PINS: &str = "/sys/fs/bpf/virtax-ingress";
/// The mode of every file about this server: for its owner alone.
pub(crate) const OWNERS: u32 = 0o600;
const SETTINGS: &str = "/etc/virtax";
const BOOT: &str = "/proc/sys/kernel/random/boot_id";
/// The same number in the kernel's memory, as sixteen bytes.
const BOOT_ID: &str = "sysctl_bootid";
const WANTED: Wanted = Wanted { module: None, variables: &[BOOT_ID], members: &[] };
pub(crate) const CARDS: &str = "/sys/class/net";
/// The device of a single server that leads to its ingress node.
pub(crate) const HOST_END: &str = "vx-ing";
pub(crate) const MOST_CONNECTIONS: &str = "/proc/sys/net/netfilter/nf_conntrack_max";
pub(crate) const CONNECTION_ROWS: &str = "/proc/sys/net/netfilter/nf_conntrack_buckets";
/// Where the position, the place and the kind of a net are in its entry.
pub(crate) const POSITION: RangeInclusive<usize> = 8..=15;
pub(crate) const PLACE: RangeInclusive<usize> = 16..=19;
const KIND: usize = 20;

/// What the state of the cluster says about machines and nodes. Connections are not in it, and neither is what
/// `Network::open` writes by itself.
const STATE: [&str; 6] = [names::NETS, names::EGRESS, names::HOSTS, names::UNDERLAYS, names::SERVICES, names::NODES];
/// What the ingress node has beside that.
const PUBLIC: [&str; 3] = [names::PUBLIC, names::FROM_WORKER, names::SEGMENTS];

/// Two lists are compared with `still` alone, and so are their parts with tables.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[cfg_attr(test, derive(PartialEq, Eq))]
pub struct Known {
    /// The start of the server that this is about, and the how many-th list of that start it is.
    pub boot: String,
    pub number: u64,
    pub cards: Vec<Card>,
    /// What only a server has that is a whole virtax by itself. It has both networks.
    pub alone: Option<Alone>,
    /// The network of the machines here, and that by which callers come in. A server of a cluster has one of them.
    pub worker: Option<Node>,
    pub ingress: Option<Node>,
    pub taps: Vec<Tap>,
    /// virtax' own table of them, by the numbers of their devices.
    pub tapped: Option<Table>,
    /// The kernel's settings for networks, by their place in /proc/sys/net.
    pub settings: Vec<(String, String)>,
    /// How many connections the kernel's table may hold, and in how many rows. The second Linux has less memory and
    /// would take fewer than there can be. Without a way to the outside for machines virtax does not use that table.
    pub connections: Option<[u32; 2]>,
    /// Where the table of connections lies in the memory of the kernel that runs now.
    pub kernel: Shape,
}

/// A server that is worker and ingress node at once. The ingress node then has a network namespace of its own.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[cfg_attr(test, derive(PartialEq, Eq))]
pub struct Alone {
    /// The words after `virtax-ingress single-node up`.
    pub up: Vec<String>,
    pub namespace: String,
    /// The hardware address of the host's end of the way to it. The ingress node keeps it for as long as it hears nothing
    /// else.
    pub hardware: String,
    /// The public ports that the host hands to the ingress node.
    pub ports: Table,
}

/// A card of the server, not a device that a program made.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Card {
    pub name: String,
    pub hardware: String,
    pub mtu: u64,
    /// As `ip address` takes them, for example "192.0.2.7/24 brd + metric 100".
    pub addresses: Vec<String>,
    /// As `ip route` prints them, without those that come with an address.
    pub routes: Vec<String>,
}

/// The card by which machines reach the outside, and the ports they may take there.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Outside {
    pub card: String,
    pub ports: Option<RangeInclusive<u16>>,
}

/// One of the two networks that virtax opens: a worker's or an ingress node's.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[cfg_attr(test, derive(PartialEq, Eq))]
pub struct Node {
    pub addresses: String,
    pub gateway: Ipv4Addr,
    pub this: Ipv4Addr,
    pub underlay: Ipv4Addr,
    pub mtu: u16,
    pub name_servers: Vec<Ipv4Addr>,
    pub outside: Option<Outside>,
    /// The devices on which callers of public ports arrive.
    pub edges: Vec<String>,
    /// The blocks of public addresses for which the worker answers by itself, past the ingress node.
    pub answered_from: Vec<String>,
    pub tables: Vec<Table>,
    /// The maps with the connections. They are read out of the dead kernel's memory, since they change with each packet.
    pub flows: Vec<Map>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Tap {
    pub name: String,
    pub address: Ipv4Addr,
    /// The number of its device, which the kernel gives to no other one.
    pub device: u32,
}

impl Known {
    /// Reads the network of the running server. What is not read there anew is as in the last list.
    pub fn now(last: &Self) -> Result<Self, String> {
        Self::of(last.kernel.clone(), &Look::now(), &last.settings)
    }

    /// The network of the running server, with virtax' tables as they were at this look, and with the settings of the last
    /// list for `ground::settings`. What this cannot make again is an error, because a server with it would come back with
    /// less than it had.
    pub fn of(kernel: Shape, look: &Look, last: &[(String, String)]) -> Result<Self, String> {
        let pins = Path::new(PIN_DIRECTORY);
        let single = Path::new(SINGLE_NODE_PIN_DIRECTORY);
        let here = Networks::of(pins, Path::new(INGRESS_PINS), single)?;
        let cards = cards()?;
        if !look.at(pins, names::SCOPED_TAPS)?.entries.is_empty() {
            return Err("a machine here is in a connected network, and that is not put back".to_owned());
        }
        if look.at(pins, names::FABRIC)?.entries.iter().any(|(_, value)| value.iter().any(|byte| *byte != 0)) {
            return Err("this server is part of a fabric, and that is not put back".to_owned());
        }
        let (mut taps, mut tapped, mut worker) = (Vec::new(), None, None);
        if let Some(pins) = here.worker {
            let outside = outside(&words(&setting("worker.env", "VIRTAX_WORKER_ARGS")?))?;
            if let Some(Outside { card, .. }) = &outside
                && !cards.iter().any(|known| known.name == *card)
            {
                return Err(format!(
                    "{card} is no card of this server with an IPv4 address, and nothing else is put back"
                ));
            }
            let table = look.at(pins, names::TAPS)?;
            taps = names_of(table)?;
            tapped = Some(table.clone());
            let mut node = Node::take(pins, look, &STATE, &flows::OF_WORKER, outside)?;
            node.keep_only(&taps);
            worker = Some(node);
        }
        let ingress = here
            .ingress
            .map(|pins| Node::take(pins, look, &[STATE.as_slice(), &PUBLIC].concat(), &flows::OF_INGRESS, None))
            .transpose()?;
        let alone = here.alone.then(|| {
            let up = words(&setting("single-node.env", "VIRTAX_SINGLE_NODE_ARGS")?);
            Ok::<_, String>(Alone {
                namespace: flag(&up, "--namespace").pop().unwrap_or("vx-ingress").to_owned(),
                hardware: hardware_of(HOST_END)?,
                up,
                ports: look.at(single, names::SINGLE_NODE_PORTS)?.clone(),
            })
        });
        let connections = match &worker {
            Some(Node { outside: Some(_), .. }) if !kernel.has(nat::MODULE) => {
                return Err(format!("the module {} is not loaded, and machines need it to the outside", nat::MODULE));
            }
            Some(Node { outside: Some(_), .. }) => Some([number_in(MOST_CONNECTIONS)?, number_in(CONNECTION_ROWS)?]),
            _ => None,
        };
        Ok(Self {
            boot: read(BOOT)?,
            number: 0,
            settings: ground::settings(last, cards.iter().map(|card| card.name.as_str()))?,
            cards,
            alone: alone.transpose()?,
            worker,
            ingress,
            taps,
            tapped,
            connections,
            kernel,
        })
    }

    /// What comes back later than with a card, and is no reason against a second Linux: a node is on a bond, a bridge or a
    /// VLAN, and `put` puts back cards alone. So it ends before a machine or a caller has a network, and virtax opens that,
    /// as after a restart of itself, when this server's own system has made the device again. A server alone has a pair of
    /// its own for both.
    pub fn waits(&self) -> Vec<String> {
        const UNTIL: &str = "until this server's own system has made that device again, longer than with a card";
        // `put` ends there before it brings the connections back, and virtax learns of one from the caller's next packet.
        const FROM_CALLERS: &str = ". An open connection then comes back when its caller sends something";
        let mut found = Vec::new();
        if self.alone.is_some() {
            return found;
        }
        let callers = "After a crash callers wait";
        let edges = self.ingress.iter().flat_map(|node| &node.edges);
        for edge in edges.filter(|edge| !self.cards.iter().any(|card| card.name == **edge)) {
            found.push(format!(
                "{edge}, on which the ingress node takes its callers, is no card with an IPv4 address (a bond, a bridge \
                 or a VLAN is none). {callers} {UNTIL}{FROM_CALLERS}"
            ));
        }
        let on_a_card = |at: Ipv4Addr| {
            let on = format!("{at}/");
            self.cards.iter().flat_map(|card| &card.addresses).any(|address| address.starts_with(&on))
        };
        let machines = "After a crash the machines go on, and their network, to the outside too, waits";
        // The routes to machines have it as their source, and Linux takes none with a source that it does not have yet.
        for (node, wait, then) in [(&self.worker, machines, ""), (&self.ingress, callers, FROM_CALLERS)] {
            if let Some(at) = node.as_ref().map(|node| node.underlay).filter(|at| !on_a_card(*at)) {
                found.push(format!(
                    "{at}, this server's address in the cluster, is on no card (a bond, a bridge or a VLAN is none). \
                     {wait} {UNTIL}{then}"
                ));
            }
        }
        found
    }

    /// Whether this list still says all that there is now. Which number it has does not count, and a table is compared as
    /// `Table::still` does it.
    pub fn still(&self, now: &Self) -> bool {
        let Self { boot, number: _, cards, alone, worker, ingress, taps, tapped, settings, connections, kernel } = self;
        (boot, cards, taps, settings) == (&now.boot, &now.cards, &now.taps, &now.settings)
            && (connections, kernel) == (&now.connections, &now.kernel)
            && still(alone, &now.alone, Alone::still)
            && still(worker, &now.worker, Node::still)
            && still(ingress, &now.ingress, Node::still)
            && still(tapped, &now.tapped, Table::still)
    }

    /// What of `now` this list does not have, for a person to read.
    pub fn lacks(&self, now: &Self) -> Vec<String> {
        if self.boot != now.boot {
            return vec!["the list of the network is of an earlier start of this server".to_owned()];
        }
        let mut found = Vec::new();
        for tap in now.taps.iter().filter(|tap| !self.taps.contains(tap)) {
            found
                .push(format!("the machine at {} came after the last list, and its network is not in it", tap.address));
        }
        let had = self.public();
        for (key, entry) in now.public() {
            match had.iter().find(|(known, _)| known == key) {
                Some((_, known)) if known == entry => {}
                Some(_) => found.push(format!("the public port {} leads elsewhere since the last list", port(key))),
                None => found.push(format!("the public port {} came after the last list", port(key))),
            }
        }
        // Whatever else is another matter: a net that went away, a route, a setting.
        if found.is_empty() && !self.still(now) {
            found.push("the network has changed since the last list".to_owned());
        }
        found
    }

    /// What this server is, for a person to read.
    pub fn kind(&self) -> &'static str {
        match (&self.alone, &self.worker) {
            (Some(_), _) => "by itself",
            (None, Some(_)) => "worker of a cluster",
            (None, None) => "ingress node of a cluster",
        }
    }

    /// Where the connections of machines leave this server.
    pub(crate) fn way_out(&self) -> nat::Way {
        let Some(out) = self.worker.as_ref().and_then(|worker| worker.outside.as_ref()) else {
            return nat::Way::default();
        };
        let all = self.cards.iter().filter(|card| card.name == out.card).flat_map(|card| &card.addresses);
        let addresses = all.filter_map(|address| address.split('/').next()?.parse().ok()).collect();
        nat::Way { addresses, ports: out.ports.clone() }
    }

    /// Where callers from outside are led to.
    fn public(&self) -> &[Entry] {
        self.ingress.as_ref().map_or(&[], |node| node.entries_in(names::PUBLIC))
    }

    /// The ports that callers from outside can have been given: a server by itself knows all of them, an ingress node of a
    /// cluster those that are in use, here and in `more`.
    pub(crate) fn public_ports(&self, more: &[Entry]) -> Result<Vec<RangeInclusive<u16>>, String> {
        match &self.alone {
            Some(alone) => spans(&alone.up),
            None => Ok(joined(self.public().iter().chain(more).filter_map(|(key, _)| match parts(key) {
                Some((_, port, of)) if i32::from(of) == libc::IPPROTO_TCP => Some(port),
                _ => None,
            }))),
        }
    }

    /// Whether this address is that of a machine: of one here, or of one elsewhere that can have been here.
    pub(crate) fn is_a_machines(&self, address: Ipv4Addr) -> bool {
        let known = |node: &Node| node.entries_in(names::NETS).iter().any(|(key, _)| *key == address.octets());
        self.worker.as_ref().is_some_and(known)
    }

    /// Refuses a list of another start than the one that crashed: machines and ports came and went since. `dead` is that
    /// start's memory. Where it cannot be read, `told` counts, the boot id that whoever began this Linux knows.
    pub fn is_of(&self, dead: Result<&Dead<impl Memory>, String>, told: Option<&str>) -> Result<(), String> {
        let from_memory = dead.and_then(|dead| {
            let mut bytes = [0; 16];
            dead.read(self.kernel.address(BOOT_ID)?, &mut bytes).map(|()| written(bytes))
        });
        let crashed = match (from_memory, told.filter(|told| !told.is_empty())) {
            (Ok(crashed), _) => crashed,
            (Err(_), Some(crashed)) => crashed.to_owned(),
            (Err(why), None) => {
                let list = &self.boot;
                return Err(format!(
                    "the list is of start {list}, and which one crashed cannot be known: {why}, and there is no RAISE_BOOT"
                ));
            }
        };
        if crashed == self.boot {
            return Ok(());
        }
        Err(format!("the list is of start {} of this server, and start {crashed} crashed", self.boot))
    }

    pub fn read(path: &Path) -> Result<Self, String> {
        let text = fs::read_to_string(path).map_err(|error| format!("{}: {error}", path.display()))?;
        serde_json::from_str(&text).map_err(|error| format!("{}: {error}", path.display()))
    }

    /// Whenever a crash comes, either the old file is there or the whole new one. Only the owner can read it: it says
    /// where things lie in the kernel's memory.
    pub fn write(&self, path: &Path) -> Result<(), String> {
        let failed = |error: std::io::Error| format!("{}: {error}", path.display());
        let text = serde_json::to_string(self).map_err(|error| format!("{}: {error}", path.display()))?;
        let new = path.with_extension("new");
        // One that a crash left half written goes, with whatever mode it has.
        match fs::remove_file(&new) {
            Err(error) if error.kind() != std::io::ErrorKind::NotFound => return Err(failed(error)),
            _ => {}
        }
        let mut file = fs::File::options().write(true).create_new(true).mode(OWNERS).open(&new).map_err(failed)?;
        file.write_all(text.as_bytes()).and_then(|()| file.sync_all()).map_err(failed)?;
        fs::rename(&new, path).map_err(failed)?;
        let folder = path.parent().filter(|folder| !folder.as_os_str().is_empty()).unwrap_or(Path::new("."));
        fs::File::open(folder).and_then(|folder| folder.sync_all()).map_err(failed)
    }
}

/// Whether both are there and the first one still says what the second one says, or neither is there.
fn still<T>(before: &Option<T>, now: &Option<T>, says: impl Fn(&T, &T) -> bool) -> bool {
    match (before, now) {
        (Some(before), Some(now)) => says(before, now),
        (None, None) => true,
        _ => false,
    }
}

impl Alone {
    fn still(&self, now: &Self) -> bool {
        let Self { up, namespace, hardware, ports } = self;
        (up, namespace, hardware) == (&now.up, &now.namespace, &now.hardware) && ports.still(&now.ports)
    }
}

/// The device on which an ingress node takes its callers, by the name of its pin. A pin has no dot in its name, so virtax
/// writes a colon there (edge_pin in virtax/worker/network/src/network.rs), which Linux takes in no name of a device.
fn device_of(pin: &str) -> String {
    pin.replace(':', ".")
}

/// All of them, in the order of their names.
fn devices_in(folder: &Path) -> Result<Vec<String>, String> {
    if !folder.exists() {
        return Ok(Vec::new());
    }
    let failed = |error: std::io::Error| format!("{}: {error}", folder.display());
    let pins = fs::read_dir(folder).map_err(failed)?;
    let mut devices = pins
        .map(|pin| Ok(device_of(&pin.map_err(failed)?.file_name().to_string_lossy())))
        .collect::<Result<Vec<_>, String>>()?;
    devices.sort();
    Ok(devices)
}

impl Node {
    fn still(&self, now: &Self) -> bool {
        let Self {
            addresses,
            gateway,
            this,
            underlay,
            mtu,
            name_servers,
            outside,
            edges,
            answered_from,
            tables,
            flows,
        } = self;
        (addresses, gateway, this, underlay, mtu) == (&now.addresses, &now.gateway, &now.this, &now.underlay, &now.mtu)
            && (name_servers, outside, edges) == (&now.name_servers, &now.outside, &now.edges)
            && (answered_from, flows) == (&now.answered_from, &now.flows)
            && tables.len() == now.tables.len()
            && tables.iter().zip(&now.tables).all(|(before, now)| before.still(now))
    }

    fn take(
        pins: &Path,
        look: &Look,
        tables: &[&str],
        flows: &[&str],
        outside: Option<Outside>,
    ) -> Result<Self, String> {
        let config = Table::read(pins, names::CONFIG)?;
        let Some((_, value)) = config.entries.first().filter(|(_, value)| value.len() == size_of::<Config>()) else {
            return Err(format!("{}/{} is of another build of virtax", pins.display(), names::CONFIG));
        };
        // SAFETY: there are as many bytes as the structure has, and it holds only numbers, for which any byte is good.
        let config = unsafe { std::ptr::read_unaligned(value.as_ptr().cast::<Config>()) };
        let mask = u32::from_be_bytes(config.mask);
        let first = Ipv4Addr::from(u32::from_be_bytes(config.gateway) & mask);
        let edges = devices_in(&pins.join("edges"))?;
        let answered = Table::read(pins, names::ANSWERED_FROM)?;
        Ok(Self {
            addresses: format!("{first}/{}", mask.leading_ones()),
            gateway: config.gateway.into(),
            this: config.this.into(),
            underlay: config.underlay.into(),
            mtu: config.mtu,
            name_servers: config.name_servers.iter().take(config.servers.into()).map(|at| (*at).into()).collect(),
            outside,
            edges,
            answered_from: answered.entries.first().map_or(Ok(Vec::new()), |(_, value)| blocks(value))?,
            tables: tables.iter().map(|name| look.at(pins, name).cloned()).collect::<Result<_, _>>()?,
            flows: maps(pins, flows)?,
        })
    }

    /// Leaves out a net that is on this server and has no tap: its number is that of no device or of another one. Says how
    /// many there were.
    pub(crate) fn keep_only(&mut self, taps: &[Tap]) -> usize {
        let mut without = 0;
        for table in self.tables.iter_mut().filter(|table| table.map.name == names::NETS) {
            let before = table.entries.len();
            table.entries.retain(|(key, value)| {
                !is_here(value) || address(key).is_ok_and(|at| taps.iter().any(|tap| tap.address == at))
            });
            without += before - table.entries.len();
        }
        without
    }

    pub(crate) fn entries_in(&self, name: &str) -> &[Entry] {
        self.tables.iter().find(|table| table.map.name == name).map_or(&[], |table| &table.entries)
    }

    /// The addresses that are the keys of a table.
    pub(crate) fn addresses_in(&self, name: &str) -> Result<Vec<Ipv4Addr>, String> {
        let entries = self.tables.iter().filter(|table| table.map.name == name).flat_map(|table| &table.entries);
        let mut found = entries.map(|(key, _)| address(key)).collect::<Result<Vec<_>, _>>()?;
        found.sort();
        Ok(found)
    }
}

/// Which of virtax' networks a server has, each by the folder with its pins.
#[derive(Debug, PartialEq, Eq)]
struct Networks<'a> {
    worker: Option<&'a Path>,
    ingress: Option<&'a Path>,
    alone: bool,
}

impl<'a> Networks<'a> {
    /// The pins say what runs here. A file with settings can be left over from what the server was before.
    fn of(pins: &'a Path, own: &'a Path, single: &Path) -> Result<Self, String> {
        let alone = single.join(names::SINGLE_NODE_PORTS).exists();
        if !pins.join(names::CONFIG).exists() {
            return Err("virtax has opened no network on this server".to_owned());
        }
        if alone {
            return Ok(Self { worker: Some(pins), ingress: Some(own), alone });
        }
        if own.exists() {
            return Err(format!("{} belongs to no kind of server that is put back", own.display()));
        }
        // virtax takes this map away whenever it opens a network that has no edge.
        let edge = pins.join(names::PUBLIC).exists();
        Ok(Self { worker: (!edge).then_some(pins), ingress: edge.then_some(pins), alone })
    }
}

/// Where things lie in the memory of the kernel that runs now.
pub fn kernel() -> Result<Shape, String> {
    let nat: &[Wanted] = if has_connections() { &nat::WANTED } else { &[] };
    Shape::take(&[nat, &[hash::WANTED, flows::WANTED, WANTED]].concat())
}

/// Whether that is still where they lie, and all that there is to know.
pub fn stands(kernel: &Shape) -> bool {
    kernel.stands() && kernel.has(nat::MODULE) == has_connections()
}

/// An ingress node of a cluster can do without the kernel's table of connections.
fn has_connections() -> bool {
    Path::new("/sys/module").join(nat::MODULE).exists()
}

/// Everything of virtax' tables that goes into the list, as it was at one moment, each by the folder of its pin and its name.
/// The kernel walks over all rows of a table for that, also over the empty ones, so it takes as long on a server without
/// machines. What this server does not have is an error that stays the same.
#[derive(Debug)]
pub struct Look(Vec<(&'static str, &'static str, Result<Table, String>)>);

impl Look {
    pub fn now() -> Self {
        let node = [&STATE[..], &PUBLIC].concat();
        let own = [names::TAPS, names::SCOPED_TAPS, names::FABRIC];
        let mut found = Vec::new();
        for (pins, names) in [
            (PIN_DIRECTORY, &[&node[..], &own].concat()[..]),
            (INGRESS_PINS, &node[..]),
            (SINGLE_NODE_PIN_DIRECTORY, &[names::SINGLE_NODE_PORTS][..]),
        ] {
            found.extend(names.iter().map(|&name| (pins, name, Table::read(Path::new(pins), name))));
        }
        Self(found)
    }

    fn at(&self, pins: &Path, name: &str) -> Result<&Table, String> {
        let found = self.0.iter().find(|(folder, called, _)| Path::new(folder) == pins && *called == name);
        let (_, _, table) = found.ok_or_else(|| format!("{}/{name} was not looked at", pins.display()))?;
        table.as_ref().map_err(String::clone)
    }

    /// Whether this server's tables still say at this later look what they said at this one.
    pub fn still(&self, now: &Self) -> bool {
        self.0.len() == now.0.len()
            && self.0.iter().zip(&now.0).all(|((_, _, before), (_, _, now))| match (before, now) {
                (Ok(before), Ok(now)) => before.still(now),
                (Err(before), Err(now)) => before == now,
                _ => false,
            })
    }
}

/// The machines that have a net in the Linux that runs now, each by its tap.
pub fn now() -> Result<Vec<Tap>, String> {
    names_of(&Table::read(Path::new(PIN_DIRECTORY), names::TAPS)?)
}

/// The names to be read behind a machine's address. A machine that gets the address of one that just ended can have the
/// tap of that one beside its own, and nobody here knows which is whose.
pub fn taps_of(taps: &[Tap], address: Ipv4Addr) -> String {
    taps.iter().filter(|tap| tap.address == address).map(|tap| format!(" ({})", tap.name)).collect()
}

/// The machines here, each by its tap.
fn names_of(tapped: &Table) -> Result<Vec<Tap>, String> {
    let devices = devices()?;
    let mut taps = Vec::new();
    for (key, value) in &tapped.entries {
        let index = number(key)?;
        // A tap that is taken away right now has lost its device before its entry.
        if let Some((_, name)) = devices.iter().find(|(number, _)| *number == index) {
            taps.push(Tap { name: name.clone(), address: address(value)?, device: index });
        }
    }
    taps.sort_by(|one, two| one.name.cmp(&two.name));
    Ok(taps)
}

/// These maps, if no packet goes through others than the ones that are pinned under their names. While virtax is replaced
/// by another build, there can be two of a name. Before the first machine is there, none goes through some of them.
fn maps(pins: &Path, names: &[&str]) -> Result<Vec<Map>, String> {
    let used = tables::in_use(pins)?;
    let one = |name: &&str| {
        let path = pins.join(name);
        let Pinned { id, key, value, most, .. } = Pinned::open(&path)?;
        let mut same = used.iter().filter(|(called, _)| called == name).map(|(_, id)| *id);
        if same.any(|used| used != id) {
            return Err(format!("{} is not the map that packets go through", path.display()));
        }
        Ok(Map { name: (*name).to_owned(), id, key, value, most })
    };
    names.iter().map(one).collect()
}

/// Is this the entry of a net that is on this server?
pub(crate) fn is_here(entry: &[u8]) -> bool {
    entry.get(KIND) == Some(&place::HERE)
}

pub(crate) fn address(bytes: &[u8]) -> Result<Ipv4Addr, String> {
    <[u8; 4]>::try_from(bytes).map(Ipv4Addr::from).map_err(|_| format!("{bytes:?} is no address"))
}

pub(crate) fn number(bytes: &[u8]) -> Result<u32, String> {
    <[u8; 4]>::try_from(bytes).map(u32::from_ne_bytes).map_err(|_| format!("{bytes:?} is no number of a device"))
}

/// The blocks in the entry of virtax' map for them, each as "192.0.2.0/24".
fn blocks(value: &[u8]) -> Result<Vec<String>, String> {
    let wrong = || format!("{} is of another build of virtax", names::ANSWERED_FROM);
    let [count, _, _, _, blocks @ ..] = value else { return Err(wrong()) };
    let blocks = blocks.as_chunks::<8>().0;
    let written = |[a, b, c, d, mask @ ..]: &[u8; 8]| {
        format!("{}/{}", Ipv4Addr::new(*a, *b, *c, *d), u32::from_be_bytes(*mask).leading_ones())
    };
    Ok(blocks.get(..usize::from(*count)).ok_or_else(wrong)?.iter().map(written).collect())
}

/// Ports that follow each other become one span.
fn joined(ports: impl Iterator<Item = u16>) -> Vec<RangeInclusive<u16>> {
    let ports: BTreeSet<u16> = ports.collect();
    let mut spans: Vec<RangeInclusive<u16>> = Vec::new();
    for port in ports {
        match spans.last_mut() {
            Some(last) if last.end().checked_add(1) == Some(port) => *last = *last.start()..=port,
            _ => spans.push(port..=port),
        }
    }
    spans
}

/// A boot id as Linux writes it.
fn written(id: [u8; 16]) -> String {
    let digits: String = id.iter().map(|byte| format!("{byte:02x}")).collect();
    [&digits[..8], &digits[8..12], &digits[12..16], &digits[16..20], &digits[20..]].join("-")
}

/// The address, the port and the protocol that are the key of a public port.
pub(crate) fn parts(key: &[u8]) -> Option<(Ipv4Addr, u16, u8)> {
    let [a, b, c, d, high, low, protocol, _] = *key else { return None };
    Some((Ipv4Addr::new(a, b, c, d), u16::from_be_bytes([high, low]), protocol))
}

/// The same for a person to read.
pub(crate) fn port(key: &[u8]) -> String {
    let Some((address, port, protocol)) = parts(key) else { return format!("{key:?}") };
    let protocol = match i32::from(protocol) {
        libc::IPPROTO_TCP => "tcp".to_owned(),
        libc::IPPROTO_UDP => "udp".to_owned(),
        other => other.to_string(),
    };
    format!("{address}:{port}/{protocol}")
}

fn read(path: &str) -> Result<String, String> {
    fs::read_to_string(path).map(|text| text.trim().to_owned()).map_err(|error| format!("{path}: {error}"))
}

fn number_in(path: &str) -> Result<u32, String> {
    let text = read(path)?;
    text.parse().map_err(|_| format!("{path}: {text:?} is no number"))
}

fn setting(file: &str, name: &str) -> Result<String, String> {
    let path = format!("{SETTINGS}/{file}");
    let text = fs::read_to_string(&path).map_err(|error| format!("{path}: {error}"))?;
    value_of(&text, name).ok_or_else(|| format!("{path} has no {name}"))
}

/// The last value counts, as it does for systemd, which reads the same file.
fn value_of(text: &str, name: &str) -> Option<String> {
    let line = text.lines().rev().find_map(|line| line.trim().strip_prefix(name)?.strip_prefix('='))?;
    let quoted = |mark: char| line.strip_prefix(mark)?.strip_suffix(mark);
    Some(quoted('"').or_else(|| quoted('\'')).unwrap_or(line).to_owned())
}

fn words(text: &str) -> Vec<String> {
    text.split_whitespace().map(str::to_owned).collect()
}

/// Every value of a flag that is written as "--name value" or as "--name=value".
fn flag<'a>(words: &'a [String], name: &str) -> Vec<&'a str> {
    let mut found = Vec::new();
    for (at, word) in words.iter().enumerate() {
        if word == name {
            found.extend(words.get(at + 1).map(String::as_str));
        } else if let Some(value) = word.strip_prefix(name).and_then(|rest| rest.strip_prefix('=')) {
            found.push(value);
        }
    }
    found
}

fn spans(words: &[String]) -> Result<Vec<RangeInclusive<u16>>, String> {
    flag(words, "--public-ports")
        .into_iter()
        .map(|span| virtax_network::port_span(span).ok_or_else(|| format!("--public-ports {span} is no span of ports")))
        .collect()
}

/// The card to the outside and the ports for it, worked out as the worker does it from its own flags.
fn outside(words: &[String]) -> Result<Option<Outside>, String> {
    let Some(card) = flag(words, "--outside").pop() else { return Ok(None) };
    let spans = spans(words)?;
    if spans.is_empty() {
        return Ok(Some(Outside { card: card.to_owned(), ports: None }));
    }
    let ports = virtax_network::masquerade_span(&spans)
        .ok_or("the public ports leave the machines none for their own connections")?;
    Ok(Some(Outside { card: card.to_owned(), ports: Some(ports) }))
}

fn devices() -> Result<Vec<(u32, String)>, String> {
    numbers_in(Path::new(CARDS))
}

/// Each network device of this Linux with its number. One whose number cannot be read is an error, so that no machine's
/// tap leaves the list without a word. Only one that is taken away right now has no number any more, and it is gone.
fn numbers_in(folder: &Path) -> Result<Vec<(u32, String)>, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", folder.display());
    let mut found = Vec::new();
    for device in fs::read_dir(folder).map_err(failed)? {
        let device = device.map_err(failed)?;
        // The bonding driver's file bonding_masters stands among them, and it is no device.
        if !device.path().is_dir() {
            continue;
        }
        let file = device.path().join("ifindex");
        let text = match fs::read_to_string(&file) {
            Ok(text) => text,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => continue,
            Err(error) => {
                return Err(format!("{}: {error}, so which machine has which tap is not known", file.display()));
            }
        };
        let index = text
            .trim()
            .parse()
            .map_err(|_| format!("{}: {:?} is no number of a device", file.display(), text.trim()))?;
        found.push((index, device.file_name().to_string_lossy().into_owned()));
    }
    Ok(found)
}

/// Runs a program with this text as its input, and gives what it prints.
pub(crate) fn run(program: &str, arguments: &[&str], input: &str) -> Result<String, String> {
    let failed = |error: std::io::Error| format!("{program}: {error}");
    let mut child = Command::new(program)
        .args(arguments)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(failed)?;
    if let Some(mut to) = child.stdin.take() {
        to.write_all(input.as_bytes()).map_err(failed)?;
    }
    let done = child.wait_with_output().map_err(failed)?;
    if !done.status.success() {
        let why = String::from_utf8_lossy(&done.stderr);
        return Err(format!("{program} {}: {}: {}", arguments.join(" "), done.status, why.trim()));
    }
    Ok(String::from_utf8_lossy(&done.stdout).into_owned())
}

/// Each card with an IPv4 address. The packets of virtax are IPv4 alone; what else a card has comes back with the
/// server's own system.
fn cards() -> Result<Vec<Card>, String> {
    if let Some(rule) = own_rule(&run("ip", &["-4", "rule", "show"], "")?) {
        return Err(format!("this server chooses routes by a rule of its own ({rule}), and that is not put back"));
    }
    let text = run("ip", &["-4", "-j", "address", "show"], "")?;
    let links: Vec<Value> = serde_json::from_str(&text).map_err(|error| format!("ip address: {error}"))?;
    let routes = run("ip", &["-4", "route", "show", "table", "main"], "")?;
    let mut found = Vec::new();
    for link in &links {
        let Some(name) = link["ifname"].as_str() else { continue };
        let card = Path::new(CARDS).join(name);
        if !card.join("device").exists() {
            continue;
        }
        let addresses = link["addr_info"].as_array().into_iter().flatten().filter_map(|at| {
            let metric = at["metric"].as_u64().map(|metric| format!(" metric {metric}")).unwrap_or_default();
            Some(format!("{}/{} brd +{metric}", at["local"].as_str()?, at["prefixlen"].as_u64()?))
        });
        found.push(Card {
            name: name.to_owned(),
            hardware: hardware_of(name)?,
            mtu: link["mtu"].as_u64().unwrap_or(1500),
            addresses: addresses.collect(),
            routes: routes_of(&routes, name),
        });
    }
    Ok(found)
}

pub(crate) fn hardware_of(device: &str) -> Result<String, String> {
    of_device(device, "address").map_err(|error| format!("the hardware address of {device}: {error}"))
}

fn of_device(device: &str, what: &str) -> std::io::Result<String> {
    Ok(fs::read_to_string(Path::new(CARDS).join(device).join(what))?.trim().to_owned())
}

/// Gives a device this hardware address for good. The one that the kernel has made up for it udev changes as soon as the
/// server's own system starts, and whoever has noted it by then sends to a device that is not there any more. One that was
/// set by hand udev leaves alone.
pub(crate) fn keep_hardware(device: &str, hardware: &str) -> Result<(), String> {
    /// NET_ADDR_SET in include/uapi/linux/netdevice.h
    const SET_BY_HAND: &str = "3";
    run("ip", &["link", "set", "dev", device, "address", hardware], "")?;
    let how = of_device(device, "addr_assign_type").map_err(|error| format!("{device}: {error}"))?;
    match hardware_of(device)? {
        now if now == hardware && how == SET_BY_HAND => Ok(()),
        now => Err(format!("{device} has the hardware address {now} (kind {how}) and not {hardware}")),
    }
}

/// The first rule for routes that a Linux does not have by itself.
fn own_rule(text: &str) -> Option<&str> {
    const EVERY_LINUX_HAS: [&str; 3] =
        ["0: from all lookup local", "32766: from all lookup main", "32767: from all lookup default"];
    let plain = |line: &str| line.split_whitespace().collect::<Vec<_>>().join(" ");
    text.lines().map(str::trim).find(|line| !line.is_empty() && !EVERY_LINUX_HAS.contains(&plain(line).as_str()))
}

/// The routes over a card in an order in which they can be made: first those that need no other router.
fn routes_of(text: &str, card: &str) -> Vec<String> {
    /// What `ip route` prints about a route and does not take back.
    const TOLD: [&str; 4] = ["linkdown", "dead", "offload", "trap"];
    let over = |line: &&str| line.split_whitespace().collect::<Vec<_>>().windows(2).any(|pair| pair == ["dev", card]);
    let mut found: Vec<String> = text
        .lines()
        .filter(over)
        .filter(|line| !line.contains(" proto kernel "))
        .map(|line| line.split_whitespace().filter(|word| !TOLD.contains(word)).collect::<Vec<_>>().join(" "))
        .collect();
    found.sort_by_key(|line| line.contains(" via "));
    found
}

#[cfg(test)]
pub(crate) mod made_up {
    use virtax_network_maps::Net;

    use super::*;

    pub const ID: [u8; 16] =
        [0x22, 0x72, 0xff, 0xb9, 0xc3, 0x10, 0x48, 0x1c, 0xae, 0x79, 0x45, 0xc2, 0x87, 0x55, 0x95, 0x61];

    pub fn table(name: &str, entries: &[(&[u8], &[u8])]) -> Table {
        let entries = entries.iter().map(|(key, value)| (key.to_vec(), value.to_vec())).collect();
        Table { map: Map { name: name.to_owned(), id: 1, key: 8, value: 1, most: 9 }, entries }
    }

    /// The entry of a net of virtax with this position.
    pub fn a_net(at: u64) -> Net {
        Net { network: 0x0123_4567_89ab_cdef, at, place: 7, kind: place::HERE, moved: 0, _pad: [0; 2] }
    }

    /// Another place, kind, network and mark of a move than in `a_net`, each alone and with its name.
    pub fn harmful(at: u64) -> [(&'static str, Net); 4] {
        let net = a_net(at);
        [
            ("place", Net { place: 8, ..net }),
            ("kind", Net { kind: place::THERE, ..net }),
            ("network", Net { network: net.network + 1, ..net }),
            ("the mark of a move", Net { moved: 1, ..net }),
        ]
    }

    pub fn bytes(net: Net) -> Vec<u8> {
        let Net { network, at, place, kind, moved, _pad } = net;
        [&network.to_ne_bytes()[..], &at.to_ne_bytes(), &place.to_ne_bytes(), &[kind, moved], &_pad].concat()
    }

    /// `a_list` of a server with one machine, whose net says this to the worker and to the ingress node.
    pub fn with_nets(worker: Net, ingress: Net) -> Known {
        let mut list = a_list(Shape::of(&[], &[]));
        for (node, net) in [(&mut list.worker, worker), (&mut list.ingress, ingress)] {
            node.as_mut().expect("it has one").tables.push(table(names::NETS, &[(&[10, 64, 0, 2], &bytes(net))]));
        }
        list
    }

    pub fn a_list(kernel: Shape) -> Known {
        let here = Ipv4Addr::new(192, 0, 2, 7);
        let node = |tables| Node {
            addresses: "10.64.0.0/10".to_owned(),
            gateway: here,
            this: here,
            underlay: here,
            mtu: 1450,
            name_servers: Vec::new(),
            outside: None,
            edges: Vec::new(),
            answered_from: Vec::new(),
            tables,
            flows: Vec::new(),
        };
        Known {
            boot: written(ID),
            number: 3,
            cards: Vec::new(),
            alone: None,
            worker: Some(node(Vec::new())),
            ingress: Some(node(vec![table(names::PUBLIC, &[(&[192, 0, 2, 7, 0x78, 0xa8, 6, 0], &[1])])])),
            taps: vec![Tap { name: "virtax-x1".to_owned(), address: Ipv4Addr::new(10, 64, 0, 2), device: 7 }],
            tapped: None,
            settings: Vec::new(),
            connections: None,
            kernel,
        }
    }
}

#[cfg(test)]
mod tests {
    use virtax_network_maps::Net;

    use super::made_up::*;
    use super::*;

    /// A device whose number cannot be read is not a device that is gone: else its machine would be missing in the list,
    /// and nothing would say so.
    #[test]
    fn a_device_whose_number_cannot_be_read_is_an_error() {
        // A folder of its own: the tests of a program run beside each other, and one in follow.rs has its own.
        let folder = std::env::temp_dir().join(format!("raise-net-numbers-{}", std::process::id()));
        let device = |name: &str, index: Option<&str>| {
            fs::create_dir_all(folder.join(name)).expect("a folder");
            if let Some(index) = index {
                fs::write(folder.join(name).join("ifindex"), index).expect("written");
            }
        };
        device("tap1", Some("7\n"));
        // One that is taken away right now has lost its number already, and the bonding driver puts a file there.
        device("gone", None);
        fs::write(folder.join("bonding_masters"), "bond0\n").expect("written");
        let fine = numbers_in(&folder);
        device("tap2", Some("seven\n"));
        let unparsed = numbers_in(&folder);
        fs::remove_file(folder.join("tap2/ifindex")).expect("removed");
        fs::create_dir(folder.join("tap2/ifindex")).expect("a folder in its place");
        let unread = numbers_in(&folder);
        fs::remove_dir_all(&folder).expect("removed");
        assert_eq!(fine, Ok(vec![(7, "tap1".to_owned())]));
        assert!(unparsed.as_ref().is_err_and(|why| why.contains("tap2/ifindex")), "{unparsed:?}");
        assert!(unread.as_ref().is_err_and(|why| why.contains("tap2/ifindex")), "{unread:?}");
    }

    #[test]
    fn only_the_owner_can_read_the_list() {
        use std::os::unix::fs::PermissionsExt;
        let folder = std::env::temp_dir().join(format!("raise-net-known-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("a folder");
        let (file, new) = (folder.join("net.json"), folder.join("net.new"));
        // What was left half written, for everybody to read.
        fs::write(&new, "{").expect("a file");
        fs::set_permissions(&new, fs::Permissions::from_mode(0o666)).expect("a mode");
        let list = a_list(Shape::of(&[], &[]));
        list.write(&file).expect("it is written");
        assert_eq!(Known::read(&file), Ok(list));
        assert_eq!(fs::metadata(&file).expect("it is there").permissions().mode() & 0o777, 0o600);
        assert!(!new.exists());
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn what_came_after_the_list_is_named() {
        let list = a_list(Shape::of(&[], &[]));
        assert_eq!(list.lacks(&Known { number: 0, ..list.clone() }), [""; 0]);
        let mut now = list.clone();
        now.taps.push(Tap { name: "virtax-x2".to_owned(), address: Ipv4Addr::new(10, 64, 0, 3), device: 8 });
        now.ingress.as_mut().expect("it has one").tables[0].entries =
            vec![(vec![192, 0, 2, 7, 0x78, 0xa8, 6, 0], vec![2]), (vec![192, 0, 2, 7, 0x78, 0xa8, 17, 0], vec![1])];
        let found = list.lacks(&now);
        assert_eq!(found.len(), 3, "{found:?}");
        assert!(found[0].contains("10.64.0.3 came after"), "{found:?}");
        assert!(found[1].contains("192.0.2.7:30888/tcp leads elsewhere"), "{found:?}");
        assert!(found[2].contains("192.0.2.7:30888/udp came after"), "{found:?}");
        // Less than before is a change as well.
        assert_eq!(now.lacks(&list), ["the public port 192.0.2.7:30888/tcp leads elsewhere since the last list"]);
        let gone = Known { taps: Vec::new(), ..list.clone() };
        assert_eq!(list.lacks(&gone), ["the network has changed since the last list"]);
        let earlier = Known { boot: "another".to_owned(), ..list.clone() };
        assert_eq!(earlier.lacks(&list), ["the list of the network is of an earlier start of this server"]);
    }

    #[test]
    fn a_later_position_of_a_net_is_nothing_that_a_list_lacks() {
        let list = with_nets(a_net(5), a_net(5));
        let changed = ["the network has changed since the last list"];
        assert_eq!(list.lacks(&with_nets(a_net(6), a_net(u64::MAX))), [""; 0]);
        assert_eq!(list.lacks(&with_nets(a_net(4), a_net(5))), changed, "one that went back");
        assert_eq!(list.lacks(&with_nets(a_net(5), a_net(4))), changed, "one that went back");
        for at in [4, 5, 6] {
            for (what, net) in harmful(at) {
                assert_eq!(list.lacks(&with_nets(net, a_net(6))), changed, "{what} at the worker, {at}");
                assert_eq!(list.lacks(&with_nets(a_net(6), net)), changed, "{what} at the ingress node, {at}");
            }
        }
    }

    #[test]
    fn whatever_else_changes_is_something_that_a_list_lacks() {
        let list = Known {
            alone: Some(Alone {
                up: Vec::new(),
                namespace: String::new(),
                hardware: String::new(),
                ports: table(names::SINGLE_NODE_PORTS, &[(&[1], &[1])]),
            }),
            tapped: Some(table(names::TAPS, &[(&[7, 0, 0, 0], &[10, 64, 0, 2])])),
            ..with_nets(a_net(5), a_net(5))
        };
        assert!(list.still(&list.clone()) && list.still(&Known { number: list.number + 1, ..list.clone() }));
        type Change<'a> = (&'a str, &'a dyn Fn(&mut Known));
        let changes: [Change; 26] = [
            ("boot", &|now| now.boot.push('1')),
            ("cards", &|now| {
                let (name, hardware) = (String::new(), String::new());
                now.cards.push(Card { name, hardware, mtu: 1500, addresses: Vec::new(), routes: Vec::new() });
            }),
            ("alone", &|now| now.alone = None),
            ("alone.up", &|now| node_alone(now).up.push(String::new())),
            ("alone.namespace", &|now| node_alone(now).namespace.push('1')),
            ("alone.hardware", &|now| node_alone(now).hardware.push('1')),
            ("alone.ports", &|now| node_alone(now).ports.entries[0].1 = vec![2]),
            ("worker", &|now| now.worker = None),
            ("ingress", &|now| now.ingress = None),
            ("addresses", &|now| node(now).addresses.push('1')),
            ("gateway", &|now| node(now).gateway = Ipv4Addr::LOCALHOST),
            ("this", &|now| node(now).this = Ipv4Addr::LOCALHOST),
            ("underlay", &|now| node(now).underlay = Ipv4Addr::LOCALHOST),
            ("mtu", &|now| node(now).mtu += 1),
            ("name_servers", &|now| node(now).name_servers.push(Ipv4Addr::LOCALHOST)),
            ("outside", &|now| node(now).outside = Some(Outside { card: String::new(), ports: None })),
            ("edges", &|now| node(now).edges.push(String::new())),
            ("answered_from", &|now| node(now).answered_from.push(String::new())),
            ("a table more", &|now| node(now).tables.push(table(names::HOSTS, &[]))),
            ("a map of another number", &|now| node(now).tables[0].map.id += 1),
            ("a net less", &|now| node(now).tables[0].entries.clear()),
            ("a net at another address", &|now| node(now).tables[0].entries[0].0 = vec![10, 64, 0, 3]),
            ("flows", &|now| node(now).flows.push(table(names::FLOWS, &[]).map)),
            ("taps", &|now| now.taps.clear()),
            ("tapped", &|now| now.tapped.as_mut().expect("it has it").entries[0].1 = vec![10, 64, 0, 3]),
            ("connections", &|now| now.connections = Some([1, 1])),
        ];
        for (what, change) in changes {
            let mut now = list.clone();
            change(&mut now);
            assert!(!list.still(&now) && !now.still(&list), "{what}");
        }
        let settings = vec![(String::new(), String::new())];
        assert!(!list.still(&Known { settings, ..list.clone() }));
        assert!(!list.still(&Known { kernel: Shape::of(&[("a place", 1)], &[]), ..list.clone() }));
    }

    fn node(list: &mut Known) -> &mut Node {
        list.worker.as_mut().expect("it has one")
    }

    fn node_alone(list: &mut Known) -> &mut Alone {
        list.alone.as_mut().expect("it is by itself")
    }

    #[test]
    fn a_look_that_finds_only_later_positions_finds_nothing_new() {
        let look = |net: Net, taps: Result<Table, String>| {
            Look(vec![
                (PIN_DIRECTORY, names::NETS, Ok(table(names::NETS, &[(&[10, 64, 0, 2], &bytes(net))]))),
                (PIN_DIRECTORY, names::TAPS, taps),
            ])
        };
        let none = || Err("there is none".to_owned());
        let before = look(a_net(5), none());
        assert!(before.still(&look(a_net(5), none())) && before.still(&look(a_net(9), none())));
        assert!(!before.still(&look(a_net(4), none())));
        for (what, net) in harmful(9) {
            assert!(!before.still(&look(net, none())), "{what}");
        }
        let taps = || Ok(table(names::TAPS, &[]));
        assert!(!before.still(&look(a_net(5), taps())) && !look(a_net(5), taps()).still(&before));
        assert!(!before.still(&look(a_net(5), Err("another reason".to_owned()))));
        // What the list is made of is what the look found.
        let found = before.at(Path::new(PIN_DIRECTORY), names::NETS).expect("it was looked at");
        assert_eq!(found.entries[0].1, bytes(a_net(5)));
        assert_eq!(before.at(Path::new(PIN_DIRECTORY), names::TAPS).err(), none().err());
        assert!(before.at(Path::new(INGRESS_PINS), names::NETS).is_err(), "the other node has its own");
    }

    #[test]
    fn only_the_list_of_the_start_that_crashed_is_taken() {
        use raise_dead::made_up::{self, BEGINS, BUILD, SMALL, SMALL_AT, TOLD, pages};
        let list = a_list(Shape::of(&[(BOOT_ID, SMALL + 8)], &[]));
        assert_eq!(list.boot, "2272ffb9-c310-481c-ae79-45c287559561");
        let pages = pages();
        pages.write(SMALL_AT + 8, &ID);
        let dead = || Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        // The memory itself counts more than what somebody was told.
        assert_eq!(list.is_of(Ok(&dead()), Some("another")), Ok(()));
        pages.write(SMALL_AT + 8, &[0; 16]);
        let why = list.is_of(Ok(&dead()), Some(&list.boot)).expect_err("another start");
        assert!(why.ends_with("and start 00000000-0000-0000-0000-000000000000 crashed"), "{why}");
        let unread = || Err::<&Dead<&made_up::Pages>, _>("encrypted".to_owned());
        assert_eq!(list.is_of(unread(), Some(&list.boot)), Ok(()));
        assert!(list.is_of(unread(), Some("another")).is_err());
        for told in [None, Some("")] {
            let why = list.is_of(unread(), told).expect_err("nobody knows which start crashed");
            assert!(why.contains("encrypted") && why.contains("RAISE_BOOT"), "{why}");
        }
    }

    #[test]
    fn the_pins_say_what_a_server_is() {
        let root = std::env::temp_dir().join(format!("raise-net-pins-{}", std::process::id()));
        let (pins, own, single) = (root.join("virtax-net"), root.join("virtax-ingress"), root.join("single"));
        let of = || Networks::of(&pins, &own, &single);
        fs::create_dir_all(&pins).expect("a folder");
        assert_eq!(of(), Err("virtax has opened no network on this server".to_owned()));
        let pin = |folder: &Path, name: &str| fs::write(folder.join(name), "").expect("a file");
        pin(&pins, names::CONFIG);
        assert_eq!(of(), Ok(Networks { worker: Some(&pins), ingress: None, alone: false }));
        pin(&pins, names::PUBLIC);
        assert_eq!(of(), Ok(Networks { worker: None, ingress: Some(&pins), alone: false }));
        // An ingress node in a namespace of its own, and nothing by which the host leads packets there.
        fs::create_dir(&own).expect("a folder");
        assert!(of().is_err());
        fs::remove_file(pins.join(names::PUBLIC)).expect("it was there");
        fs::create_dir(&single).expect("a folder");
        pin(&single, names::SINGLE_NODE_PORTS);
        assert_eq!(of(), Ok(Networks { worker: Some(&pins), ingress: Some(&own), alone: true }));
        fs::remove_dir_all(&root).expect("the folder goes away");
    }

    #[test]
    fn the_devices_of_an_ingress_node_are_read_from_their_pins() {
        let folder = std::env::temp_dir().join(format!("raise-net-edges-{}", std::process::id()));
        assert_eq!(devices_in(&folder), Ok(Vec::new()));
        for pin in ["lan:1", "enp1s0"] {
            fs::create_dir_all(folder.join(pin)).expect("a name in it");
        }
        assert_eq!(devices_in(&folder), Ok(vec!["enp1s0".to_owned(), "lan.1".to_owned()]));
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn a_node_on_a_device_that_is_not_put_back_waits_for_it() {
        let card = |name: &str, address: &str| Card {
            name: name.to_owned(),
            hardware: "02:01".to_owned(),
            mtu: 1500,
            addresses: vec![address.to_owned()],
            routes: Vec::new(),
        };
        let mut list = a_list(Shape::of(&[], &[]));
        list.cards = vec![card("enp1s0", "198.51.100.7/24 brd +"), card("enp2s0", "192.0.2.7/24 brd + metric 100")];
        assert!(list.waits().is_empty());
        let whole = list.clone();
        let with = |edges: &[&str]| {
            let mut list = whole.clone();
            list.ingress.as_mut().expect("it has one").edges = edges.iter().map(|&name| name.to_owned()).collect();
            list
        };
        assert!(with(&["enp1s0", "enp2s0"]).waits().is_empty());
        // A card can have a dot in its own name, and the pin of it has none.
        let mut dotted = with(&[&device_of("lan:1")]);
        dotted.cards.push(card("lan.1", "203.0.113.7/24 brd +"));
        assert!(dotted.waits().is_empty());
        for name in ["bond0", "br0", "eth0.2063"] {
            let notes = &with(&["enp1s0", name]).waits()[..];
            let begins = format!("{name}, on which the ingress node takes its callers, is no card");
            assert!(matches!(notes, [note] if note.starts_with(&begins)), "{notes:?}");
        }
        let both = with(&["bond0", "enp1s0", "eth0.2063"]).waits();
        assert!(
            matches!(&both[..], [one, two] if one.starts_with("bond0, ") && two.starts_with("eth0.2063, ")),
            "{both:?}"
        );
        // How much longer is known of two crashes only, and no promise.
        assert!(both.iter().all(|note| note.contains(" again, longer than with a card") && !note.contains("seconds")));
        // A caller that only listens hears nothing more, so both kinds of notes about callers say who has to speak.
        let speaks = "when its caller sends something";
        assert!(both.iter().all(|note| note.ends_with(speaks)));
        // The address in the cluster is on a bond, so no card has it.
        list.cards[1].addresses.clear();
        let begins = "192.0.2.7, this server's address in the cluster, is on no card";
        let waits = |list: &Known| {
            let notes = list.waits();
            assert!(notes.iter().all(|note| note.starts_with(begins)), "{notes:?}");
            [notes.len(), notes.iter().filter(|note| note.contains("their network, to the outside too")).count()]
        };
        // A server of a cluster has one of the two nodes, and only a worker has machines.
        list.worker.take();
        assert_eq!(waits(&list), [1, 0]);
        assert!(list.waits()[0].ends_with(speaks));
        std::mem::swap(&mut list.worker, &mut list.ingress);
        assert_eq!(waits(&list), [1, 1]);
        assert!(!list.waits()[0].contains(speaks));
        // Of a server alone the ingress node and that address are on a pair that raise-net makes again.
        let mut alone = with(&["vx-ing0"]);
        alone.cards.clear();
        assert_eq!(alone.waits().len(), 3);
        let ports = Table { map: Map { name: String::new(), id: 1, key: 8, value: 1, most: 9 }, entries: Vec::new() };
        alone.alone = Some(Alone { namespace: String::new(), hardware: String::new(), up: Vec::new(), ports });
        assert!(alone.waits().is_empty());
    }

    #[test]
    fn an_ingress_node_of_a_cluster_is_silent_on_the_ports_in_use() {
        let mut list = a_list(Shape::of(&[], &[]));
        let port = |port: u16, protocol: u8| {
            let [high, low] = port.to_be_bytes();
            (vec![192, 0, 2, 7, high, low, protocol, 0], vec![1])
        };
        list.ingress.as_mut().expect("it has one").tables[0].entries =
            vec![port(30002, 6), port(30000, 6), port(30001, 6), port(65535, 6), port(30003, 17)];
        assert_eq!(list.public_ports(&[port(30001, 6)]), Ok(vec![30000..=30002, 65535..=65535]));
        assert_eq!(list.public_ports(&[port(65534, 6)]), Ok(vec![30000..=30002, 65534..=65535]));
        list.ingress = None;
        assert_eq!(list.public_ports(&[]), Ok(Vec::new()));
    }

    #[test]
    fn the_blocks_are_read_as_virtax_writes_them() {
        use virtax_network_maps::{Block, Blocks, MOST_BLOCKS};
        let mut value = vec![0; size_of::<Blocks>()];
        assert_eq!(blocks(&value), Ok(Vec::new()));
        value[0] = 2;
        value[4..20].copy_from_slice(&[192, 0, 2, 0, 255, 255, 255, 0, 198, 51, 100, 7, 255, 255, 255, 255]);
        assert_eq!(blocks(&value), Ok(vec!["192.0.2.0/24".to_owned(), "198.51.100.7/32".to_owned()]));
        assert_eq!((size_of::<Block>(), size_of::<Blocks>()), (8, 4 + 8 * MOST_BLOCKS));
        value[0] = 17;
        assert!(blocks(&value).is_err());
        assert!(blocks(&[]).is_err());
    }

    #[test]
    fn a_setting_is_read_as_the_unit_reads_it() {
        let text = "# a word\nOTHER=1\nARGS=\"--outside enp1s0 --public-ports 30000-32767\"\n";
        assert_eq!(value_of(text, "ARGS").as_deref(), Some("--outside enp1s0 --public-ports 30000-32767"));
        assert_eq!(value_of("ARGS=one\nARGS='two'", "ARGS").as_deref(), Some("two"));
        assert_eq!(value_of("MORE_ARGS=one", "ARGS"), None);
    }

    #[test]
    fn the_ports_for_machines_leave_out_those_given_out() {
        let of = |text: &str| outside(&words(text));
        let found = |ports| Ok(Some(Outside { card: "eth0".to_owned(), ports }));
        assert_eq!(of("--outside eth0 --public-ports 30000-32767"), found(Some(32768..=65535)));
        assert_eq!(of("--outside=eth0 --public-ports=30000-32767"), found(Some(32768..=65535)));
        assert_eq!(of("--outside eth0"), found(None));
        assert_eq!(of("--public-ports 30000-32767"), Ok(None));
        assert!(of("--outside eth0 --public-ports many").is_err());
    }

    #[test]
    fn routes_come_back_in_an_order_that_works() {
        let text = "default via 192.0.2.1 dev eth0 proto static onlink \n\
                    192.0.2.0/24 dev eth0 proto kernel scope link src 192.0.2.7 \n\
                    198.51.100.0/24 dev eth01 scope link \n\
                    203.0.113.1 dev eth0 proto dhcp scope link linkdown \n";
        assert_eq!(
            routes_of(text, "eth0"),
            ["203.0.113.1 dev eth0 proto dhcp scope link", "default via 192.0.2.1 dev eth0 proto static onlink"]
        );
    }

    #[test]
    fn a_rule_of_its_own_for_routes_is_seen() {
        let plain = "0:\tfrom all lookup local\n32766:\tfrom all lookup main\n32767:\tfrom all lookup default\n";
        assert_eq!(own_rule(plain), None);
        let more = format!("{plain}5210:\tfrom all fwmark 0x80000/0xff0000 lookup main\n");
        assert_eq!(own_rule(&more), Some("5210:\tfrom all fwmark 0x80000/0xff0000 lookup main"));
        assert_eq!(
            own_rule("0:\tfrom all lookup local\n100:\tfrom all lookup 100\n"),
            Some("100:\tfrom all lookup 100")
        );
    }

    #[test]
    fn the_place_and_the_kind_are_where_virtax_writes_them() {
        use std::mem::offset_of;
        let places = [*POSITION.start(), *POSITION.end() + 1, KIND];
        assert_eq!(places, [offset_of!(Net, at), offset_of!(Net, place), offset_of!(Net, kind)]);
        assert_eq!((*PLACE.start(), *PLACE.end() + 1), (offset_of!(Net, place), offset_of!(Net, kind)));
        assert_eq!(bytes(a_net(5)).len(), size_of::<Net>());
    }
}
