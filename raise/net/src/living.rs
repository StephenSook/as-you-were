//! The Linux that runs, read in the way in which the next one has to read it. What cannot be read now cannot be read
//! after a crash either, and then every public port and machine waits for virtax. That has to be known before.

use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io;
use std::os::unix::fs::FileExt;
use std::path::Path;
use std::time::Duration;

use raise_dead::{Dead, Memory};
use virtax_network_maps::PIN_DIRECTORY;

use crate::known::{INGRESS_PINS, Known, Node};
use crate::shape::Shape;
use crate::tables::{Pinned, Table, still_says};
use crate::{flows, hash, nat};

const MEMORY: &str = "/proc/kcore";
/// Where the kernel says at which place it has put its words for readers of its memory.
const TOLD: &str = "/sys/kernel/vmcoreinfo";
/// How far its clock in memory can be behind: it is written with a tick, and there are none while nothing runs.
const BEHIND: Duration = Duration::from_secs(5);
/// How often a table that changes all the time is read before a connection counts as not found.
const LOOKS: usize = 5;

/// The memory of this computer, as far as this Linux uses it.
struct Living {
    file: File,
    /// The physical address of each part, its length, and where it begins in the file.
    parts: Vec<[u64; 3]>,
}

impl Living {
    fn open() -> Result<Self, String> {
        let failed = |error: io::Error| format!("{MEMORY}: {error}");
        let file = File::open(MEMORY).map_err(failed)?;
        let mut head = [0; 64];
        file.read_exact_at(&mut head, 0).map_err(failed)?;
        let mut list = vec![0; usize::from(u16::from_ne_bytes([head[56], head[57]])) * 56];
        file.read_exact_at(&mut list, word(&head, 32)).map_err(failed)?;
        Ok(Self { file, parts: parts(&list) })
    }
}

impl Memory for Living {
    fn read(&self, mut physical: u64, mut to: &mut [u8]) -> Result<(), String> {
        while !to.is_empty() {
            let part = self.parts.iter().find(|[begin, length, _]| physical.wrapping_sub(*begin) < *length);
            let [begin, length, at] = part.ok_or_else(|| format!("{MEMORY} has no memory at {physical:#x}"))?;
            let inside = physical - begin;
            let some = to.len().min(usize::try_from(length - inside).unwrap_or(usize::MAX));
            let (now, later) = to.split_at_mut(some);
            self.file.read_exact_at(now, at + inside).map_err(|error| format!("{MEMORY}: {error}"))?;
            physical += some as u64;
            to = later;
        }
        Ok(())
    }

    fn has(&self, physical: u64, bytes: u64) -> bool {
        self.parts.iter().any(|[begin, length, _]| {
            physical.checked_sub(*begin).and_then(|inside| length.checked_sub(inside)).is_some_and(|left| bytes <= left)
        })
    }
}

/// Eight bytes that are known to be there.
fn word(bytes: &[u8], at: usize) -> u64 {
    bytes.get(at..at + 8).and_then(|eight| eight.try_into().ok()).map_or(0, u64::from_ne_bytes)
}

/// The parts with memory in the list of the file. Those that are addresses of the kernel alone have a physical one of -1.
fn parts(list: &[u8]) -> Vec<[u64; 3]> {
    let parts = list.as_chunks::<56>().0.iter().filter(|part| part[..4] == 1_u32.to_ne_bytes());
    parts.map(|part| [word(part, 24), word(part, 32), word(part, 8)]).filter(|[begin, ..]| *begin != u64::MAX).collect()
}

fn open(shape: &Shape) -> Result<Dead<Living>, String> {
    let memory = Living::open()?;
    let text = fs::read_to_string(TOLD).map_err(|error| format!("{TOLD}: {error}"))?;
    let number = |text: &str| u64::from_str_radix(text.trim_start_matches("0x"), 16).ok();
    let place = text.split_whitespace().next().and_then(number).ok_or_else(|| format!("{TOLD} names no place"))?;
    // A note: the lengths of its name and of its text, its kind, and the name VMCOREINFO in twelve bytes.
    let mut head = [0; 24];
    memory.read(place, &mut head)?;
    if head[12..23] != *b"VMCOREINFO\0" {
        return Err(format!("what {TOLD} leads to is something else"));
    }
    let mut told = vec![0; usize::from(u16::from_ne_bytes([head[4], head[5]]))];
    memory.read(place + 24, &mut told)?;
    shape.of_kernel(memory, &String::from_utf8_lossy(&told))
}

/// Reads all that `raise-net put` reads out of a dead kernel, and compares it with what this kernel says itself. `known`
/// is the network of now, with the places in this kernel that the list has.
pub fn check(known: &Known) -> Result<(), String> {
    compare(known).map_err(|why| without_places(&why))
}

/// Where things lie in the kernel's memory is not for a server's log.
fn without_places(why: &str) -> String {
    why.split(' ')
        .map(|word| if word.starts_with("0x") { "a place in memory" } else { word })
        .collect::<Vec<_>>()
        .join(" ")
}

fn compare(known: &Known) -> Result<(), String> {
    let kernel = open(&known.kernel)?;
    let clock = Duration::from_nanos(flows::now(&kernel, &known.kernel)?);
    let now = monotonic()?;
    if clock > now + BEHIND || clock + BEHIND < now {
        return Err(format!("the clock there says {clock:?}, and it is {now:?}"));
    }
    state(&kernel, known)?;
    let ingress = if known.alone.is_some() { INGRESS_PINS } else { PIN_DIRECTORY };
    for (node, pins) in [(&known.worker, PIN_DIRECTORY), (&known.ingress, ingress)] {
        let Some(node) = node else { continue };
        connections(&kernel, &known.kernel, node, Path::new(pins))?;
    }
    if let Some([most, _]) = known.connections {
        let found = nat::find(&kernel, &known.kernel, most)?;
        // The kernel works out a row for each. One that is being made or taken away right now can stand elsewhere.
        if !found.connections.is_empty() && !found.connections.iter().any(|one| one.fits) {
            return Err(format!("not one of {} connections stands in its row", found.connections.len()));
        }
    }
    Ok(())
}

/// Compares the tables that say who gets a packet.
fn state<M: Memory>(kernel: &Dead<M>, known: &Known) -> Result<(), String> {
    let nodes = [&known.worker, &known.ingress].into_iter().flatten().flat_map(|node: &Node| &node.tables);
    let others = known.tapped.iter().chain(known.alone.as_ref().map(|alone| &alone.ports));
    nodes.chain(others).try_for_each(|table: &Table| {
        let name = &table.map.name;
        let held = hash::read(kernel, &known.kernel, &table.map).map_err(|why| format!("{name}: {why}"))?;
        if let Some(why) = held.broken.why {
            return Err(format!("{name}: {why}"));
        }
        // The memory is read after the table was, and virtax goes on meanwhile.
        let held: HashMap<_, _> = held.entries.into_iter().collect();
        let stands = |key: &Vec<u8>, before: &[u8]| held.get(key).is_some_and(|now| still_says(name, before, now));
        match table.entries.iter().filter(|(key, before)| !stands(key, before)).count() {
            0 => Ok(()),
            lacks => {
                Err(format!("{name}: {lacks} of {} entries are not there or say something else", table.entries.len()))
            }
        }
    })
}

/// Compares the maps with the connections.
fn connections<M: Memory>(kernel: &Dead<M>, shape: &Shape, node: &Node, pins: &Path) -> Result<(), String> {
    for map in &node.flows {
        let name = &map.name;
        let keys = |entries: Vec<hash::Entry>| entries.into_iter().map(|(key, _)| key).collect();
        let pinned = Pinned::open(&pins.join(name))?;
        let there = || pinned.entries().map(keys).map_err(|error| format!("{name}: {error}"));
        let read =
            || hash::read(kernel, shape, map).map(|held| keys(held.entries)).map_err(|why| format!("{name}: {why}"));
        let (lacks, of) = never_found(there, read)?;
        if lacks > 0 {
            return Err(format!("{name}: {lacks} of {of} connections are not found"));
        }
    }
    Ok(())
}

type Keys = HashSet<Vec<u8>>;

/// How many of the keys that are `there` the whole time no look finds, and of how many. While a table is read its rows
/// change, and what stands behind such a change is missed: by one look, and not by each.
fn never_found(
    there: impl Fn() -> Result<Keys, String>,
    read: impl Fn() -> Result<Keys, String>,
) -> Result<(usize, usize), String> {
    let mut missing = there()?;
    let of = missing.len();
    for _ in 0..LOOKS {
        let held = read()?;
        missing.retain(|key| !held.contains(key));
        if missing.is_empty() {
            break;
        }
        let still = there()?;
        missing.retain(|key| still.contains(key));
    }
    Ok((missing.len(), of))
}

fn monotonic() -> Result<Duration, String> {
    let mut now = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // SAFETY: the kernel writes one timespec, and it lives through the call.
    if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut now) } != 0 {
        return Err(io::Error::last_os_error().to_string());
    }
    let parts = (u64::try_from(now.tv_sec), u32::try_from(now.tv_nsec));
    if let (Ok(seconds), Ok(rest)) = parts { Ok(Duration::new(seconds, rest)) } else { Err("no time".to_owned()) }
}

#[cfg(test)]
mod tests {
    use std::cell::Cell;

    use super::*;
    use crate::hash::{Map, made_up};
    use crate::known::made_up::{a_list, a_net, bytes, harmful};
    use raise_dead::made_up::{BEGINS, BUILD, TOLD};
    use virtax_network_maps::{Net, names};

    #[test]
    fn a_table_that_cannot_be_read_is_named_before_the_crash() {
        let map = Map { name: names::NETS.to_owned(), id: 64, key: 4, value: 4, most: 8 };
        let entries = vec![(vec![10, 64, 0, 2], vec![7, 0, 0, 0]), (vec![10, 64, 0, 3], vec![8, 0, 0, 0])];
        let (pages, shape) = made_up::kernel(&[(map.clone(), entries.clone())]);
        let mut list = a_list(shape);
        (list.ingress, list.alone, list.tapped) = (None, None, None);
        let kernel = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
        let mut told = |entries: &[hash::Entry]| {
            let worker = list.worker.as_mut().expect("it has one");
            worker.tables = vec![Table { map: map.clone(), entries: entries.to_vec() }];
            state(&kernel, &list)
        };
        assert_eq!(told(&entries), Ok(()));
        // One that was there when it was asked for and is gone since is no reason, one that says something else is.
        assert_eq!(told(&entries[..1]), Ok(()));
        let other = [entries[0].clone(), (entries[1].0.clone(), vec![9, 0, 0, 0])];
        assert_eq!(told(&other), Err("VIRTAX_NETS: 1 of 2 entries are not there or say something else".to_owned()));
        made_up::damage(&pages, 0, &entries[1].0);
        let why = told(&entries).expect_err("a row breaks off");
        assert!(why.starts_with("VIRTAX_NETS: row ") && why.contains(" 0x"), "{why}");
        assert!(!without_places(&why).contains("0x") && without_places(&why).starts_with("VIRTAX_NETS: row "));
    }

    /// virtax goes on between the two readings.
    #[test]
    fn a_net_whose_position_goes_on_meanwhile_is_no_reason() {
        let map = Map { name: names::NETS.to_owned(), id: 64, key: 4, value: 24, most: 8 };
        let entry = |net| (vec![10, 64, 0, 2], bytes(net));
        let told = |before: Net, now: Net| {
            let (pages, shape) = made_up::kernel(&[(map.clone(), vec![entry(now)])]);
            let mut list = a_list(shape);
            (list.ingress, list.alone, list.tapped) = (None, None, None);
            list.worker.as_mut().expect("it has one").tables =
                vec![Table { map: map.clone(), entries: vec![entry(before)] }];
            let kernel = Dead::new(&pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked");
            state(&kernel, &list)
        };
        let other = Err("VIRTAX_NETS: 1 of 1 entries are not there or say something else".to_owned());
        assert_eq!((told(a_net(5), a_net(5)), told(a_net(5), a_net(6))), (Ok(()), Ok(())));
        assert_eq!(told(a_net(5), a_net(4)), other, "one that went back");
        for (what, net) in harmful(6) {
            assert_eq!(told(a_net(5), net), other, "{what}");
        }
    }

    #[test]
    fn a_connection_that_one_look_misses_is_found_by_another() {
        let keys = |which: &[u8]| which.iter().map(|key| vec![*key]).collect::<Keys>();
        let told = |looks: &[&[u8]], there: &[&[u8]]| {
            let next = |of: &[&[u8]], at: &Cell<usize>| {
                let which = of[at.get().min(of.len() - 1)];
                at.set(at.get() + 1);
                Ok(keys(which))
            };
            let (read, asked) = (Cell::new(0), Cell::new(0));
            let answer = never_found(|| next(there, &asked), || next(looks, &read)).expect("both can be read");
            (answer, read.get())
        };
        let all: &[&[u8]] = &[&[1, 2, 3]];
        assert_eq!(told(all, all), ((0, 3), 1));
        // Each look breaks off somewhere else.
        assert_eq!(told(&[&[1], &[1, 2], &[2, 3]], all), ((0, 3), 3));
        assert_eq!(told(&[&[1]], &[&[1, 2, 3], &[1, 3], &[1]]), ((0, 3), 3), "two that ended meanwhile");
        assert_eq!(told(&[&[1, 2]], all), ((1, 3), LOOKS), "one that is there all the time and never found");
        assert_eq!(told(&[&[]], &[&[]]), ((0, 0), 1));
    }

    #[test]
    fn only_parts_that_are_memory_are_read() {
        let part = |kind: u32, at: u64, physical: u64, length: u64| {
            let mut part = [0; 56];
            part[..4].copy_from_slice(&kind.to_ne_bytes());
            for (place, word) in [(8, at), (24, physical), (32, length)] {
                part[place..place + 8].copy_from_slice(&word.to_ne_bytes());
            }
            part
        };
        let list = [part(4, 1, 0, 9), part(1, 2, u64::MAX, 9), part(1, 0x3000, 0x1000, 0x2000)].concat();
        assert_eq!(parts(&list), [[0x1000, 0x2000, 0x3000]]);
    }
}
