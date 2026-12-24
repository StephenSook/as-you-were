//! What virtax' tables held when their Linux died.
//!
//! The list is written a moment after each change, so a crash can come before it. A public port that has just gone to
//! another machine would lead to the old one then. The dead kernel's memory has every key as it was at the end, and the list
//! counts only for what cannot be read there.

use std::collections::HashMap;

use raise_dead::{Dead, Memory};
use serde::Serialize;

use crate::hash::{self, Entry};
use crate::known::{self, Known};
use crate::shape::Shape;
use crate::tables::Table;

/// From where the keys come that are put back.
#[derive(Debug, Default, Clone, PartialEq, Eq, Serialize)]
pub struct Keys {
    pub from_memory: usize,
    /// Those whose place in memory could not be read.
    pub from_list: usize,
    /// Of those from memory: keys that the list has with another value, or not at all.
    pub newer: usize,
    /// Keys of the list that were gone by then.
    pub gone: usize,
    /// The first reason for one from the list.
    pub why: Option<String>,
}

impl std::fmt::Display for Keys {
    fn fmt(&self, to: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let Self { from_memory, from_list, newer, gone, .. } = self;
        write!(
            to,
            "{from_memory} keys of virtax' tables as the crashed Linux had them ({newer} newer than the list, {gone} of \
             the list gone), {from_list} as the list has them"
        )
    }
}

/// The list as it would have been at the end, from where its keys come, and a line for each machine that is too new for it.
pub fn at_the_end<M: Memory>(list: &Known, dead: &Result<&Dead<M>, String>) -> (Known, Keys, Vec<String>) {
    let (mut known, mut keys) = (list.clone(), Keys::default());
    let shape = &list.kernel;
    let nodes = known.worker.iter_mut().chain(&mut known.ingress).flat_map(|node| &mut node.tables);
    let tables = nodes.chain(known.alone.iter_mut().map(|alone| &mut alone.ports)).chain(&mut known.tapped);
    tables.for_each(|table| take(table, dead, shape, &mut keys));

    // A tap with another number is another one, also when its machine has the address of an older one.
    let had = |entry: &Entry| list.tapped.iter().any(|tapped| tapped.entries.contains(entry));
    let there = known.tapped.iter().flat_map(|tapped| &tapped.entries);
    let (there, new): (Vec<_>, Vec<_>) = there.partition(|entry| had(entry));
    let addresses =
        |entries: Vec<&Entry>| entries.iter().filter_map(|(_, at)| known::address(at).ok()).collect::<Vec<_>>();
    let (there, new) = (addresses(there), addresses(new));
    known.taps.retain(|tap| there.contains(&tap.address));
    if let Some(worker) = &mut known.worker {
        worker.keep_only(&known.taps);
    }
    // The name of a tap is not in virtax' tables.
    let new = new.iter().map(|at| format!("machine {at} came after the last list, so it has no network here"));
    let new = new.collect();
    (known, keys, new)
}

fn take<M: Memory>(table: &mut Table, dead: &Result<&Dead<M>, String>, shape: &Shape, keys: &mut Keys) {
    let held = match dead.as_ref().map_err(String::clone).and_then(|dead| hash::read(dead, shape, &table.map)) {
        Ok(held) => held,
        Err(why) => {
            keys.from_list += table.entries.len();
            keys.why.get_or_insert(why);
            return;
        }
    };
    let by_key = |entries: &[Entry]| entries.iter().cloned().collect::<HashMap<_, _>>();
    let (last, list) = (by_key(&held.entries), by_key(&table.entries));
    keys.from_memory += last.len();
    keys.newer += last.iter().filter(|(key, value)| list.get(*key) != Some(value)).count();
    let not_there = list.into_iter().filter(|(key, _)| !last.contains_key(key));
    let (lost, gone): (Vec<_>, Vec<_>) = not_there.partition(|(key, _)| held.has_lost(key));
    (keys.from_list, keys.gone) = (keys.from_list + lost.len(), keys.gone + gone.len());
    let mut entries: Vec<_> = last.into_iter().chain(lost).collect();
    if let Some(why) = held.broken.why {
        keys.why.get_or_insert(why);
    }
    entries.sort();
    table.entries = entries;
}

#[cfg(test)]
mod tests {
    use std::net::Ipv4Addr;

    use super::*;
    use crate::hash::{Map, made_up};
    use crate::known::{PLACE, Tap, made_up::a_list};
    use raise_dead::made_up::{BEGINS, BUILD, Pages, TOLD};
    use virtax_network_maps::{names, place};

    const PORT: [u8; 8] = [192, 0, 2, 7, 0x78, 0xa8, 6, 0];
    const LATER: [u8; 8] = [192, 0, 2, 7, 0x78, 0xa9, 6, 0];
    const ONE: [u8; 4] = [10, 64, 0, 2];
    const TWO: [u8; 4] = [10, 64, 0, 3];
    const THREE: [u8; 4] = [10, 64, 0, 4];

    fn net(kind: u8) -> Vec<u8> {
        let mut value = vec![0; 24];
        value[*PLACE.start()] = 1;
        value[20] = kind;
        value
    }

    fn table(id: u32, name: &str, entries: &[(&[u8], &[u8])]) -> Table {
        let entries: Vec<Entry> = entries.iter().map(|(key, value)| (key.to_vec(), value.to_vec())).collect();
        let (key, value) = entries.first().map_or((8, 4), |(key, value)| (key.len(), value.len()));
        Table { map: Map { name: name.to_owned(), id, key, value, most: 8 }, entries }
    }

    /// Machines one and two are here, and the public port leads to one.
    fn list(shape: Shape) -> Known {
        let mut list = a_list(shape);
        let here = net(place::HERE);
        let nets = table(64, names::NETS, &[(&ONE, &here), (&TWO, &here)]);
        list.worker.as_mut().expect("it has one").tables = vec![nets];
        list.ingress.as_mut().expect("it has one").tables = vec![table(65, names::PUBLIC, &[(&PORT, &ONE)])];
        list.tapped = Some(table(66, names::TAPS, &[(&[7, 0, 0, 0], &ONE), (&[8, 0, 0, 0], &TWO)]));
        list.taps = [("virtax-one", ONE), ("virtax-two", TWO)]
            .map(|(name, at)| Tap { name: name.to_owned(), address: at.into() })
            .to_vec();
        list
    }

    /// The kernel at its end: the port leads to two and there is one more, machine one is on another server, and machine
    /// three has come.
    fn end() -> (Pages, Shape) {
        let (here, elsewhere) = (net(place::HERE), net(place::THERE));
        let tables = [
            table(64, names::NETS, &[(&ONE, &elsewhere), (&TWO, &here), (&THREE, &here)]),
            table(65, names::PUBLIC, &[(&PORT, &TWO), (&LATER, &TWO)]),
            table(66, names::TAPS, &[(&[8, 0, 0, 0], &TWO), (&[9, 0, 0, 0], &THREE)]),
        ];
        made_up::kernel(&tables.map(|table| (table.map, table.entries)))
    }

    fn entries<'a>(known: &'a Known, name: &str) -> &'a [Entry] {
        let nodes = [&known.worker, &known.ingress].into_iter().flatten();
        let mut tables = nodes.flat_map(|node| &node.tables).filter(|table| table.map.name == name);
        &tables.next().expect("the list has it").entries
    }

    #[test]
    fn each_key_is_as_the_dead_kernel_had_it_and_not_as_the_list_has_it() {
        let (pages, shape) = end();
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let (known, keys, new) = at_the_end(&list(shape), &Ok(&dead));
        assert_eq!(entries(&known, names::PUBLIC), [(PORT.to_vec(), TWO.to_vec()), (LATER.to_vec(), TWO.to_vec())]);
        // Three is here, but nobody knows the name of its tap.
        let nets = [(ONE.to_vec(), net(place::THERE)), (TWO.to_vec(), net(place::HERE))];
        assert_eq!(entries(&known, names::NETS), nets);
        assert_eq!(known.taps, [Tap { name: "virtax-two".to_owned(), address: Ipv4Addr::from(TWO) }]);
        assert_eq!(keys, Keys { from_memory: 7, newer: 5, gone: 1, ..Keys::default() });
        assert_eq!(new, ["machine 10.64.0.4 came after the last list, so it has no network here"]);
    }

    #[test]
    fn a_machine_with_the_address_of_an_older_one_does_not_get_that_ones_tap() {
        let (pages, shape) = end();
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let mut list = list(shape);
        list.tapped.as_mut().expect("it has taps").entries[1].0 = vec![6, 0, 0, 0];
        let (known, _, new) = at_the_end(&list, &Ok(&dead));
        assert_eq!(known.taps, []);
        let new: Vec<_> = new.iter().filter_map(|line| line.split(' ').nth(1)).collect();
        assert_eq!(new, ["10.64.0.3", "10.64.0.4"]);
    }

    #[test]
    fn the_list_counts_for_what_cannot_be_read() {
        let (pages, shape) = end();
        let list = list(shape);
        let why = "encrypted".to_owned();
        let (known, keys, new) = at_the_end(&list, &Err::<&Dead<&Pages>, _>(why.clone()));
        assert_eq!((known, new), (list.clone(), Vec::new()));
        assert_eq!(keys, Keys { from_list: 5, why: Some(why), ..Keys::default() });

        // One row of one table is damaged: a key of the list that belongs there stays, and any other one that is not in
        // the memory is gone.
        let dead = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let old = |key: [u8; 8]| (key.to_vec(), ONE.to_vec());
        let mut longer = list;
        let ports = (0_u8..64).map(|low| [192, 0, 2, 7, 0x80, low, 6, 0]);
        let table = &mut longer.ingress.as_mut().expect("it has one").tables[0];
        table.entries = std::iter::once(PORT).chain(ports.clone()).map(old).collect();
        let map = table.map.clone();
        made_up::damage(&pages, 1, &PORT);
        let (known, keys, _) = at_the_end(&longer, &Ok(&dead));
        let kept: Vec<Entry> =
            ports.filter(|port| made_up::row(port, map.most) == made_up::row(&PORT, map.most)).map(old).collect();
        assert!((1..63).contains(&kept.len()), "{}", kept.len());
        let found = entries(&known, names::PUBLIC);
        assert!(found.contains(&old(PORT)) && kept.iter().all(|entry| found.contains(entry)), "{found:?}");
        assert_eq!((keys.from_list, keys.gone), (kept.len() + 1, 64 - kept.len() + 1));
        assert!(keys.why.is_some_and(|why| why.starts_with("row ")));
    }

    #[test]
    fn it_is_said_from_which_side_the_keys_come() {
        let keys = Keys { from_memory: 7, from_list: 2, newer: 5, gone: 1, why: None };
        assert_eq!(
            keys.to_string(),
            "7 keys of virtax' tables as the crashed Linux had them (5 newer than the list, 1 of the list gone), 2 as the \
             list has them"
        );
    }
}
