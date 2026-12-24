//! The pinned maps of virtax' packet programs, read and written as plain bytes.

use std::collections::BTreeSet;
use std::ffi::CString;
use std::fs;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

use serde::{Deserialize, Serialize};

use crate::hash::Map;

/// What a map held at one moment.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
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

impl Table {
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
    use super::*;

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
