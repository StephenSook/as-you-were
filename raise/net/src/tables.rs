//! The pinned maps of virtax' packet programs, read and written as plain bytes.

use std::collections::BTreeSet;
use std::ffi::CString;
use std::fs;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

use serde::{Deserialize, Serialize};
use virtax_network_maps::names;

use crate::hash::Map;
use crate::known::POSITION;

/// What a map held at one moment. Two of them are compared with `still` alone.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[cfg_attr(test, derive(PartialEq, Eq))]
pub struct Table {
    /// The map itself. What it holds at the end of its Linux can be read there.
    #[serde(flatten)]
    pub map: Map,
    #[serde(with = "hex")]
    pub entries: Vec<(Vec<u8>, Vec<u8>)>,
}

/// A map that is pinned in the file system for them.
#[derive(Debug)]
pub struct Pinned {
    map: OwnedFd,
    pub key: usize,
    pub value: usize,
    pub most: u32,
    /// Its number in this kernel, which no other map gets as long as the kernel runs.
    pub id: u32,
}

const MAP_LOOKUP: libc::c_long = 1;
const MAP_UPDATE: libc::c_long = 2;
const MAP_DELETE: libc::c_long = 3;
const MAP_NEXT_KEY: libc::c_long = 4;
const OBJECT_GET: libc::c_long = 7;
const PROGRAM_BY_ID: libc::c_long = 13;
const MAP_BY_ID: libc::c_long = 14;
const OBJECT_INFO: libc::c_long = 15;

#[repr(C)]
#[derive(Default)]
struct Element {
    map: u32,
    _pad: u32,
    key: u64,
    value_or_next: u64,
    flags: u64,
}

#[repr(C)]
#[derive(Default)]
struct Object {
    path: u64,
    fd: u32,
    flags: u32,
}

#[repr(C)]
#[derive(Default)]
struct Info {
    fd: u32,
    length: u32,
    to: u64,
}

/// The beginning of what the kernel tells about a map (struct bpf_map_info).
#[repr(C)]
#[derive(Default)]
struct Shape {
    kind: u32,
    id: u32,
    key: u32,
    value: u32,
    most: u32,
    flags: u32,
    name: [u8; 16],
}

/// The beginning of what it tells about a program (struct bpf_prog_info).
#[repr(C)]
#[derive(Default)]
struct Program {
    kind: u32,
    id: u32,
    tag: [u8; 8],
    lengths: [u32; 2],
    code: [u64; 2],
    loaded: u64,
    by: u32,
    /// How many maps it uses, and where their numbers go.
    maps: u32,
    to: u64,
}

#[repr(C)]
#[derive(Default)]
struct Number {
    id: u32,
    next: u32,
    flags: u32,
}

fn bpf<T>(command: libc::c_long, argument: &mut T) -> io::Result<i32> {
    // SAFETY: the argument is a structure that this command reads, and the size of it goes with it. Every address in
    // it is that of a buffer of the caller that is as large as the map's keys or values and lives through the call.
    let done = unsafe { libc::syscall(libc::SYS_bpf, command, std::ptr::from_mut(argument), size_of::<T>()) };
    if done < 0 { Err(io::Error::last_os_error()) } else { Ok(i32::try_from(done).unwrap_or(0)) }
}

fn at(bytes: &[u8]) -> u64 {
    bytes.as_ptr() as u64
}

fn descriptor(command: libc::c_long, argument: &mut impl Sized) -> io::Result<OwnedFd> {
    let fd = bpf(command, argument)?;
    // SAFETY: the kernel just made this descriptor for us, and nothing else has it.
    Ok(unsafe { OwnedFd::from_raw_fd(fd) })
}

/// Whatever is pinned here.
fn pinned(path: &Path) -> Result<OwnedFd, String> {
    let name = CString::new(path.as_os_str().as_bytes()).map_err(|error| format!("{}: {error}", path.display()))?;
    descriptor(OBJECT_GET, &mut Object { path: name.as_ptr() as u64, ..Object::default() })
        .map_err(|error| format!("{}: {error}", path.display()))
}

/// What the kernel tells about a map or a program goes into `to`.
fn ask<T>(of: &OwnedFd, to: &mut T) -> io::Result<()> {
    let mut asked = Info {
        fd: u32::try_from(of.as_raw_fd()).unwrap_or(0),
        length: u32::try_from(size_of::<T>()).unwrap_or(0),
        to: std::ptr::from_mut(to) as u64,
    };
    bpf(OBJECT_INFO, &mut asked).map(drop)
}

/// The names and numbers of the maps that packets go through now: those of the programs whose links are pinned in this
/// folder and in the folders within it.
pub fn in_use(folder: &Path) -> Result<BTreeSet<(String, u32)>, String> {
    let failed = |error: io::Error| format!("{}: {error}", folder.display());
    let mut found = BTreeSet::new();
    for file in fs::read_dir(folder).map_err(failed)? {
        let file = file.map_err(failed)?;
        if file.file_type().map_err(failed)?.is_dir() {
            found.append(&mut in_use(&file.path())?);
            continue;
        }
        let object = pinned(&file.path())?;
        let told = fs::read_to_string(format!("/proc/self/fdinfo/{}", object.as_raw_fd())).map_err(failed)?;
        let word = |name: &str| told.lines().find_map(|line| line.strip_prefix(name)?.trim().parse::<u32>().ok());
        let (Some(_), Some(id)) = (word("link_id:"), word("prog_id:")) else { continue };
        let program = descriptor(PROGRAM_BY_ID, &mut Number { id, ..Number::default() }).map_err(failed)?;
        let mut numbers = [0_u32; 256];
        let mut about = Program {
            maps: u32::try_from(numbers.len()).unwrap_or(0),
            to: numbers.as_mut_ptr() as u64,
            ..Program::default()
        };
        ask(&program, &mut about).map_err(failed)?;
        for id in numbers.into_iter().take(about.maps as usize) {
            let map = descriptor(MAP_BY_ID, &mut Number { id, ..Number::default() }).map_err(failed)?;
            let mut shape = Shape::default();
            ask(&map, &mut shape).map_err(failed)?;
            let name = shape.name.split(|byte| *byte == 0).next().unwrap_or_default();
            found.insert((String::from_utf8_lossy(name).into_owned(), id));
        }
    }
    Ok(found)
}

impl Pinned {
    pub fn open(path: &Path) -> Result<Self, String> {
        let map = pinned(path)?;
        let mut shape = Shape::default();
        ask(&map, &mut shape).map_err(|error| format!("{}: {error}", path.display()))?;
        Ok(Self { map, key: shape.key as usize, value: shape.value as usize, most: shape.most, id: shape.id })
    }

    fn element(&self, key: u64, value_or_next: u64) -> Element {
        Element { map: u32::try_from(self.map.as_raw_fd()).unwrap_or(0), key, value_or_next, ..Element::default() }
    }

    /// Every entry. One that goes away while this reads is left out.
    pub fn entries(&self) -> io::Result<Vec<(Vec<u8>, Vec<u8>)>> {
        let mut found = Vec::new();
        let mut before: Option<Vec<u8>> = None;
        // A map that others write can send the reader back to its beginning, so the walk has an end of its own.
        for _ in 0..=self.most {
            let key = vec![0; self.key];
            let from = before.as_deref().map_or(0, at);
            match bpf(MAP_NEXT_KEY, &mut self.element(from, at(&key))) {
                Err(error) if error.raw_os_error() == Some(libc::ENOENT) => return Ok(found),
                other => other?,
            };
            let value = vec![0; self.value];
            match bpf(MAP_LOOKUP, &mut self.element(at(&key), at(&value))) {
                Ok(_) => found.push((key.clone(), value)),
                Err(error) if error.raw_os_error() == Some(libc::ENOENT) => {}
                Err(error) => return Err(error),
            }
            before = Some(key);
        }
        Ok(found)
    }

    pub fn put(&self, key: &[u8], value: &[u8]) -> io::Result<()> {
        if key.len() != self.key || value.len() != self.value {
            return Err(io::Error::other(format!(
                "an entry of {} and {} bytes for a map of {} and {}",
                key.len(),
                value.len(),
                self.key,
                self.value
            )));
        }
        bpf(MAP_UPDATE, &mut self.element(at(key), at(value))).map(drop)
    }

    pub fn has(&self, key: &[u8]) -> io::Result<bool> {
        if key.len() != self.key {
            return Err(io::Error::other(format!("a key of {} bytes for a map of {}", key.len(), self.key)));
        }
        let value = vec![0; self.value];
        match bpf(MAP_LOOKUP, &mut self.element(at(key), at(&value))) {
            Ok(_) => Ok(true),
            Err(error) if error.raw_os_error() == Some(libc::ENOENT) => Ok(false),
            Err(error) => Err(error),
        }
    }

    /// Takes away every entry whose key begins like this, and says how many there were.
    pub fn without(&self, begins: &[u8]) -> io::Result<usize> {
        let mut gone = 0;
        for (key, _) in self.entries()?.iter().filter(|(key, _)| key.starts_with(begins)) {
            match bpf(MAP_DELETE, &mut self.element(at(key), 0)) {
                Ok(_) => gone += 1,
                Err(error) if error.raw_os_error() == Some(libc::ENOENT) => {}
                Err(error) => return Err(error),
            }
        }
        Ok(gone)
    }
}

/// Whether an entry of this map still says what it said before. Whoever compares entries of virtax' tables asks here.
///
/// Every change that the cluster agrees on gives each net a later position, also a net that it does not touch, and on a busy
/// server that is several times a second. Such a position alone is no change: no packet program reads it, and virtax writes
/// over an entry from the same position on (`replaces` in virtax/worker/network/src/entries.rs), so an earlier one keeps
/// nothing from being written. A position that went back is a change: virtax writes none over an entry in that way, so
/// something else has happened to this one.
pub(crate) fn still_says(map: &str, before: &[u8], now: &[u8]) -> bool {
    let position = |value: &[u8]| Some(u64::from_ne_bytes(value.get(POSITION)?.try_into().ok()?));
    if map == names::NETS
        && let (Some(earlier), Some(later)) = (position(before), position(now))
        && earlier < later
    {
        let mut now = now.to_vec();
        now[POSITION].copy_from_slice(&earlier.to_ne_bytes());
        return before == now;
    }
    before == now
}

impl Table {
    /// Whether the same map has the same entries at this later moment, each as `still_says` means it.
    pub fn still(&self, now: &Self) -> bool {
        self.map == now.map
            && self.entries.len() == now.entries.len()
            && self
                .entries
                .iter()
                .zip(&now.entries)
                .all(|((key, before), (other, now))| key == other && still_says(&self.map.name, before, now))
    }

    pub fn read(folder: &Path, name: &str) -> Result<Self, String> {
        let path = folder.join(name);
        let map = Pinned::open(&path)?;
        let mut entries = map.entries().map_err(|error| format!("{}: {error}", path.display()))?;
        // The kernel gives them in an order that changes when one is written again.
        entries.sort();
        let Pinned { id, key, value, most, .. } = map;
        Ok(Self { map: Map { name: name.to_owned(), id, key, value, most }, entries })
    }

    /// Whether it is from a map with keys and values of these sizes. One without entries has to fit as well: another
    /// size means another build of virtax, and that has to be known now and not with the first entry.
    fn fits(&self, key: usize, value: usize) -> Result<(), String> {
        let of = &self.map;
        if (of.key, of.value) == (key, value) {
            return Ok(());
        }
        Err(format!("entries of {} and {} bytes for a map of {key} and {value}", of.key, of.value))
    }

    /// Puts every entry into the map of the same name under `folder`.
    pub fn write(&self, folder: &Path) -> Result<(), String> {
        let path = folder.join(&self.map.name);
        let map = Pinned::open(&path)?;
        self.fits(map.key, map.value).map_err(|error| format!("{}: {error}", path.display()))?;
        write(&path, &self.entries)
    }
}

/// Puts these entries into the map that is pinned here.
pub fn write(path: &Path, entries: &[(Vec<u8>, Vec<u8>)]) -> Result<(), String> {
    if entries.is_empty() {
        return Ok(());
    }
    let map = Pinned::open(path)?;
    entries
        .iter()
        .try_for_each(|(key, value)| map.put(key, value))
        .map_err(|error| format!("{}: {error}", path.display()))
}

/// Entries as lines of "key value" in a file that a person can read.
mod hex {
    use std::fmt::Write;

    use serde::{Deserialize, Deserializer, Serialize, Serializer, de::Error};

    type Entries = Vec<(Vec<u8>, Vec<u8>)>;

    fn text(bytes: &[u8]) -> String {
        bytes.iter().fold(String::new(), |mut text, byte| {
            // ignored: to write into a String cannot fail
            let _ = write!(text, "{byte:02x}");
            text
        })
    }

    fn bytes(text: &str) -> Option<Vec<u8>> {
        if !text.is_ascii() || !text.len().is_multiple_of(2) {
            return None;
        }
        (0..text.len()).step_by(2).map(|at| u8::from_str_radix(&text[at..at + 2], 16).ok()).collect()
    }

    pub fn serialize<S: Serializer>(entries: &Entries, to: S) -> Result<S::Ok, S::Error> {
        entries.iter().map(|(key, value)| format!("{} {}", text(key), text(value))).collect::<Vec<_>>().serialize(to)
    }

    pub fn deserialize<'a, D: Deserializer<'a>>(from: D) -> Result<Entries, D::Error> {
        Vec::<String>::deserialize(from)?
            .iter()
            .map(|line| {
                let (key, value) = line.split_once(' ')?;
                Some((bytes(key)?, bytes(value)?))
            })
            .collect::<Option<_>>()
            .ok_or_else(|| D::Error::custom("an entry of a map that is no key and value"))
    }
}

#[cfg(test)]
mod tests {
    use virtax_network_maps::Net;

    use super::*;
    use crate::known::made_up::{a_net, bytes, harmful};

    #[test]
    fn only_a_later_position_of_a_net_is_no_change() {
        let says = |map: &str, before: Net, now: Net| still_says(map, &bytes(before), &bytes(now));
        for (before, now) in [(5, 5), (5, 6), (0, u64::MAX), (255, 256)] {
            assert!(says(names::NETS, a_net(before), a_net(now)), "{before} and {now}");
        }
        for (before, now) in [(6, 5), (u64::MAX, 0), (256, 255)] {
            assert!(!says(names::NETS, a_net(before), a_net(now)), "{before} and {now}");
        }
        for at in [4, 5, 6] {
            for (what, net) in harmful(at) {
                assert!(!says(names::NETS, a_net(5), net) && !says(names::NETS, net, a_net(5)), "{what}, {at}");
            }
        }
        for map in [names::EGRESS, names::HOSTS, names::UNDERLAYS, names::PUBLIC, names::TAPS, names::SCOPED_NETS] {
            assert!(says(map, a_net(5), a_net(5)) && !says(map, a_net(5), a_net(6)), "{map}");
        }
        // Each byte that is not of the position counts, and so does the length.
        let (before, now) = (bytes(a_net(5)), bytes(a_net(6)));
        for at in (0..now.len()).filter(|at| !POSITION.contains(at)) {
            let mut other = now.clone();
            other[at] ^= 1;
            assert!(!still_says(names::NETS, &before, &other), "byte {at}");
        }
        assert!(!still_says(names::NETS, &before, &now[..now.len() - 1]));
        assert!(still_says(names::NETS, &[1, 2], &[1, 2]) && !still_says(names::NETS, &[1, 2], &[1, 3]));
    }

    #[test]
    fn a_table_with_another_entry_is_another_one() {
        let table = |entries: &[(u8, u64)]| Table {
            map: Map { name: names::NETS.into(), id: 7, key: 1, value: 24, most: 9 },
            entries: entries.iter().map(|(key, at)| (vec![*key], bytes(a_net(*at)))).collect(),
        };
        let before = table(&[(1, 5), (2, 5)]);
        assert!(before.still(&table(&[(1, 6), (2, 7)])));
        for other in [&[(1, 6)][..], &[(1, 6), (2, 6), (3, 6)], &[(1, 6), (3, 6)], &[(1, 6), (2, 4)], &[]] {
            assert!(!before.still(&table(other)), "{other:?}");
        }
        let mut other = table(&[(1, 6), (2, 7)]);
        other.map.id = 8;
        assert!(!before.still(&other), "packets go through another map");
    }

    /// Each place that compares entries of virtax' tables has to mean the same by a change. So all of them ask `still_says`,
    /// and a list, a part of one or a table has no `==` but in tests: whoever writes one is told by the compiler. This
    /// counts the places, so that a new one, or one that goes another way, is looked at.
    #[test]
    fn every_place_that_compares_entries_asks_the_same_question() {
        let (mut found, mut parts) = (Vec::new(), 0);
        for file in fs::read_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/src")).expect("the sources") {
            let file = file.expect("a file").path();
            let text = fs::read_to_string(&file).expect("text");
            let (code, _) = text.split_once("#[cfg(test)]\nmod tests {").unwrap_or((text.as_str(), ""));
            let name = file.file_name().expect("a name").to_string_lossy().into_owned();
            let count = |words: &str| {
                code.lines().filter(|line| !line.trim().starts_with("//") && line.contains(words)).count()
            };
            let (asks, position) = (count("still_says(") - count("fn still_says("), count("POSITION"));
            if asks + position > 0 {
                found.push((name.clone(), asks, position));
            }
            let of = [("tables.rs", "Table"), ("last.rs", "End")];
            let of = of.into_iter().chain(["Known", "Node", "Alone", "Look"].map(|part| ("known.rs", part)));
            for (_, part) in of.filter(|(whose, _)| *whose == name) {
                let (before, _) = code.split_once(&format!("\npub struct {part}")).expect(part);
                parts += 1;
                let lines = before.lines().rev().take_while(|line| line.starts_with("#["));
                let bare =
                    lines.filter(|line| !line.starts_with("#[cfg_attr(test, ")).any(|line| line.contains("PartialEq"));
                assert!(!bare, "{part} can be compared without this question");
            }
        }
        found.sort();
        let found: Vec<_> = found.iter().map(|(name, asks, position)| (name.as_str(), *asks, *position)).collect();
        // The memory after a crash: the list first, and the memory first. The memory of this Linux. A table, and with it the
        // list that is written, the looks between two lists and the answer of `raise-net status`.
        let known = [("known.rs", 0, 1), ("last.rs", 2, 0), ("living.rs", 1, 0), ("tables.rs", 1, 3)];
        assert_eq!((found, parts), (known.to_vec(), 6));
    }

    #[test]
    fn an_empty_table_fits_only_a_map_of_its_sizes() {
        let table =
            Table { map: Map { name: "FLOWS".into(), id: 1, key: 16, value: 24, most: 9 }, entries: Vec::new() };
        assert_eq!(table.fits(16, 24), Ok(()));
        assert!(table.fits(16, 32).is_err() && table.fits(12, 24).is_err());
    }

    #[test]
    fn a_table_is_read_as_it_was_written() {
        let table = Table {
            map: Map { name: "VIRTAX_NETS".into(), id: 7, key: 4, value: 2, most: 9 },
            entries: vec![(vec![10, 64, 0, 2], vec![0, 255]), (vec![10, 64, 0, 3], vec![1, 2])],
        };
        let text = serde_json::to_string(&table).expect("a table is text");
        assert!(text.contains("0a400002 00ff"), "{text}");
        assert_eq!(serde_json::from_str::<Table>(&text).expect("the text is a table"), table);
    }

    #[test]
    fn a_damaged_entry_is_refused() {
        let read = |entry: &str| {
            let text = format!(r#"{{"name":"x","id":1,"key":2,"value":1,"most":9,"entries":["{entry}"]}}"#);
            serde_json::from_str::<Table>(&text)
        };
        for entry in ["0a40", "0a4 00", "zz 00", "\u{e9}\u{e9} 00"] {
            assert!(read(entry).is_err(), "{entry} was taken");
        }
        assert!(read("0a40 00").is_ok());
    }
}
