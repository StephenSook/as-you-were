//! Makes the network of the server again, before any machine runs.
//!
//! It stops where a restart of virtax' worker would begin: devices, taps, programs and maps are there under the names
//! and pins that the worker looks for. The card stays down until all of it is there, so no packet meets a half-made
//! network.

use std::collections::btree_map::Entry;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::net::Ipv4Addr;
use std::ops::RangeInclusive;
use std::os::unix::fs::{DirBuilderExt as _, OpenOptionsExt as _};
use std::path::Path;
use std::sync::mpsc;
use std::thread::ScopedJoinHandle;
use std::time::{Duration, Instant};
use std::{io, thread};

use raise_dead::{Dead, Vmcore};
use virtax_network::{Edge, Network, Outside, Scope, Settings};
use virtax_network_maps::{PIN_DIRECTORY, SINGLE_NODE_PIN_DIRECTORY, names};

use crate::flows::{self, Called, Flows, NoRoom, OF_INGRESS, OF_WORKER, REMEMBERED};
use crate::ground;
use crate::known::{
    CARDS, Card, HOST_END, INGRESS_PINS, Known, Node, OWNERS, PLACE, Tap, address, is_here, keep_hardware, now, number,
    parts, run,
};
use crate::last::{self, End, Keys, Waits};
use crate::left::{Back, LeftOut};
use crate::nat;
use crate::nudge::Connection;
use crate::tables::{Pinned, Table, write};

/// The device of virtax by which this host reaches the machines, and the mark of the routes that are virtax' own.
const DEVICE: &str = "virtax-net0";
const PROTOCOL: &str = "157";
/// Is there from the first change of `put` until it is done. It goes with this Linux.
const BEGUN: &str = "/run/raise/net-begun";
/// The nft table that keeps this Linux from answering for machines that are not back.
const SILENCE: &str = "raise-net";
/// So long the names of the cards wait for the silence. It takes some milliseconds.
const NFT_PATIENCE: Duration = Duration::from_secs(1);
/// Every port that a program can have been given.
const ANY: RangeInclusive<u16> = 1024..=65535;

/// What was done and how many microseconds it took, in the order in which it ended.
pub type Steps = Vec<(String, u128)>;

#[derive(Debug)]
pub struct Done {
    pub steps: Steps,
    /// What became of the keys of virtax' tables, and how many machines have a tap.
    pub keys: Keys,
    pub taps: usize,
    /// Settings of the kernel that this one does not take.
    pub refused: Vec<String>,
    /// What became of the connections that machines had opened to the outside. If they cannot be had, that is no reason
    /// to give up the machines: their far ends are told, and everything else goes on.
    pub opened: Result<nat::Counted, String>,
    /// The same for the connections that virtax' packet programs lead themselves.
    pub led: Result<Vec<flows::Counted>, String>,
    /// One line for each machine and each public port that waits for virtax, for each machine that lost connections, and
    /// for what cannot be known.
    pub left_out: Vec<String>,
    /// The TCP connections that came back, for those who wait at their far ends.
    pub back: Vec<Connection>,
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
/// the machines that go on.
pub fn put(list: &Known, back: Back) -> Result<Done, String> {
    once(Path::new(BEGUN), |changes| make(list, back, changes))
}

/// Runs this if nothing like it runs or has broken off, and says so in `mark` from before the first change until it is
/// done. `make` sets the flag that it gets when it begins to change something. If it fails after that, or ends without a
/// word, the mark stays, and nobody makes a second network on top of half of the first one.
fn once<T>(mark: &Path, make: impl FnOnce(&mut bool) -> Result<T, String>) -> Result<T, String> {
    let failed = |error: io::Error| format!("{}: {error}", mark.display());
    if let Some(folder) = mark.parent() {
        fs::DirBuilder::new().recursive(true).mode(0o700).create(folder).map_err(failed)?;
    }
    match fs::File::options().write(true).create_new(true).mode(OWNERS).open(mark) {
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => Err(format!(
            "{} is there: the network was begun in this Linux and is not finished. If nobody is at it any more, only a new \
             start of the server makes it whole",
            mark.display()
        )),
        Err(error) => Err(failed(error)),
        Ok(_) => {
            let mut changes = false;
            let made = make(&mut changes);
            if made.is_ok() || !changes {
                fs::remove_file(mark).map_err(failed)?;
            }
            made
        }
    }
}

/// Does both, the second one when the first is done or has taken so long. The answer comes when both are done.
fn one_after_the_other<A: Send, B>(
    first: impl FnOnce() -> A + Send,
    most: Duration,
    second: impl FnOnce() -> B,
) -> (A, B) {
    thread::scope(|both| {
        let (done, heard) = mpsc::channel::<()>();
        let first = both.spawn(move || {
            let said = first();
            drop(done);
            said
        });
        // Nothing is ever sent: it ends with the other end of the channel, or with the time.
        heard.recv_timeout(most).unwrap_or_default();
        let second = second();
        (first.join().unwrap_or_else(|broken| std::panic::resume_unwind(broken)), second)
    })
}

fn make(list: &Known, back: Back, changes: &mut bool) -> Result<Done, String> {
    let mut watch = Watch::new("");
    watch.step("a Linux without a network of virtax", || {
        not_yet(&[PIN_DIRECTORY, INGRESS_PINS, SINGLE_NODE_PIN_DIRECTORY])
    })?;
    let dead = list.kernel.dead();
    let dead = || dead.as_ref().map_err(String::clone);
    watch.step("the right list", || list.is_of(dead(), std::env::var("RAISE_BOOT").ok().as_deref()))?;
    let End { known, keys, waits } = watch.step("tables of the end", || {
        let found = last::at_the_end(list, &dead());
        // Memory that this Linux has begun to use can say anything.
        Ok(dead()
            .and_then(Dead::is_untouched)
            .map_or_else(|why| last::at_the_end::<Vmcore>(list, &Err(why)), |()| found))
    })?;
    let (known, waits) = (&known, &waits);
    let mut left_out = LeftOut::new(&list.taps, &waits.unnamed, back);
    *changes = true;
    let modules = watch.step("modules", ground::prepare)?;
    watch.steps.extend(modules);
    // A device takes its settings from these when it is made. The cards get their own once they have their names, and then
    // it is told what this kernel refuses.
    drop(watch.step("settings of every device", || Ok(ground::set(&ground::of_no_card(&known.settings))))?);
    let (pins, single) = (Path::new(PIN_DIRECTORY), Path::new(SINGLE_NODE_PIN_DIRECTORY));
    let single = known.alone.as_ref().map(|_| single);
    // Whoever is first makes the maps in it that both use: here the machines' network, elsewhere virtax-ingress.
    single.map_or(Ok(()), fs::create_dir).map_err(|error| format!("{SINGLE_NODE_PIN_DIRECTORY}: {error}"))?;
    let stays = silent(list, waits)?;
    let stays = stays.as_deref();
    let mut refused = Vec::new();
    let (opened, called, (parts, led)) = thread::scope(|all| {
        // A driver needs a good part of a second for a card, and the kernel as long for the check of the packet programs.
        // So the machines' network is made while the cards are looked for: that part of it needs none. No packet can come
        // meanwhile, because a card is taken up only when all is there.
        let (is_open, heard_open) = mpsc::channel::<()>();
        let (go_on, heard) = mpsc::channel::<Flows>();
        // Whoever brings a card up while it is still looked for finds the server silent: that comes before everything that
        // takes long. A card that has its name is brought up by the server's own system, also when all this is ended in the
        // middle. But the names do not wait for the silence for ever: without them that system waits for its cards, also
        // when nft hangs. Every card that gets its name is taken down for it, and goes up only when all is there.
        let quiet = || {
            let mut watch = Watch::new("");
            let made = watch.step("silence", || run("nft", &["-f", "-"], &silence(list, waits)?));
            (watch.steps, made)
        };
        let ((took, quiet), begun) = one_after_the_other(quiet, NFT_PATIENCE, || {
            let worker = known.worker.as_ref().map(|of| {
                all.spawn(move || {
                    let mut open = open("worker: ", of, (pins, single), &known.taps, is_open)?;
                    // It ends without a word when something before it failed, and that says why.
                    let flows = open.watch.step("waited for the cards", || {
                        heard.recv().map_err(|_| "the rest of the network was given up".to_owned())
                    })?;
                    fill(open, of, pins, waits, flows)
                })
            });
            watch.step("room for connections", || nat::make_room(known))?;
            let opened = watch.step("connections of machines to the outside", || {
                let is_one = |from| known.is_a_machines(from) || waits.machines.contains_key(&from);
                nat::carry(dead()?, known, is_one, &mut left_out)
            });
            let found = watch.step("connections of callers read", || {
                let found = flows::find(dead()?, known, waits, &mut left_out)?;
                dead()?.is_untouched().map(|()| found)
            });
            watch.step("cards named", || name(&known.cards))?;
            Ok::<_, String>((worker, opened, found))
        });
        watch.steps.extend(took);
        quiet?;
        let (worker, opened, found) = begun?;
        let ([of_worker, of_ingress], mut led) = match found {
            Ok((flows, counted)) => (flows, Ok(counted)),
            Err(why) => (<[Flows; 2]>::default(), Err(why)),
        };
        refused.extend(watch.step("settings", || Ok(ground::set(&known.settings)))?);
        // Both load programs that share maps, and virtax-ingress takes them only when they are whole.
        watch.step("waited for the machines' programs", || {
            // ignored: nobody is there to wait for, or it failed and says so at the end
            let _ = heard_open.recv();
            Ok(())
        })?;
        watch.step("host and namespace", || {
            if let (Some(alone), Some(single)) = (&known.alone, single) {
                let shared = || {
                    let number = |map| Pinned::open(&single.join(map)).map(|map| map.id);
                    Ok::<_, String>([number(names::SINGLE_NODE_CONFIG)?, number(names::SINGLE_NODE_PORTS)?])
                };
                let before = shared();
                let words: Vec<&str> =
                    ["single-node", "up"].into_iter().chain(alone.up.iter().map(String::as_str)).collect();
                run("virtax-ingress", &words, "")?;
                if before.is_ok() && before != shared() {
                    return Err("virtax-ingress made maps anew that the machines' programs have".to_owned());
                }
                // Before a packet can pass: the ingress node notes the address with the first one.
                refused.extend(keep_hardware(HOST_END, &alone.hardware).err());
            }
            if !fs::read_to_string("/proc/sys/net/ipv4/ip_forward").is_ok_and(|on| on.trim() == "1") {
                return Err("forwarding is off".to_owned());
            }
            Ok(())
        })?;
        let mut called = Called::new(&of_worker, &of_ingress);
        // ignored: it is not there or it failed, and says so at the end
        let _ = go_on.send(of_worker);
        let parts = watch.step("taps, programs and tables", || {
            let ingress = known.ingress.as_ref().map(|of| {
                let pins = match &known.alone {
                    Some(_) => Path::new(INGRESS_PINS),
                    None => pins,
                };
                all.spawn(move || {
                    if let Some(alone) = &known.alone {
                        enter(&alone.namespace)?;
                        stays.map_or(Ok(String::new()), |stays| run("nft", &["-f", "-"], stays))?;
                    }
                    let open = open("ingress: ", of, (pins, None), &[], mpsc::channel().0)?;
                    fill(open, of, pins, waits, of_ingress)
                })
            });
            let end = |thread: Option<ScopedJoinHandle<'_, _>>, whose| {
                thread.map(|thread| thread.join().unwrap_or_else(|_| Err(format!("{whose}it stopped by itself"))))
            };
            let mut parts = Steps::new();
            for (whose, thread) in [("worker: ", worker), ("ingress: ", ingress)] {
                let Some((steps, carried)) = end(thread, whose).transpose()? else { continue };
                parts.extend(steps);
                let counted = std::mem::replace(&mut led, Ok(Vec::new()));
                led = counted.and_then(|mut led| {
                    for (map, keys) in carried? {
                        let of = led.iter_mut().find(|count| count.map.strip_prefix(whose) == Some(map));
                        of.ok_or_else(|| format!("{whose}{map} was not read"))?.without(keys.len());
                        called.without(&keys);
                        keys.iter()
                            .filter_map(|key| flows::machine_of(key))
                            .for_each(|machine| left_out.add(machine, "a map of virtax has no place for them here"));
                    }
                    Ok(led)
                });
            }
            Ok(parts)
        })?;
        known.alone.iter().try_for_each(|alone| alone.ports.write(Path::new(SINGLE_NODE_PIN_DIRECTORY)))?;
        Ok::<_, String>((opened, called, (parts, led)))
    })?;
    watch.step("cards up", || {
        refused.extend(ground::ask_often(&known.settings, known.cards.iter().map(|card| card.name.as_str())));
        known.cards.iter().try_for_each(raise)
    })?;
    watch.step("silence ended", || {
        // In one step, so no packet comes between the two.
        let text = format!("delete table ip {SILENCE}\n{}", stays.unwrap_or_default());
        run("nft", &["-f", "-"], &text)
    })?;
    watch.steps.extend(parts);
    // When a map could not be filled or read, nobody knows which callers have their connection.
    let called = if led.is_ok() { called } else { Called::default() };
    let of_machines =
        opened.iter().flat_map(|counted| &counted.open).map(|[machine, other]| [*machine, *other, *machine]);
    let connections = called.into_ends().chain(of_machines).filter_map(|[machine, other, from]| {
        let tap = known.taps.iter().find(|tap| tap.address == *machine.ip())?.name.clone();
        Some(Connection { tap, machine, other, from })
    });
    let connections = connections.collect();
    let tap = |known: &Known, name: &str| known.taps.iter().find(|tap| tap.name == name).map(|tap| tap.address);
    let not_there = back.unwrap_or_default().iter().filter(|name| tap(known, name).is_none());
    let not_there = not_there.filter_map(|name| {
        let why = match tap(list, name) {
            Some(at) if waits.machines.contains_key(&at) => return None,
            Some(_) => "was gone before the crash",
            None => "is not in the list",
        };
        Some(format!("{name} {why}, so its machine has no network"))
    });
    let lines = left_out.lines(&list.taps, missing(&opened, &led)).into_iter().chain(waits.lines.iter().cloned());
    let left_out = lines.chain(not_there).collect();
    Ok(Done { steps: watch.steps, keys, taps: known.taps.len(), refused, opened, led, left_out, back: connections })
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
///
/// Only for the time before virtax runs here: it gives addresses to other machines, and a name in the list says nothing
/// about those.
///
/// The address stays among those whose packets to the outside are translated. That set leads nothing to anybody, and virtax
/// writes it anew.
pub fn end(known: &Known, taps: &[&str]) -> Result<Vec<Result<usize, String>>, String> {
    let ingress = if known.alone.is_some() { INGRESS_PINS } else { PIN_DIRECTORY };
    let nodes = [
        known.worker.as_ref().map(|_| (Path::new(PIN_DIRECTORY), OF_WORKER.as_slice())),
        known.ingress.as_ref().map(|_| (Path::new(ingress), OF_INGRESS.as_slice())),
    ];
    let nodes: Vec<_> = nodes.into_iter().flatten().collect();
    let _held = nodes.iter().map(|(pins, _)| hold(pins)).collect::<Result<Vec<_>, _>>()?;
    let now = now()?;
    let gone = |tap: &&str| {
        let machine = still(&known.taps, &now, tap)?;
        let gone = |pins: &Path, map: &str| {
            let path = pins.join(map);
            Pinned::open(&path)?.without(&machine.octets()).map_err(|error| format!("{}: {error}", path.display()))
        };
        // Without its net it is a machine that is stopped, and virtax drops whatever callers go on sending.
        nodes.iter().try_for_each(|(pins, _)| gone(pins, names::NETS).map(drop))?;
        let mut ended = if known.connections.is_some() { nat::end(machine)? } else { 0 };
        for (pins, maps) in &nodes {
            for map in *maps {
                ended += gone(pins, map)?;
            }
        }
        Ok(ended)
    };
    Ok(taps.iter().map(gone).collect())
}

/// Keeps virtax out of these pins as long as this lives, the way in which two of its own programs keep each other out.
fn hold(pins: &Path) -> Result<fs::File, String> {
    let folder = fs::File::open(pins).map_err(|error| format!("{}: {error}", pins.display()))?;
    folder.try_lock().map_err(|error| match error {
        fs::TryLockError::WouldBlock => format!("virtax itself runs here and has {}", pins.display()),
        fs::TryLockError::Error(error) => format!("{}: {error}", pins.display()),
    })?;
    Ok(folder)
}

/// The address of the machine that has this tap, if that is so in the list and in the tables of this Linux.
fn still(list: &[Tap], now: &[Tap], name: &str) -> Result<Ipv4Addr, String> {
    let tap = |taps: &[Tap]| taps.iter().find(|tap| tap.name == name).map(|tap| tap.address);
    let listed = tap(list).ok_or_else(|| format!("{name} is not in the list"))?;
    match tap(now) {
        Some(address) if address == listed => Ok(address),
        _ => Err(format!("{name} is not the tap of its machine here")),
    }
}

/// While a connection of a machine is not known here, this Linux would answer its packets with a reset, and that ends
/// the connection for ever. So it keeps quiet on every port that can be a machine's. When this fails half way the rule
/// stays, whoever brings the card up later: the far ends then wait, as for a server that is dead.
fn silence(known: &Known, waits: &Waits) -> Result<String, String> {
    let mut ports = known.public_ports(&waits.public)?;
    if waits.more_ports && known.alone.is_none() {
        ports = vec![ANY];
    }
    if let Some(way) = known.worker.as_ref().and_then(|worker| worker.outside.as_ref()) {
        // Without a span of its own a connection to the outside keeps the port that the machine took.
        ports.push(way.ports.clone().unwrap_or(ANY));
    }
    Ok(table(&[no_resets(&ports)]))
}

/// What of the silence stays: a caller of a public port that waits is told nothing, neither here nor where the ingress
/// node has its own network. Once virtax has written the port again its packets do not come to these rules any more. A
/// port that is given back after that stays silent until this Linux ends.
fn silent(known: &Known, waits: &Waits) -> Result<Option<String>, String> {
    let (mut chains, mut rules) = (Vec::new(), BTreeSet::new());
    for (address, port, protocol) in waits.public.iter().filter_map(|(key, _)| parts(key)) {
        rules.extend(of_protocol(protocol).map(|of| (format!("ip daddr . {of} dport"), format!("{address} . {port}"))));
    }
    // The host's own key of such a port: its protocol above its number.
    for key in waits.handed.iter().filter_map(|key| number(key).ok()) {
        let [_, protocol, high, low] = key.to_be_bytes();
        let port = u16::from_be_bytes([high, low]);
        rules.extend(of_protocol(protocol).map(|of| (format!("{of} dport"), port.to_string())));
    }
    if waits.more_ports {
        if known.alone.is_some() {
            let spans = known.public_ports(&[])?;
            let of = "meta l4proto { tcp, udp } th dport";
            rules.extend(spans.iter().map(|span| (of.to_owned(), written(span))));
        } else {
            // This server is not told from which ports virtax takes them.
            chains.push(no_resets(&[ANY]));
        }
    }
    let mut kinds: Vec<&str> = rules.iter().map(|(kind, _)| kind.as_str()).collect();
    kinds.dedup();
    let rules = kinds.iter().map(|kind| {
        let ports = rules.iter().filter(|(of, _)| of == kind).map(|(_, port)| port.as_str());
        format!("\t\tiifname != \"lo\" {kind} {{ {} }} drop\n", ports.collect::<Vec<_>>().join(", "))
    });
    let rules: String = rules.collect();
    if !rules.is_empty() {
        chains
            .push(format!("\tchain in {{\n\t\ttype filter hook input priority filter; policy accept;\n{rules}\t}}\n"));
    }
    Ok((!chains.is_empty()).then(|| table(&chains)))
}

fn table(chains: &[String]) -> String {
    format!("table ip {SILENCE} {{\n{}}}\n", chains.concat())
}

/// Lets no answer out that ends a connection by one of these ports. That a packet is too large ends none, and whoever is not
/// told of it goes on to send it in vain, for as long as these rules stay.
fn no_resets(ports: &[RangeInclusive<u16>]) -> String {
    let resets = match ports.iter().map(written).collect::<Vec<_>>().join(", ") {
        none if none.is_empty() => String::new(),
        ports => format!("\t\ttcp flags rst tcp sport {{ {ports} }} drop\n"),
    };
    format!(
        "\tchain out {{\n\
         \t\ttype filter hook output priority filter; policy accept;\n\
         {resets}\
         \t\ticmp type destination-unreachable icmp code != frag-needed drop\n\
         \t}}\n"
    )
}

fn written(ports: &RangeInclusive<u16>) -> String {
    format!("{}-{}", ports.start(), ports.end())
}

fn of_protocol(protocol: u8) -> Option<&'static str> {
    match i32::from(protocol) {
        libc::IPPROTO_TCP => Some("tcp"),
        libc::IPPROTO_UDP => Some("udp"),
        _ => None,
    }
}

/// Gives every card its name and addresses. A card is found by its hardware address, because the kernel numbers cards in
/// the order in which it meets them. They stay down.
fn name(cards: &[Card]) -> Result<(), String> {
    let mut there = Vec::new();
    ground::wait(|| {
        there = here()?;
        Ok(cards.iter().all(|card| there.iter().any(|(_, hardware)| *hardware == card.hardware)))
    })?;
    let (lines, missing) = naming(cards, &there, second_names)?;
    batch(&lines)?;
    if missing.is_empty() { Ok(()) } else { Err(format!("no card has the hardware address of {}", missing.join(", "))) }
}

/// What to say to `ip` so that each card has its name again, and the names of those that are not there. One that is
/// missing keeps no other one from its name: the server's own system asks for each by itself.
fn naming<'a>(
    cards: &'a [Card],
    there: &[(String, String)],
    others: impl Fn(&str) -> Result<Vec<String>, String>,
) -> Result<(Vec<String>, Vec<&'a str>), String> {
    // Two cards can have changed names with each other, so each one that has a wrong name gets one of ours first.
    let (mut first, mut then, mut missing) = (Vec::new(), Vec::new(), Vec::new());
    for (at, card) in cards.iter().enumerate() {
        let Card { name, mtu, addresses, .. } = card;
        let Some((found, _)) = there.iter().find(|(_, hardware)| *hardware == card.hardware) else {
            missing.push(name.as_str());
            continue;
        };
        first.push(format!("link set dev {found} down"));
        if found != name {
            first.extend(others(found)?.iter().map(|other| format!("link property del dev {found} altname {other}")));
            first.push(format!("link set dev {found} name raise{at}"));
            then.push(format!("link set dev raise{at} name {name}"));
        }
        then.push(format!("link set dev {name} mtu {mtu}"));
        then.extend(addresses.iter().map(|address| format!("address replace {address} dev {name}")));
    }
    first.append(&mut then);
    Ok((first, missing))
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

/// One of the two networks of virtax, with its programs and taps and with nothing in its maps.
struct Open {
    watch: Watch,
    network: Network,
    numbers: Vec<(Ipv4Addr, u32)>,
}

/// Opens one as virtax does it. A worker on a server by itself also has a folder (`single`) with what the host does there.
/// Of the cards it needs only those on which callers arrive. `is_open` ends when all of its maps are pinned.
fn open(
    name: &'static str,
    node: &Node,
    (pins, single): (&Path, Option<&Path>),
    taps: &[Tap],
    is_open: mpsc::Sender<()>,
) -> Result<Open, String> {
    let mut watch = Watch::new(name);
    let mut network = watch
        .step("opened", || Network::open_in_haste(settings(node, pins, single)?).map_err(|error| error.to_string()))?;
    drop(is_open);
    let numbers = watch.step("taps", || {
        let mut numbers = Vec::new();
        for tap in taps {
            let failed = |error: virtax_network::Error| format!("{}: {error}", tap.name);
            let index = network.tap(&tap.name.parse().map_err(failed)?, Scope::Cluster, tap.address).map_err(failed)?;
            numbers.push((tap.address, index));
        }
        Ok(numbers)
    })?;
    Ok(Open { watch, network, numbers })
}

/// Fills its maps, when the cards and the host have their addresses. Connections that it does not take are no reason to
/// give up the network.
fn fill(
    open: Open,
    node: &Node,
    pins: &Path,
    waits: &Waits,
    mut flows: Flows,
) -> Result<(Steps, Result<NoRoom, String>), String> {
    let Open { mut watch, mut network, numbers } = open;
    let carried = watch.step("connections", || {
        let mut no_room = flows.fit(|map| Ok(Pinned::open(&pins.join(map))?.most))?;
        let carried = network.carry(&flows.connections, REMEMBERED).map_err(|error| error.to_string());
        write(&pins.join(names::ENTERED), &flows.entered).and(carried)?;
        let mut maps = BTreeMap::new();
        no_room.extend(flows.forgotten(|map, key| {
            let path = pins.join(map);
            let map = match maps.entry(map.to_owned()) {
                Entry::Occupied(map) => map.into_mut(),
                Entry::Vacant(place) => place.insert(Pinned::open(&path)?),
            };
            map.has(key).map_err(|error| format!("{}: {error}", path.display()))
        })?);
        Ok(no_room)
    });
    let machines = node.addresses_in(names::NETS)?;
    watch.step("routes, and closed", || {
        let mut lines: Vec<String> = Vec::new();
        for service in node.addresses_in(names::SERVICES)?.iter().filter(|at| **at != node.gateway) {
            lines.push(format!("address replace {service}/32 dev {DEVICE}"));
        }
        // An answer for a machine that waits ends at virtax' device and does not leave by the card.
        for machine in machines.iter().chain(waits.machines.keys()) {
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
    use crate::known::{Alone, made_up};
    use crate::shape::Shape;
    use std::sync::Mutex;
    use virtax_network_maps::place;

    fn net(place: u32, kind: u8) -> Vec<u8> {
        let mut value = vec![7; 24];
        value[PLACE].copy_from_slice(&place.to_ne_bytes());
        value[20] = kind;
        value
    }

    #[test]
    fn a_card_that_is_missing_keeps_no_other_one_from_its_name() {
        let card = |name: &str, hardware: &str| Card {
            name: name.to_owned(),
            hardware: hardware.to_owned(),
            mtu: 1500,
            addresses: vec![],
            routes: vec![],
        };
        let there = |cards: [(&str, &str); 2]| cards.map(|(name, hardware)| (name.to_owned(), hardware.to_owned()));
        let cards = [card("enp1", "02:01"), card("enp2", "02:02")];
        let named = |there: &[(String, String)]| naming(&cards, there, |_| Ok(vec![])).expect("ip tells of each card");
        // Each has the name of the other one.
        let (lines, missing) = named(&there([("enp2", "02:01"), ("enp1", "02:02")]));
        assert!(missing.is_empty());
        let names: Vec<&String> = lines.iter().filter(|line| line.contains(" name ")).collect();
        assert_eq!(
            names,
            [
                "link set dev enp2 name raise0",
                "link set dev enp1 name raise1",
                "link set dev raise0 name enp1",
                "link set dev raise1 name enp2",
            ]
        );
        let (lines, missing) = named(&there([("eth1", "02:02"), ("eth0", "02:03")]));
        assert_eq!(missing, ["enp1"]);
        assert!(lines.contains(&"link set dev raise1 name enp2".to_owned()), "{lines:?}");
        assert!(!lines.iter().any(|line| line.contains("eth0")), "a card that the list does not have: {lines:?}");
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
    fn a_port_that_waits_stays_silent_and_nothing_else_does() {
        let list = made_up::a_list(Shape::of(&[], &[]));
        assert_eq!(silent(&list, &Waits::default()), Ok(None));
        let port = |port: u16, protocol: u8| {
            let [high, low] = port.to_be_bytes();
            (vec![192, 0, 2, 7, high, low, protocol, 0], vec![1])
        };
        let mut waits = Waits { public: vec![port(30888, 6), port(30888, 6), port(30889, 17)], ..Waits::default() };
        let of_ports = "\t\tiifname != \"lo\" ip daddr . tcp dport { 192.0.2.7 . 30888 } drop\n\
                        \t\tiifname != \"lo\" ip daddr . udp dport { 192.0.2.7 . 30889 } drop\n";
        let text = |rules: &str| {
            format!(
                "table ip raise-net {{\n\tchain in {{\n\t\ttype filter hook input priority filter; policy accept;\n\
                 {rules}\t}}\n}}\n"
            )
        };
        assert_eq!(silent(&list, &waits), Ok(Some(text(of_ports))));

        // Ports that are not in the list can be missing. An ingress node of a cluster does not know which.
        waits.more_ports = true;
        let some = silent(&list, &waits).expect("it can be said").expect("ports wait");
        assert!(some.contains("tcp flags rst tcp sport { 1024-65535 } drop\n") && some.contains(of_ports), "{some}");
        let quiet = silence(&list, &waits).expect("it can be said");
        assert!(quiet.contains("sport { 1024-65535 }"));
        // A path with small packets has to be told also where these rules stay, as after a network that was not finished.
        assert!(quiet.contains("icmp type destination-unreachable icmp code != frag-needed drop\n"), "{quiet}");

        // A server by itself does.
        let ports = Table {
            map: Map { name: names::SINGLE_NODE_PORTS.to_owned(), id: 1, key: 4, value: 1, most: 9 },
            entries: Vec::new(),
        };
        let up = ["--public-ports", "30000-32767"].map(str::to_owned).to_vec();
        let list = Known {
            alone: Some(Alone { up, namespace: "vx-ingress".to_owned(), hardware: String::new(), ports }),
            ..list
        };
        let handed = vec![virtax_network_maps::single_node_port(6, 443).to_ne_bytes().to_vec()];
        let rules = "\t\tiifname != \"lo\" meta l4proto { tcp, udp } th dport { 30000-32767 } drop\n\
                     \t\tiifname != \"lo\" tcp dport { 443 } drop\n";
        let waits = Waits { handed, more_ports: true, ..Waits::default() };
        assert_eq!(silent(&list, &waits), Ok(Some(text(rules))));
    }

    #[test]
    fn a_machine_is_ended_only_by_the_tap_that_it_has_now() {
        let tap =
            |name: &str, last, device| Tap { name: name.to_owned(), address: Ipv4Addr::new(10, 64, 0, last), device };
        let list = [tap("one", 2, 7), tap("two", 3, 8), tap("three", 4, 9)];
        // Numbers of devices are others in each Linux.
        let now = [tap("one", 2, 3), tap("two", 4, 4), tap("four", 5, 5)];
        assert_eq!(still(&list, &now, "one"), Ok(Ipv4Addr::new(10, 64, 0, 2)));
        for name in ["two", "three", "four"] {
            assert!(still(&list, &now, name).is_err(), "{name}");
        }
    }

    #[test]
    fn nothing_is_ended_while_virtax_has_the_pins() {
        let pins = std::env::temp_dir().join(format!("raise-net-pins-{}", std::process::id()));
        fs::create_dir(&pins).expect("a new folder");
        let virtax = hold(&pins).expect("it is free");
        assert!(hold(&pins).expect_err("another one has it").contains("virtax itself runs here"));
        drop(virtax);
        hold(&pins).expect("it is free again");
        fs::remove_dir(&pins).expect("it is empty");
    }

    #[test]
    fn the_second_waits_for_the_first_but_not_for_ever() {
        let order = Mutex::new(Vec::new());
        let say = |word: &'static str| order.lock().expect("both are well").push(word);
        let long = Duration::from_secs(60);
        assert_eq!(one_after_the_other(|| say("silence"), long, || say("names")), ((), ()));
        // One that hangs until the other one is done, however long that takes.
        let (done, heard) = mpsc::channel::<()>();
        let hangs = move || {
            assert_eq!(heard.recv_timeout(long), Err(mpsc::RecvTimeoutError::Disconnected));
            say("silence");
        };
        let names = move || {
            say("names");
            drop(done);
        };
        one_after_the_other(hangs, Duration::from_millis(20), names);
        assert_eq!(*order.lock().expect("both are well"), ["silence", "names", "names", "silence"]);
    }

    #[test]
    fn a_network_that_was_begun_is_not_begun_again() {
        let folder = std::env::temp_dir().join(format!("raise-net-begun-{}", std::process::id()));
        let mark = folder.join("net-begun");
        let refused = |begun: Result<u8, String>| {
            assert!(begun.expect_err("one is not finished").contains("is not finished"));
        };
        // While one is at it, and after one that changed something and broke off.
        let begun = once(&mark, |changes| {
            *changes = true;
            refused(once(&mark, |_| Ok(1)));
            Err::<u8, _>("no card".to_owned())
        });
        assert_eq!(begun, Err("no card".to_owned()));
        refused(once(&mark, |_| Ok(2)));
        fs::remove_file(&mark).expect("it stayed");
        // One that was refused before it changed anything is no reason, and neither is one that is done.
        assert_eq!(once(&mark, |_| Err::<u8, _>("another list".to_owned())), Err("another list".to_owned()));
        for number in [3, 4] {
            let made = once(&mark, |changes| {
                *changes = true;
                Ok(number)
            });
            assert_eq!(made, Ok(number));
        }
        fs::remove_dir(&folder).expect("nothing is left in it");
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
