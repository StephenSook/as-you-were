//! What the second Linux has to know to make the network again, taken from the one that runs.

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
use crate::hash::{self, Map};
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
pub(crate) const MOST_CONNECTIONS: &str = "/proc/sys/net/netfilter/nf_conntrack_max";
pub(crate) const CONNECTION_ROWS: &str = "/proc/sys/net/netfilter/nf_conntrack_buckets";
/// Where the place and the kind of a net are in its entry.
pub(crate) const PLACE: RangeInclusive<usize> = 16..=19;
const KIND: usize = 20;

/// What the state of the cluster says about machines and nodes. Connections are not in it, and neither is what
/// `Network::open` writes by itself.
const STATE: [&str; 6] = [names::NETS, names::EGRESS, names::HOSTS, names::UNDERLAYS, names::SERVICES, names::NODES];
/// What the ingress node has beside that.
const PUBLIC: [&str; 3] = [names::PUBLIC, names::FROM_WORKER, names::SEGMENTS];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Known {
    /// The start of the server that this is about, and the how many-th list of that start it is.
    pub boot: String,
    pub number: u64,
    pub cards: Vec<Card>,
    /// The words after `virtax-ingress single-node up`.
    pub single_node: Vec<String>,
    /// The network namespace of the ingress node.
    pub namespace: String,
    pub worker: Node,
    pub ingress: Node,
    pub taps: Vec<Tap>,
    /// The public ports that the host hands to the ingress node.
    pub ports: Table,
    /// The kernel's settings for networks, by their place in /proc/sys/net.
    pub settings: Vec<(String, String)>,
    /// How many connections the kernel's table may hold, and in how many rows. The second Linux has less memory and
    /// would take fewer than there can be.
    pub connections: [u32; 2],
    /// Where the table of connections lies in the memory of the kernel that runs now.
    pub kernel: Shape,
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

/// One of the two networks that virtax opens on a single server.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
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
    pub tables: Vec<Table>,
    /// The maps with the connections. They are read out of the dead kernel's memory, since they change with each packet.
    pub flows: Vec<Map>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Tap {
    pub name: String,
    pub address: Ipv4Addr,
}

impl Known {
    /// Reads the network of the running server. What this cannot make again is an error, because a server with it
    /// would come back with less than it had.
    pub fn now(kernel: Shape) -> Result<Self, String> {
        let single_node = words(&setting("single-node.env", "VIRTAX_SINGLE_NODE_ARGS")?);
        let outside = outside(&words(&setting("worker.env", "VIRTAX_WORKER_ARGS")?))?;
        let cards = cards()?;
        if let Some(Outside { card, .. }) = &outside
            && !cards.iter().any(|known| known.name == *card)
        {
            return Err(format!("{card} is no card of this server with an IPv4 address, and nothing else is put back"));
        }
        let pins = Path::new(PIN_DIRECTORY);
        if !Table::read(pins, names::SCOPED_TAPS)?.entries.is_empty() {
            return Err("a machine here is in a connected network, and that is not put back".to_owned());
        }
        if Table::read(pins, names::FABRIC)?.entries.iter().any(|(_, value)| value.iter().any(|byte| *byte != 0)) {
            return Err("this server is part of a fabric, and that is not put back".to_owned());
        }
        let devices = devices()?;
        let mut taps = Vec::new();
        for (key, value) in Table::read(pins, names::TAPS)?.entries {
            let index = number(&key)?;
            // A tap that is taken away right now has lost its device before its entry.
            if let Some((_, name)) = devices.iter().find(|(number, _)| *number == index) {
                taps.push(Tap { name: name.clone(), address: address(&value)? });
            }
        }
        taps.sort_by(|one, two| one.name.cmp(&two.name));
        let mut worker = Node::take(pins, &STATE, &flows::OF_WORKER, outside)?;
        worker.keep_only(&taps);
        Ok(Self {
            boot: read(BOOT)?,
            number: 0,
            settings: ground::settings(cards.iter().map(|card| card.name.as_str()))?,
            cards,
            namespace: flag(&single_node, "--namespace").pop().unwrap_or("vx-ingress").to_owned(),
            single_node,
            worker,
            ingress: Node::take(
                Path::new(INGRESS_PINS),
                &[STATE.as_slice(), &PUBLIC].concat(),
                &flows::OF_INGRESS,
                None,
            )?,
            taps,
            ports: Table::read(Path::new(SINGLE_NODE_PIN_DIRECTORY), names::SINGLE_NODE_PORTS)?,
            connections: [number_in(MOST_CONNECTIONS)?, number_in(CONNECTION_ROWS)?],
            kernel,
        })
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
        let had = self.ingress.entries_in(names::PUBLIC);
        for (key, entry) in now.ingress.entries_in(names::PUBLIC) {
            match had.iter().find(|(known, _)| known == key) {
                Some((_, known)) if known == entry => {}
                Some(_) => found.push(format!("the public port {} leads elsewhere since the last list", port(key))),
                None => found.push(format!("the public port {} came after the last list", port(key))),
            }
        }
        // Whatever else is another matter: a net that went away, a route, a setting.
        if found.is_empty() && *self != (Self { number: self.number, ..now.clone() }) {
            found.push("the network has changed since the last list".to_owned());
        }
        found
    }

    /// The ports that callers from outside can have been given.
    pub(crate) fn public_ports(&self) -> Result<Vec<RangeInclusive<u16>>, String> {
        spans(&self.single_node)
    }

    /// Refuses a list of another start than the one that crashed: machines and ports came and went since. `dead` is that
    /// start's memory. Where it cannot be read, `told` counts, the boot id that whoever began this Linux knows.
    pub fn is_of(&self, dead: Result<&Dead<impl Memory>, String>, told: Option<&str>) -> Result<(), String> {
        let from_memory = dead.and_then(|dead| {
            let mut bytes = [0; 16];
            dead.read(self.kernel.address(BOOT_ID)?, &mut bytes).map(|()| written(bytes))
        });
        match (from_memory.ok(), told.filter(|told| !told.is_empty())) {
            (Some(crashed), _) if crashed != self.boot => Err(crashed),
            (None, Some(crashed)) if crashed != self.boot => Err(crashed.to_owned()),
            _ => Ok(()),
        }
        .map_err(|crashed| format!("the list is of start {} of this server, and start {crashed} crashed", self.boot))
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

impl Node {
    fn take(pins: &Path, tables: &[&str], flows: &[&str], outside: Option<Outside>) -> Result<Self, String> {
        let config = Table::read(pins, names::CONFIG)?;
        let Some((_, value)) = config.entries.first().filter(|(_, value)| value.len() == size_of::<Config>()) else {
            return Err(format!("{}/{} is of another build of virtax", pins.display(), names::CONFIG));
        };
        // SAFETY: there are as many bytes as the structure has, and it holds only numbers, for which any byte is good.
        let config = unsafe { std::ptr::read_unaligned(value.as_ptr().cast::<Config>()) };
        let mask = u32::from_be_bytes(config.mask);
        let first = Ipv4Addr::from(u32::from_be_bytes(config.gateway) & mask);
        let folder = pins.join("edges");
        let mut edges = Vec::new();
        if folder.exists() {
            for pin in fs::read_dir(&folder).map_err(|error| format!("{}: {error}", folder.display()))? {
                let pin = pin.map_err(|error| format!("{}: {error}", folder.display()))?;
                edges.push(pin.file_name().to_string_lossy().into_owned());
            }
        }
        edges.sort();
        Ok(Self {
            addresses: format!("{first}/{}", mask.leading_ones()),
            gateway: config.gateway.into(),
            this: config.this.into(),
            underlay: config.underlay.into(),
            mtu: config.mtu,
            name_servers: config.name_servers.iter().take(config.servers.into()).map(|at| (*at).into()).collect(),
            outside,
            edges,
            tables: tables.iter().map(|name| Table::read(pins, name)).collect::<Result<_, _>>()?,
            flows: maps(pins, flows)?,
        })
    }

    /// Leaves out a net that is on this server and has no tap: its number is that of no device or of another one.
    fn keep_only(&mut self, taps: &[Tap]) {
        for table in self.tables.iter_mut().filter(|table| table.name == names::NETS) {
            table.entries.retain(|(key, value)| {
                !is_here(value) || address(key).is_ok_and(|at| taps.iter().any(|tap| tap.address == at))
            });
        }
    }

    fn entries_in(&self, name: &str) -> &[(Vec<u8>, Vec<u8>)] {
        self.tables.iter().find(|table| table.name == name).map_or(&[], |table| &table.entries)
    }

    /// The addresses that are the keys of a table.
    pub(crate) fn addresses_in(&self, name: &str) -> Result<Vec<Ipv4Addr>, String> {
        let entries = self.tables.iter().filter(|table| table.name == name).flat_map(|table| &table.entries);
        let mut found = entries.map(|(key, _)| address(key)).collect::<Result<Vec<_>, _>>()?;
        found.sort();
        Ok(found)
    }
}

/// Where things lie in the memory of the kernel that runs now.
pub fn kernel() -> Result<Shape, String> {
    Shape::take(&[&nat::WANTED[..], &[hash::WANTED, flows::WANTED, WANTED]].concat())
}

/// Everything of virtax' tables that goes into the list, in a fraction of a millisecond.
pub fn look() -> Result<Vec<Table>, String> {
    let (worker, ingress) = (Path::new(PIN_DIRECTORY), Path::new(INGRESS_PINS));
    let of = |pins, names: &[&str]| names.iter().map(|name| Table::read(pins, name)).collect::<Vec<_>>();
    let mut found = of(worker, &[&STATE[..], &[names::TAPS, names::SCOPED_TAPS, names::FABRIC]].concat());
    found.extend(of(ingress, &[&STATE[..], &PUBLIC].concat()));
    found.extend(of(Path::new(SINGLE_NODE_PIN_DIRECTORY), &[names::SINGLE_NODE_PORTS]));
    found.into_iter().collect()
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

fn number(bytes: &[u8]) -> Result<u32, String> {
    <[u8; 4]>::try_from(bytes).map(u32::from_ne_bytes).map_err(|_| format!("{bytes:?} is no number of a device"))
}

/// A boot id as Linux writes it.
fn written(id: [u8; 16]) -> String {
    let digits: String = id.iter().map(|byte| format!("{byte:02x}")).collect();
    [&digits[..8], &digits[8..12], &digits[12..16], &digits[16..20], &digits[20..]].join("-")
}

/// The address, the port and the protocol that are the key of a public port.
fn port(key: &[u8]) -> String {
    match *key {
        [a, b, c, d, high, low, protocol, _] => {
            let protocol = match i32::from(protocol) {
                libc::IPPROTO_TCP => "tcp".to_owned(),
                libc::IPPROTO_UDP => "udp".to_owned(),
                other => other.to_string(),
            };
            format!("{}:{}/{protocol}", Ipv4Addr::new(a, b, c, d), u16::from_be_bytes([high, low]))
        }
        _ => format!("{key:?}"),
    }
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
    let mut found = Vec::new();
    for device in fs::read_dir(CARDS).map_err(|error| format!("{CARDS}: {error}"))?.flatten() {
        let index = fs::read_to_string(device.path().join("ifindex")).unwrap_or_default();
        if let Ok(index) = index.trim().parse() {
            found.push((index, device.file_name().to_string_lossy().into_owned()));
        }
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
        let hardware = fs::read_to_string(card.join("address"))
            .map_err(|error| format!("the hardware address of {name}: {error}"))?;
        let addresses = link["addr_info"].as_array().into_iter().flatten().filter_map(|at| {
            let metric = at["metric"].as_u64().map(|metric| format!(" metric {metric}")).unwrap_or_default();
            Some(format!("{}/{} brd +{metric}", at["local"].as_str()?, at["prefixlen"].as_u64()?))
        });
        found.push(Card {
            name: name.to_owned(),
            hardware: hardware.trim().to_owned(),
            mtu: link["mtu"].as_u64().unwrap_or(1500),
            addresses: addresses.collect(),
            routes: routes_of(&routes, name),
        });
    }
    Ok(found)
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
mod tests {
    use super::*;

    const ID: [u8; 16] =
        [0x22, 0x72, 0xff, 0xb9, 0xc3, 0x10, 0x48, 0x1c, 0xae, 0x79, 0x45, 0xc2, 0x87, 0x55, 0x95, 0x61];

    fn table(name: &str, entries: &[(&[u8], &[u8])]) -> Table {
        let entries = entries.iter().map(|(key, value)| (key.to_vec(), value.to_vec())).collect();
        Table { name: name.to_owned(), key: 8, value: 1, entries }
    }

    fn a_list(kernel: Shape) -> Known {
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
            tables,
            flows: Vec::new(),
        };
        Known {
            boot: written(ID),
            number: 3,
            cards: Vec::new(),
            single_node: Vec::new(),
            namespace: "vx-ingress".to_owned(),
            worker: node(Vec::new()),
            ingress: node(vec![table(names::PUBLIC, &[(&[192, 0, 2, 7, 0x78, 0xa8, 6, 0], &[1])])]),
            taps: vec![Tap { name: "virtax-x1".to_owned(), address: Ipv4Addr::new(10, 64, 0, 2) }],
            ports: table(names::SINGLE_NODE_PORTS, &[]),
            settings: Vec::new(),
            connections: [1, 1],
            kernel,
        }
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
        now.taps.push(Tap { name: "virtax-x2".to_owned(), address: Ipv4Addr::new(10, 64, 0, 3) });
        now.ingress.tables[0].entries =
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
        // Then nothing is known about it, and the answer of `put` says that no connection was found.
        assert_eq!(list.is_of(unread(), None), Ok(()));
        assert_eq!(list.is_of(unread(), Some("")), Ok(()));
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
        use virtax_network_maps::Net;
        assert_eq!((*PLACE.start(), KIND), (offset_of!(Net, place), offset_of!(Net, kind)));
    }
}
