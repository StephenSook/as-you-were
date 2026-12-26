//! What virtax' tables held when their Linux died.
//!
//! Two can say it. The list is written a moment after each change, so a crash can come before it. The dead kernel's memory
//! has every key as it was at the end, but a crash can come from damage to that memory. A packet that waits can still go
//! to its machine, and one that a wrong machine got cannot be called back. So a key is put back only where both say the
//! same. Any other one waits: virtax writes it itself as soon as it runs. The connections are another matter: they are in
//! the memory alone, and `flows` and `nat` look at each of them.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::net::Ipv4Addr;

use raise_dead::{Dead, Memory};
use serde::Serialize;
use virtax_network_maps::names;

use crate::hash::{self, Entry};
use crate::known::{self, Known, PLACE, Tap, address, is_here, number};
use crate::shape::Shape;
use crate::tables::{Table, still_says};

const DIFFERENT: &str = "the list and the crashed Linux do not say the same";
const UNREAD: &str = "what the crashed Linux had cannot be read";
const OPEN: &str =
    "machines may open connections to a server that was added just before the crash until virtax writes its table";

/// What became of the keys of virtax' tables.
#[derive(Debug, Default, Clone, PartialEq, Eq, Serialize)]
pub struct Keys {
    /// Put back: the list and the dead kernel's memory say the same.
    pub same: usize,
    /// Keys of the list that were gone by then.
    pub gone: usize,
    /// These wait for virtax: one of the two has another value, or does not have the key,
    pub different: usize,
    /// or the place in memory where the key would be cannot be read.
    pub unread: usize,
    /// The first reason why something cannot be read.
    pub why: Option<String>,
}

impl std::fmt::Display for Keys {
    fn fmt(&self, to: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let Self { same, gone, different, unread, .. } = self;
        write!(
            to,
            "{same} keys of virtax' tables are as they were, {gone} of the list were gone, and {} wait for virtax \
             ({different} because {DIFFERENT}, {unread} because {UNREAD})",
            different + unread
        )
    }
}

/// What is not put back because it is not sure.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Waits {
    /// Public ports, each with every value that one of the two has for it.
    pub public: Vec<Entry>,
    /// Ports that the host hands to the ingress node, as virtax writes them there.
    pub handed: Vec<Vec<u8>>,
    /// Whether there can be ports that are not even in the list.
    pub more_ports: bool,
    pub machines: BTreeMap<Ipv4Addr, &'static str>,
    /// Those of them that are on this server and not in the list, so that nobody can say the name of their tap.
    pub unnamed: BTreeSet<Ipv4Addr>,
    /// All of it for a person to read.
    pub lines: Vec<String>,
}

/// The network at the end, as far as it is sure.
#[derive(Debug, Clone)]
pub struct End {
    pub known: Known,
    pub keys: Keys,
    pub waits: Waits,
}

/// A key that waits, with the values that the two have for it.
struct Wait {
    key: Vec<u8>,
    values: Vec<Vec<u8>>,
    why: &'static str,
}

impl Wait {
    fn entries(&self) -> impl Iterator<Item = Entry> {
        self.values.iter().map(|value| (self.key.clone(), value.clone()))
    }
}

pub fn at_the_end<M: Memory>(list: &Known, dead: &Result<&Dead<M>, String>) -> End {
    let (mut known, mut keys, mut waits) = (list.clone(), Keys::default(), Waits::default());
    let mut compared = |table: &mut Table| compare(table, dead, &list.kernel, &mut keys);
    let Known { worker, ingress, alone, tapped, .. } = &mut known;
    let machines_of = if worker.is_some() { "worker: " } else { "ingress: " };
    for (whose, node) in [("worker: ", worker), ("ingress: ", ingress)] {
        for table in node.iter_mut().flat_map(|node| &mut node.tables) {
            let (waiting, unread) = compared(table);
            match table.map.name.as_str() {
                names::PUBLIC => {
                    let line = |wait: &Wait| {
                        let port = known::port(&wait.key);
                        format!("public port {port} is silent until virtax writes it again: {}", wait.why)
                    };
                    waits.lines.extend(waiting.iter().map(line));
                    waits.public.extend(waiting.iter().flat_map(Wait::entries));
                    waits.more_ports |= unread;
                }
                names::NETS if whose == machines_of => {
                    for (at, wait) in waiting.iter().filter_map(|wait| Some((address(&wait.key).ok()?, wait))) {
                        waits.machines.insert(at, wait.why);
                        // The machines behind an ingress node are on other servers.
                        if whose == "worker: " && wait.values.iter().any(|net| is_here(net)) {
                            waits.unnamed.insert(at);
                        }
                    }
                }
                // Of the entries that can be read none is missing: they come from both.
                names::NODES if unread && whose == "worker: " => waits.lines.push(format!("{OPEN}: {UNREAD}")),
                name => waits.lines.extend(line(&format!("{whose}{name}"), &waiting)),
            }
        }
    }
    if let Some(alone) = alone {
        let (waiting, unread) = compared(&mut alone.ports);
        waits.lines.extend(line(names::SINGLE_NODE_PORTS, &waiting));
        waits.handed = waiting.into_iter().map(|wait| wait.key).collect();
        waits.more_ports |= unread;
    }
    if waits.more_ports {
        waits.lines.push(format!("public ports can be missing that are not in the list: {UNREAD}"));
    }

    // Every tap that one of the two has for an address. A tap is made anew before its net is pointed at it, so there can be
    // two for a moment.
    let mut every: HashMap<Ipv4Addr, Vec<(Option<u32>, &'static str)>> = HashMap::new();
    if let Some(tapped) = tapped {
        let (waiting, _) = compared(tapped);
        let waiting = waiting.iter().flat_map(|wait| wait.entries().map(|entry| (entry, wait.why)));
        for ((key, at), why) in tapped.entries.iter().cloned().map(|entry| (entry, DIFFERENT)).chain(waiting) {
            if let Ok(at) = address(&at) {
                every.entry(at).or_default().push((number(&key).ok(), why));
            }
        }
    }
    let nets = known.worker.as_ref().map_or(&[][..], |worker| worker.entries_in(names::NETS));
    let points_at = |tap: &Tap| {
        nets.iter().any(|(at, net)| {
            *at == tap.address.octets() && is_here(net) && net.get(PLACE) == Some(&tap.device.to_ne_bytes()[..])
        })
    };
    let both_have = |tap: &Tap| {
        let entry = (tap.device.to_ne_bytes().to_vec(), tap.address.octets().to_vec());
        known.tapped.as_ref().is_some_and(|tapped| tapped.entries.contains(&entry))
    };
    let only = |tap: &Tap| every.get(&tap.address).is_some_and(|taps| taps.len() == 1);
    let sure: Vec<Tap> =
        list.taps.iter().filter(|tap| points_at(tap) && both_have(tap) && only(tap)).cloned().collect();
    for (at, taps) in &every {
        if !sure.iter().any(|tap| tap.address == *at) {
            waits.machines.entry(*at).or_insert(taps[0].1);
            waits.unnamed.insert(*at);
        }
    }
    waits.unnamed.retain(|at| !list.taps.iter().any(|tap| tap.address == *at));
    known.taps = sure;
    if let Some(worker) = &mut known.worker {
        // Whatever goes here was counted as the same in both.
        let without = worker.keep_only(&known.taps);
        (keys.same, keys.different) = (keys.same - without, keys.different + without);
    }
    // Nobody gets a packet for a machine that waits, whichever node it comes to.
    for table in [&mut known.worker, &mut known.ingress].into_iter().flatten().flat_map(|node| &mut node.tables) {
        if table.map.name == names::NETS {
            let before = table.entries.len();
            table.entries.retain(|(key, _)| address(key).is_ok_and(|at| !waits.machines.contains_key(&at)));
            let without = before - table.entries.len();
            (keys.same, keys.different) = (keys.same - without, keys.different + without);
        }
    }
    let machines = waits.machines.iter().map(|(at, why)| {
        format!("machine {at}{} has no network until virtax gives it one: {why}", known::taps_of(&list.taps, *at))
    });
    waits.lines.extend(machines.collect::<Vec<_>>());
    End { known, keys, waits }
}

/// Says that keys of a table wait.
fn line(table: &str, waiting: &[Wait]) -> Option<String> {
    let first = waiting.first()?;
    Some(format!("{} entries of {table} wait for virtax: {}", waiting.len(), first.why))
}

/// Leaves in the table what both say, and gives the rest, and whether a part of the memory's table cannot be read.
fn compare<M: Memory>(
    table: &mut Table,
    dead: &Result<&Dead<M>, String>,
    shape: &Shape,
    keys: &mut Keys,
) -> (Vec<Wait>, bool) {
    let held = dead.as_ref().map_err(String::clone).and_then(|dead| hash::read(dead, shape, &table.map));
    let unread = held.as_ref().map_or_else(|why| Some(why.clone()), |held| held.broken.why.clone());
    let mut last: BTreeMap<Vec<u8>, Vec<u8>> =
        held.iter().flat_map(|held| &held.entries).map(|(key, value)| (key.clone(), value.clone())).collect();
    let (mut same, mut waiting) = (Vec::new(), Vec::new());
    for (key, value) in std::mem::take(&mut table.entries) {
        match last.remove(&key) {
            Some(last) => match both(&table.map.name, &value, &last) {
                Some(value) => same.push((key, value)),
                None => waiting.push(Wait { key, values: vec![value, last], why: DIFFERENT }),
            },
            None if held.as_ref().is_ok_and(|held| !held.has_lost(&key)) => keys.gone += 1,
            None => waiting.push(Wait { key, values: vec![value], why: UNREAD }),
        }
    }
    waiting.extend(last.into_iter().map(|(key, value)| Wait { key, values: vec![value], why: DIFFERENT }));
    if table.map.name == names::NODES {
        // This table only forbids: machines open nothing to the addresses in it. One that says so is enough.
        same.extend(waiting.drain(..).filter_map(|wait| {
            let bits = |one: Vec<u8>, two: Vec<u8>| one.iter().zip(two).map(|(one, two)| one | two).collect();
            Some((wait.key, wait.values.into_iter().reduce(bits)?))
        }));
        same.sort();
    }
    keys.same += same.len();
    let different = waiting.iter().filter(|wait| wait.why == DIFFERENT).count();
    (keys.different, keys.unread) = (keys.different + different, keys.unread + waiting.len() - different);
    table.entries = same;
    if let Some(why) = &unread {
        keys.why.get_or_insert_with(|| why.clone());
    }
    (waiting, unread.is_some())
}

/// The value, if both say the same. Where they differ in the position of a net alone, the earlier one is taken, whichever
/// of the two has it: virtax writes over an entry only from the same position on.
fn both(map: &str, list: &[u8], last: &[u8]) -> Option<Vec<u8>> {
    let earlier = if still_says(map, list, last) { list } else { last };
    (still_says(map, list, last) || still_says(map, last, list)).then(|| earlier.to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hash::{Map, made_up};
    use crate::known::POSITION;
    use crate::known::made_up::a_list;
    use raise_dead::made_up::{BEGINS, BUILD, Pages, TOLD};
    use virtax_network_maps::{Net, place};

    const PORT: [u8; 8] = [192, 0, 2, 7, 0x78, 0xa8, 6, 0];
    const LATER: [u8; 8] = [192, 0, 2, 7, 0x78, 0xa9, 6, 0];
    const ONE: [u8; 4] = [10, 64, 0, 2];
    const TWO: [u8; 4] = [10, 64, 0, 3];
    const THREE: [u8; 4] = [10, 64, 0, 4];

    /// The entry of a net at tap `at`, or on the worker with that number.
    fn net(kind: u8, at: u32, position: u8) -> Vec<u8> {
        let mut value = vec![0; 24];
        value[*POSITION.start()] = position;
        value[PLACE].copy_from_slice(&at.to_ne_bytes());
        value[20] = kind;
        value
    }

    fn table(id: u32, name: &str, entries: &[(&[u8], &[u8])]) -> Table {
        let entries: Vec<Entry> = entries.iter().map(|(key, value)| (key.to_vec(), value.to_vec())).collect();
        let (key, value) = entries.first().map_or((8, 4), |(key, value)| (key.len(), value.len()));
        Table { map: Map { name: name.to_owned(), id, key, value, most: 8 }, entries }
    }

    /// Machines one and two are here, and the public port leads to one.
    fn tables() -> [Table; 3] {
        [
            table(64, names::NETS, &[(&ONE, &net(place::HERE, 7, 5)), (&TWO, &net(place::HERE, 8, 5))]),
            table(65, names::PUBLIC, &[(&PORT, &ONE)]),
            table(66, names::TAPS, &[(&[7, 0, 0, 0], &ONE), (&[8, 0, 0, 0], &TWO)]),
        ]
    }

    fn list(shape: Shape) -> Known {
        let mut list = a_list(shape);
        let [nets, public, tapped] = tables();
        list.worker.as_mut().expect("it has one").tables = vec![nets];
        list.ingress.as_mut().expect("it has one").tables = vec![public];
        list.tapped = Some(tapped);
        list.taps = [("virtax-one", ONE, 7), ("virtax-two", TWO, 8)]
            .map(|(name, at, device)| Tap { name: name.to_owned(), address: at.into(), device })
            .to_vec();
        list
    }

    /// What there is of the list when the dead kernel had these tables, and `damage` came to its memory.
    fn ended(tables: [Table; 3], damage: impl FnOnce(&Pages)) -> End {
        let (pages, shape) = made_up::kernel(&tables.map(|table| (table.map, table.entries)));
        damage(&pages);
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        at_the_end(&list(shape), &Ok(&dead))
    }

    fn entries<'a>(known: &'a Known, name: &str) -> &'a [Entry] {
        let nodes = [&known.worker, &known.ingress].into_iter().flatten();
        let mut tables = nodes.flat_map(|node| &node.tables).filter(|table| table.map.name == name);
        &tables.next().expect("the list has it").entries
    }

    fn taps(known: &Known) -> Vec<&str> {
        known.taps.iter().map(|tap| tap.name.as_str()).collect()
    }

    #[test]
    fn what_both_say_is_put_back() {
        let mut tables = tables();
        // Something else has happened in the cluster since the list.
        tables[0].entries[0].1 = net(place::HERE, 7, 6);
        let End { known, keys, waits } = ended(tables, |_| {});
        assert_eq!(taps(&known), ["virtax-one", "virtax-two"]);
        assert_eq!(entries(&known, names::PUBLIC), [(PORT.to_vec(), ONE.to_vec())]);
        assert_eq!(entries(&known, names::NETS)[0].1, net(place::HERE, 7, 5), "virtax has to be able to write over it");
        assert_eq!((keys, waits), (Keys { same: 5, ..Keys::default() }, Waits::default()));
    }

    /// The one that a crash meets: the list is behind by a position, or by a change that came with one.
    #[test]
    fn a_machine_comes_back_from_a_list_that_is_behind_by_a_position_alone() {
        use crate::known::made_up::{a_net, bytes, harmful};
        let of = |list: Net, last: Net| both(names::NETS, &bytes(list), &bytes(last));
        for (list, last) in [(5, 5), (5, 6), (5, u64::MAX), (6, 5)] {
            let earlier = bytes(a_net(list.min(last)));
            assert_eq!(of(a_net(list), a_net(last)), Some(earlier), "{list} and {last}");
        }
        for at in [4, 5, 6] {
            for (what, net) in harmful(at) {
                assert_eq!((of(a_net(5), net), of(net, a_net(5))), (None, None), "{what}, {at}");
            }
        }
        // In any other table those bytes are something else.
        assert_eq!(both(names::EGRESS, &bytes(a_net(5)), &bytes(a_net(6))), None);
    }

    #[test]
    fn a_port_waits_when_the_two_do_not_say_the_same() {
        // It went to machine two after the list, or something wrote over it: from here both look alike. One is new.
        let mut tables = tables();
        tables[1].entries = vec![(PORT.to_vec(), TWO.to_vec()), (LATER.to_vec(), TWO.to_vec())];
        let End { known, keys, waits } = ended(tables, |_| {});
        assert_eq!(entries(&known, names::PUBLIC), []);
        let entry = |port: [u8; 8], at: [u8; 4]| (port.to_vec(), at.to_vec());
        assert_eq!(waits.public, [entry(PORT, ONE), entry(PORT, TWO), entry(LATER, TWO)]);
        assert_eq!((keys.same, keys.different, keys.unread, waits.more_ports), (4, 2, 0, false));
        assert_eq!(
            waits.lines[0],
            "public port 192.0.2.7:30888/tcp is silent until virtax writes it again: the list and the crashed Linux do \
             not say the same"
        );
    }

    #[test]
    fn a_port_waits_when_it_cannot_be_read() {
        let End { known, keys, waits } = ended(tables(), |pages| made_up::damage(pages, 1, &PORT));
        assert_eq!(
            (entries(&known, names::PUBLIC), &waits.public[..]),
            (&[][..], &[(PORT.to_vec(), ONE.to_vec())][..])
        );
        assert_eq!((keys.same, keys.different, keys.unread, waits.more_ports), (4, 0, 1, true));
        assert!(keys.why.is_some_and(|why| why.starts_with("row ")));
        // Only the ports in that row: another one that is not there is gone.
        let row = made_up::row(&PORT, 8);
        let other = (0_u8..).map(|low| [192, 0, 2, 7, 0x80, low, 6, 0]).find(|port| made_up::row(port, 8) != row);
        let other = other.expect("there is always one more");
        let (pages, shape) = made_up::kernel(&tables().map(|table| (table.map, table.entries)));
        made_up::damage(&pages, 1, &PORT);
        let mut list = list(shape);
        list.ingress.as_mut().expect("it has one").tables[0].entries.push((other.to_vec(), ONE.to_vec()));
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let keys = at_the_end(&list, &Ok(&dead)).keys;
        assert_eq!((keys.unread, keys.gone), (1, 1));
    }

    #[test]
    fn everything_waits_when_nothing_can_be_read() {
        let list = list(Shape::of(&[], &[]));
        let why = "encrypted".to_owned();
        let End { known, keys, waits } = at_the_end(&list, &Err::<&Dead<&Pages>, _>(why.clone()));
        assert_eq!(
            (known.taps.len(), entries(&known, names::NETS), entries(&known, names::PUBLIC)),
            (0, &[][..], &[][..])
        );
        assert_eq!(keys, Keys { unread: 5, why: Some(why), ..Keys::default() });
        assert_eq!(waits.machines.keys().copied().collect::<Vec<_>>(), [ONE, TWO].map(Ipv4Addr::from));
        assert_eq!(
            waits.lines[2],
            "machine 10.64.0.2 (virtax-one) has no network until virtax gives it one: what the crashed Linux had cannot \
             be read"
        );
    }

    #[test]
    fn a_machine_that_waits_is_named_by_each_tap_of_its_address() {
        let mut list = list(Shape::of(&[], &[]));
        list.taps.push(Tap { name: "virtax-new".to_owned(), address: ONE.into(), device: 9 });
        let End { waits, .. } = at_the_end(&list, &Err::<&Dead<&Pages>, _>("encrypted".to_owned()));
        assert!(waits.lines[2].starts_with("machine 10.64.0.2 (virtax-one) (virtax-new) has no network"), "{waits:?}");
    }

    #[test]
    fn a_machine_waits_unless_its_net_and_its_only_tap_agree() {
        let changed = |change: &dyn Fn(&mut [Table; 3])| {
            let mut tables = tables();
            change(&mut tables);
            let End { known, waits, .. } = ended(tables, |_| {});
            let here = entries(&known, names::NETS).iter().filter(|(_, net)| is_here(net)).count();
            assert_eq!(here, known.taps.len(), "a net here has a tap");
            // Only the machine that is new has no name.
            assert!(waits.unnamed.iter().eq(waits.machines.keys().filter(|at| at.octets() == THREE)));
            (taps(&known).join(" "), waits.machines.into_keys().map(|at| at.octets()[3]).collect::<Vec<_>>())
        };
        let (both, two) = (|| "virtax-one virtax-two".to_owned(), || "virtax-two".to_owned());
        let tap = |tables: &mut [Table; 3], at: [u8; 4]| tables[2].entries.push((vec![9, 0, 0, 0], at.to_vec()));
        assert_eq!(changed(&|_| {}), (both(), vec![]));
        assert_eq!(changed(&|tables| tap(tables, ONE)), (two(), vec![2]), "a second tap");
        assert_eq!(changed(&|tables| tap(tables, THREE)), (both(), vec![4]), "a machine that is new");
        let net_alone = |tables: &mut [Table; 3]| tables[0].entries.push((THREE.to_vec(), net(place::HERE, 9, 5)));
        assert_eq!(changed(&net_alone), (both(), vec![4]), "one whose tap cannot be found");
        let to = |net: Vec<u8>| move |tables: &mut [Table; 3]| tables[0].entries[0].1.clone_from(&net);
        assert_eq!(changed(&to(net(place::THERE, 7, 5))), (two(), vec![2]), "a net on another worker");
        assert_eq!(changed(&to(net(place::HERE, 8, 5))), (two(), vec![2]), "a net at the tap of another one");
        let without = |tables: &mut [Table; 3]| drop(tables[2].entries.remove(0));
        assert_eq!(changed(&without), (two(), vec![]), "a net without a tap");
        let gone = |tables: &mut [Table; 3]| {
            tables[0].entries.remove(0);
            tables[2].entries.remove(0);
        };
        assert_eq!(changed(&gone), (two(), vec![]), "a machine that was stopped");
    }

    #[test]
    fn it_is_said_when_a_server_can_be_missing_that_machines_must_not_reach() {
        let nodes = table(67, names::NODES, &[(&ONE, &[1])]);
        let [nets, public, tapped] = tables();
        let all = [nets, public, tapped, nodes.clone()];
        let (pages, shape) = made_up::kernel(&all.map(|table| (table.map, table.entries)));
        let mut list = list(shape);
        list.worker.as_mut().expect("it has one").tables.push(nodes);
        let lines = || {
            let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
            let End { known, waits, .. } = at_the_end(&list, &Ok(&dead));
            assert_eq!(entries(&known, names::NODES).len(), 1);
            waits.lines
        };
        assert_eq!(lines(), [""; 0]);
        made_up::damage(&pages, 3, &ONE);
        assert_eq!(
            lines(),
            ["machines may open connections to a server that was added just before the crash until virtax writes its \
              table: what the crashed Linux had cannot be read"]
        );
    }

    #[test]
    fn what_is_forbidden_stays_forbidden_when_only_one_says_so() {
        let mut table = table(65, names::NODES, &[(&ONE, &[1]), (&TWO, &[1])]);
        let last = [(TWO.to_vec(), vec![2]), (THREE.to_vec(), vec![1])];
        let (pages, shape) = made_up::kernel(&[(table.map.clone(), last.to_vec())]);
        let mut keys = Keys::default();
        let gone = |table: &Table| table.entries.iter().all(|(key, _)| *key != ONE);
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let (waiting, _) = compare(&mut table, &Ok(&dead), &shape, &mut keys);
        assert_eq!((waiting.len(), keys.different, keys.gone), (0, 0, 1));
        assert!(gone(&table), "both say that it was gone");
        assert_eq!(table.entries, [(TWO.to_vec(), vec![3]), (THREE.to_vec(), vec![1])]);
        // And when nothing can be read, the list is enough.
        let (waiting, _) = compare(&mut table, &Err::<&Dead<&Pages>, _>("encrypted".to_owned()), &shape, &mut keys);
        assert_eq!((waiting.len(), table.entries.len()), (0, 2));
    }

    #[test]
    fn it_is_said_what_became_of_the_keys() {
        let keys = Keys { same: 7, gone: 1, different: 2, unread: 3, why: None };
        assert_eq!(
            keys.to_string(),
            "7 keys of virtax' tables are as they were, 1 of the list were gone, and 5 wait for virtax (2 because the \
             list and the crashed Linux do not say the same, 3 because what the crashed Linux had cannot be read)"
        );
    }
}
