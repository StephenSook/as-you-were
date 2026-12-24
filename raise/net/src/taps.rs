//! Makes the network of the server again, before any machine runs.
//!
//! It stops where a restart of virtax' worker would begin: devices, taps, programs and maps are there under the names
//! and pins that the worker looks for. The card stays down until all of it is there, so no packet meets a half-made
//! network.

use std::fs;
use std::net::Ipv4Addr;
use std::ops::RangeInclusive;
use std::path::Path;
use std::time::Instant;
use std::{io, thread};

use raise_dead::{Dead, Vmcore};
use virtax_network::{Edge, Network, Outside, Scope, Settings};
use virtax_network_maps::{PIN_DIRECTORY, SINGLE_NODE_PIN_DIRECTORY, names};

use crate::flows::{self, Flows, NoRoom, OF_INGRESS, OF_WORKER, REMEMBERED};
use crate::ground;
use crate::known::{CARDS, Card, INGRESS_PINS, Known, Node, PLACE, Tap, address, is_here, run};
use crate::last::{self, Keys};
use crate::left::LeftOut;
use crate::nat;
use crate::tables::{Pinned, Table, write};

/// The device of virtax by which this host reaches the machines, and the mark of the routes that are virtax' own.
const DEVICE: &str = "virtax-net0";
const PROTOCOL: &str = "157";
/// The nft table that keeps this Linux from answering for machines that are not back.
const SILENCE: &str = "raise-net";

/// What was done and how many microseconds it took, in the order in which it ended.
pub type Steps = Vec<(String, u128)>;

#[derive(Debug)]
pub struct Done {
    pub steps: Steps,
    /// From where virtax' tables come, and how many machines have a tap.
    pub keys: Keys,
    pub taps: usize,
    /// Settings of the kernel that this one does not take.
    pub refused: Vec<String>,
    /// What became of the connections that machines had opened to the outside. If they cannot be had, that is no reason
    /// to give up the machines: their far ends are told, and everything else goes on.
    pub opened: Result<nat::Counted, String>,
    /// The same for the connections that virtax' packet programs lead themselves.
    pub led: Result<Vec<flows::Counted>, String>,
    /// One line for each machine that lost connections, and for what nobody can know of.
    pub left_out: Vec<String>,
}

/// Says which step failed, and how long each one took.
struct Watch {
    of: &'static str,
    steps: Steps,
}

impl Watch {
    fn new(of: &'static str) -> Self {
        Self { of, steps: Steps::new() }
    }

    fn step<T>(&mut self, name: &str, make: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        let from = Instant::now();
        let made = make();
        let name = format!("{}{name}", self.of);
        let made = made.map_err(|why| format!("{name}: {why}"));
        self.steps.push((name, from.elapsed().as_micros()));
        made
    }
}

/// What stands here already is newer than any list: another `put` or virtax itself has made it.
fn not_yet(pins: &[&str]) -> Result<(), String> {
    let there = pins.iter().find(|pins| Path::new(pins).exists());
    there.map_or(Ok(()), |pins| {
        Err(format!("{pins} is there: virtax has a network here, and only a Linux without one gets it back"))
    })
}

/// Has to come before this Linux takes any of the dead one's memory for itself: the connections are read out of it. What
/// was given away already is refused, and then the machines come back without those connections. `back` are the taps of
/// the machines that go on, or nothing if all of them do.
pub fn put(list: &Known, back: &[&str]) -> Result<Done, String> {
    let mut watch = Watch::new("");
    watch.step("a Linux without a network of virtax", || {
        not_yet(&[PIN_DIRECTORY, INGRESS_PINS, SINGLE_NODE_PIN_DIRECTORY])
    })?;
    let dead = list.kernel.dead();
    let dead = || dead.as_ref().map_err(String::clone);
    watch.step("the right list", || list.is_of(dead(), std::env::var("RAISE_BOOT").ok().as_deref()))?;
    let (known, keys, new) = watch.step("tables of the end", || {
        let found = last::at_the_end(list, &dead());
        // Memory that this Linux has begun to use can say anything.
        Ok(dead()
            .and_then(Dead::is_untouched)
            .map_or_else(|why| last::at_the_end::<Vmcore>(list, &Err(why)), |()| found))
    })?;
    let known = &known;
    let mut left_out = LeftOut::new(&known.taps, back);
    watch.step("modules", ground::prepare)?;
    watch.step("silence", || run("nft", &["-f", "-"], &silence(known)?))?;
    watch.step("cards named", || name(&known.cards))?;
    let refused = watch.step("settings", || Ok(ground::set(&known.settings)))?;
    watch.step("host and namespace", || {
        if let Some(alone) = &known.alone {
            let words: Vec<&str> =
                ["single-node", "up"].into_iter().chain(alone.up.iter().map(String::as_str)).collect();
            run("virtax-ingress", &words, "")?;
        }
        if !fs::read_to_string("/proc/sys/net/ipv4/ip_forward").is_ok_and(|on| on.trim() == "1") {
            return Err("forwarding is off".to_owned());
        }
        nat::make_room(known)
    })?;
    let opened = watch.step("connections of machines to the outside", || {
        nat::carry(dead()?, known, |from| known.is_a_machines(from), &mut left_out)
    });
    let found = watch.step("connections of callers read", || {
        let found = flows::find(dead()?, known, &mut left_out)?;
        dead()?.is_untouched().map(|()| found)
    });
    let ([of_worker, of_ingress], led) = match found {
        Ok((flows, counted)) => (flows, Ok(counted)),
        Err(why) => (<[Flows; 2]>::default(), Err(why)),
    };
    let (parts, led) = watch.step("taps, programs and tables", || {
        let made = thread::scope(|both| {
            let pins = Path::new(PIN_DIRECTORY);
            let ingress = known.ingress.as_ref().map(|of| {
                both.spawn(move || match &known.alone {
                    Some(alone) => {
                        enter(&alone.namespace)?;
                        node("ingress: ", of, (Path::new(INGRESS_PINS), None), &[], of_ingress)
                    }
                    None => node("ingress: ", of, (pins, None), &[], of_ingress),
                })
            });
            let single = known.alone.as_ref().map(|_| Path::new(SINGLE_NODE_PIN_DIRECTORY));
            let worker = known.worker.as_ref().map(|of| node("worker: ", of, (pins, single), &known.taps, of_worker));
            let stopped = |_| Err("ingress: it stopped by itself".to_owned());
            let ingress = ingress.map(|thread| thread.join().unwrap_or_else(stopped));
            let (mut parts, mut led) = (Steps::new(), led);
            for (whose, done) in [("worker: ", worker), ("ingress: ", ingress)] {
                let Some((steps, carried)) = done.transpose()? else { continue };
                parts.extend(steps);
                led = led.and_then(|mut led| {
                    for (map, machines) in carried? {
                        let of = led.iter_mut().find(|count| count.map.strip_prefix(whose) == Some(map));
                        of.ok_or_else(|| format!("{whose}{map} was not read"))?.without(machines.len());
                        machines
                            .into_iter()
                            .for_each(|machine| left_out.add(machine, "a map of virtax is smaller here"));
                    }
                    Ok(led)
                });
            }
            Ok::<_, String>((parts, led))
        })?;
        known.alone.iter().try_for_each(|alone| alone.ports.write(Path::new(SINGLE_NODE_PIN_DIRECTORY)))?;
        Ok(made)
    })?;
    watch.step("cards up", || known.cards.iter().try_for_each(raise))?;
    watch.step("silence ended", || run("nft", &["delete", "table", "ip", SILENCE], ""))?;
    watch.steps.extend(parts);
    let named = |known: &Known, name: &str| known.taps.iter().any(|tap| tap.name == name);
    let not_there = back.iter().filter(|name| !named(known, name)).map(|name| {
        let why = if named(list, name) { "was gone before the crash" } else { "is not in the list" };
        format!("{name} {why}, so its machine has no network")
    });
    let left_out =
        left_out.lines(&known.taps, missing(&opened, &led)).into_iter().chain(new).chain(not_there).collect();
    Ok(Done { steps: watch.steps, keys, taps: known.taps.len(), refused, opened, led, left_out })
}

/// Tables that could not be read, or not to their end. Which machines had what was there, nobody knows. The reasons can
/// name a place in memory or a caller, so they stay in what `put` counts.
fn missing(opened: &Result<nat::Counted, String>, led: &Result<Vec<flows::Counted>, String>) -> Vec<String> {
    let table = |name: &str, broken: usize| (broken > 0).then(|| format!("{broken} rows of {name} break off"));
    let opened = match opened {
        Ok(counted) => table(nat::MODULE, counted.broken),
        Err(_) => Some(format!("{} could not be read", nat::MODULE)),
    };
    let led = match led {
        Ok(maps) => maps
            .iter()
            .filter_map(|map| match &map.lost {
                Some(_) => Some(format!("{} could not be read", map.map)),
                None => table(&map.map, map.broken),
            })
            .collect(),
        Err(_) => vec!["the maps of virtax could not be read".to_owned()],
    };
    opened.into_iter().chain(led).collect()
}

/// Takes the connections of a machine away that did not go on after all. Nobody would answer in them, and their far ends
/// would wait. Says how many there were.
pub fn end(known: &Known, tap: &str) -> Result<usize, String> {
    let tap = known.taps.iter().find(|one| one.name == tap).ok_or_else(|| format!("{tap} is not in the list"))?;
    let ingress = if known.alone.is_some() { INGRESS_PINS } else { PIN_DIRECTORY };
    let maps = [
        known.worker.iter().flat_map(|_| OF_WORKER).map(|map| (PIN_DIRECTORY, map)).collect::<Vec<_>>(),
        known.ingress.iter().flat_map(|_| OF_INGRESS).map(|map| (ingress, map)).collect(),
    ];
    let mut ended = if known.connections.is_some() { nat::end(tap.address)? } else { 0 };
    for (pins, map) in maps.concat() {
        let path = Path::new(pins).join(map);
        let failed = |error: io::Error| format!("{}: {error}", path.display());
        ended += Pinned::open(&path)?.without(&tap.address.octets()).map_err(failed)?;
    }
    Ok(ended)
}

/// While a connection of a machine is not known here, this Linux would answer its packets with a reset, and that ends
/// the connection for ever. So it keeps quiet on every port that can be a machine's. When this fails half way the rule
/// stays, whoever brings the card up later: the far ends then wait, as for a server that is dead.
fn silence(known: &Known) -> Result<String, String> {
    let span = |ports: &RangeInclusive<u16>| format!("{}-{}", ports.start(), ports.end());
    let mut ports = known.public_ports()?;
    if let Some(way) = known.worker.as_ref().and_then(|worker| worker.outside.as_ref()) {
        // Without a span of its own a connection to the outside keeps the port that the machine took.
        ports.push(way.ports.clone().unwrap_or(1024..=65535));
    }
    let resets = match ports.iter().map(span).collect::<Vec<_>>().join(", ") {
        none if none.is_empty() => String::new(),
        ports => format!("tcp flags rst tcp sport {{ {ports} }} drop"),
    };
    Ok(format!(
        "table ip {SILENCE} {{\n\
         \tchain out {{\n\
         \t\ttype filter hook output priority filter; policy accept;\n\
         \t\t{resets}\n\
         \t\ticmp type destination-unreachable drop\n\
         \t}}\n\
         }}\n"
    ))
}

/// Gives every card its name and addresses. A card is found by its hardware address, because the kernel numbers cards in
/// the order in which it meets them. They stay down.
fn name(cards: &[Card]) -> Result<(), String> {
    let mut there = Vec::new();
    ground::wait(|| {
        there = here()?;
        Ok(cards.iter().all(|card| there.iter().any(|(_, hardware)| *hardware == card.hardware)))
    })?;
    // Two cards can have changed names with each other, so each one that has a wrong name gets one of ours first.
    let (mut first, mut then) = (Vec::new(), Vec::new());
    for (at, card) in cards.iter().enumerate() {
        let Some((found, _)) = there.iter().find(|(_, hardware)| *hardware == card.hardware) else {
            return Err(format!("no card has the hardware address of {}", card.name));
        };
        let Card { name, mtu, addresses, .. } = card;
        first.push(format!("link set dev {found} down"));
        if found != name {
            first.extend(
                second_names(found)?.iter().map(|other| format!("link property del dev {found} altname {other}")),
            );
            first.push(format!("link set dev {found} name raise{at}"));
            then.push(format!("link set dev raise{at} name {name}"));
        }
        then.push(format!("link set dev {name} mtu {mtu}"));
        then.extend(addresses.iter().map(|address| format!("address replace {address} dev {name}")));
    }
    first.append(&mut then);
    batch(&first)
}

/// The cards that this Linux has found by now, each with its hardware address.
fn here() -> Result<Vec<(String, String)>, String> {
    let failed = |error: io::Error| format!("{CARDS}: {error}");
    let mut there = Vec::new();
    for device in fs::read_dir(CARDS).map_err(failed)? {
        let path = device.map_err(failed)?.path();
        if let (true, Some(name)) = (path.join("device").exists(), path.file_name()) {
            let hardware = fs::read_to_string(path.join("address")).map_err(failed)?;
            there.push((name.to_string_lossy().into_owned(), hardware.trim().to_owned()));
        }
    }
    Ok(there)
}

/// What else a card is called: udev gives such names, and one of them can be the name that a card is to get.
fn second_names(card: &str) -> Result<Vec<String>, String> {
    #[derive(serde::Deserialize)]
    struct Link {
        #[serde(default)]
        altnames: Vec<String>,
    }
    let text = run("ip", &["-j", "link", "show", "dev", card], "")?;
    let links: Vec<Link> = serde_json::from_str(&text).map_err(|error| format!("ip link show {card}: {error}"))?;
    Ok(links.into_iter().flat_map(|link| link.altnames).collect())
}

fn raise(card: &Card) -> Result<(), String> {
    let mut lines = vec![format!("link set dev {} up", card.name)];
    lines.extend(card.routes.iter().map(|route| format!("route replace {route}")));
    batch(&lines)
}

fn batch(lines: &[String]) -> Result<(), String> {
    if lines.is_empty() { Ok(()) } else { run("ip", &["-batch", "-"], &(lines.join("\n") + "\n")).map(drop) }
}

/// Moves this thread, and every program it starts, into a network namespace.
fn enter(namespace: &str) -> Result<(), String> {
    let path = format!("/run/netns/{namespace}");
    let file = fs::File::open(&path).map_err(|error| format!("{path}: {error}"))?;
    // SAFETY: the descriptor is open, and only this thread changes its namespace.
    if unsafe { libc::setns(std::os::fd::AsRawFd::as_raw_fd(&file), libc::CLONE_NEWNET) } != 0 {
        return Err(format!("{path}: {}", io::Error::last_os_error()));
    }
    Ok(())
}

/// Opens one of the two networks as virtax does it, and fills its maps. Connections that it does not take are no reason
/// to give up the network. A worker on a server by itself also has a folder (`single`) with what the host does there.
fn node(
    name: &'static str,
    node: &Node,
    (pins, single): (&Path, Option<&Path>),
    taps: &[Tap],
    mut flows: Flows,
) -> Result<(Steps, Result<NoRoom, String>), String> {
    let mut watch = Watch::new(name);
    let mut network = watch
        .step("opened", || Network::open_in_haste(settings(node, pins, single)?).map_err(|error| error.to_string()))?;
    let numbers = watch.step("taps", || {
        let mut numbers = Vec::new();
        for tap in taps {
            let failed = |error: virtax_network::Error| format!("{}: {error}", tap.name);
            let index = network.tap(&tap.name.parse().map_err(failed)?, Scope::Cluster, tap.address).map_err(failed)?;
            numbers.push((tap.address, index));
        }
        Ok(numbers)
    })?;
    let carried = watch.step("connections", || {
        let no_room = flows.fit(|map| Ok(Pinned::open(&pins.join(map))?.most))?;
        let carried = network.carry(&flows.connections, REMEMBERED).map_err(|error| error.to_string());
        write(&pins.join(names::ENTERED), &flows.entered).and(carried).map(|()| no_room)
    });
    let machines = node.addresses_in(names::NETS)?;
    watch.step("routes, and closed", || {
        let mut lines: Vec<String> = Vec::new();
        for service in node.addresses_in(names::SERVICES)?.iter().filter(|at| **at != node.gateway) {
            lines.push(format!("address replace {service}/32 dev {DEVICE}"));
        }
        for machine in &machines {
            lines.push(format!("route replace {machine} dev {DEVICE} proto {PROTOCOL} scope link src {}", node.this));
        }
        thread::scope(|both| {
            // The network follows the host's addresses in a thread of its own and writes the nodes' map after each
            // change. So that map is filled last, when the thread is gone; the changes made here meanwhile wake it for
            // its end.
            let closed = both.spawn(|| drop(network));
            let made = batch(&lines);
            let closed = closed.join().map_err(|_| "it did not close".to_owned());
            made.and(closed)
        })
    })?;
    watch.step("tables", || {
        if node.outside.is_some() && !machines.is_empty() {
            let machines: Vec<String> = machines.iter().map(Ipv4Addr::to_string).collect();
            run("nft", &["-f", "-"], &format!("add element ip virtax-net nets {{ {} }}\n", machines.join(", ")))?;
        }
        for table in &node.tables {
            if table.map.name == names::NETS {
                with_numbers(table, &numbers)?.write(pins)?;
            } else {
                table.write(pins)?;
            }
        }
        Ok(())
    })?;
    Ok((watch.steps, carried))
}

fn settings(node: &Node, pins: &Path, single: Option<&Path>) -> Result<Settings, String> {
    let failed = |error: virtax_network::Error| error.to_string();
    let outside = match &node.outside {
        Some(way) => Some(Outside { card: way.card.parse().map_err(failed)?, source_ports: way.ports.clone() }),
        None => None,
    };
    let answered_from = node.answered_from.iter().map(|block| block.parse()).collect::<Result<_, _>>();
    let edges = node.edges.iter().map(|card| Ok(Edge { card: card.parse()? })).collect::<Result<_, _>>();
    Ok(Settings {
        addresses: node.addresses.parse().map_err(failed)?,
        gateway: node.gateway,
        this: node.this,
        mtu: node.mtu,
        name_servers: node.name_servers.clone(),
        underlay: node.underlay,
        pins: pins.to_owned(),
        single_node: single.map(Path::to_owned),
        outside,
        edges: edges.map_err(failed)?,
        answered_from: answered_from.map_err(failed)?,
        largest_segments: Vec::new(),
        endpoint: None,
    })
}

/// The nets with the numbers that their taps have now.
fn with_numbers(nets: &Table, taps: &[(Ipv4Addr, u32)]) -> Result<Table, String> {
    let mut nets = nets.clone();
    for (key, value) in nets.entries.iter_mut().filter(|(_, value)| is_here(value)) {
        let at = address(key)?;
        let (_, index) = taps.iter().find(|(tap, _)| *tap == at).ok_or_else(|| format!("{at} has no tap"))?;
        value[PLACE].copy_from_slice(&index.to_ne_bytes());
    }
    Ok(nets)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hash::Map;
    use virtax_network_maps::place;

    fn net(place: u32, kind: u8) -> Vec<u8> {
        let mut value = vec![7; 24];
        value[PLACE].copy_from_slice(&place.to_ne_bytes());
        value[20] = kind;
        value
    }

    #[test]
    fn what_is_missing_is_told_without_a_place_in_memory_and_without_a_caller() {
        let secret = || "0xffff888100200040 of 198.51.100.9:40000".to_owned();
        let broken = nat::Counted { broken: 2, why: Some(secret()), ..Default::default() };
        let map = |map: &str| flows::Counted { map: map.to_owned(), ..Default::default() };
        let maps = vec![
            flows::Counted { broken: 3, why: Some(secret()), ..map("one") },
            flows::Counted { lost: Some(secret()), ..map("two") },
            map("three"),
        ];
        let [some, none] =
            [(Ok(broken), Ok(maps)), (Err(secret()), Err(secret()))].map(|(opened, led)| missing(&opened, &led));
        assert_eq!(some, ["2 rows of nf_conntrack break off", "3 rows of one break off", "two could not be read"]);
        assert_eq!(none, ["nf_conntrack could not be read", "the maps of virtax could not be read"]);
    }

    #[test]
    fn it_is_put_back_only_once() {
        let root = std::env::temp_dir().join(format!("raise-net-once-{}", std::process::id()));
        let [one, two] =
            ["virtax-net", "virtax-ingress"].map(|name| root.join(name).to_str().expect("text").to_owned());
        assert_eq!(not_yet(&[&one, &two]), Ok(()));
        fs::create_dir_all(&two).expect("a folder");
        let why = not_yet(&[&one, &two]).expect_err("the second one is there");
        fs::remove_dir_all(&root).expect("the folder goes");
        assert!(why.starts_with(&two), "{why}");
    }

    #[test]
    fn a_net_here_gets_the_number_of_its_new_tap_and_one_elsewhere_stays() {
        let nets = Table {
            map: Map { name: names::NETS.to_owned(), id: 1, key: 4, value: 24, most: 9 },
            entries: vec![(vec![10, 0, 0, 2], net(41, place::HERE)), (vec![10, 0, 0, 3], net(42, place::THERE))],
        };
        let taps = [(Ipv4Addr::new(10, 0, 0, 2), 9)];
        let now = with_numbers(&nets, &taps).expect("each net here has a tap");
        assert_eq!(now.entries, [(vec![10, 0, 0, 2], net(9, place::HERE)), (vec![10, 0, 0, 3], net(42, place::THERE))]);
        assert!(with_numbers(&nets, &[]).is_err());
    }
}
