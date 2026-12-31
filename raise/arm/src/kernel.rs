//! Looks into the running kernel: at its own memory, and at how its structures are laid out. Only for reading.

use std::fs::{self, File};
use std::os::unix::fs::FileExt;

use raise_first::counted::{NAMES as COUNTED, Places};
use raise_first::hardware::NAMES as HARDWARE;
use serde::{Deserialize, Serialize};

use crate::pace;

const TYPES: &str = "/sys/kernel/btf/vmlinux";
const MEMORY: &str = "/proc/kcore";
const NAMES: &str = "/proc/kallsyms";
const NOTES: &str = "/sys/kernel/notes";

fn number<const N: usize>(bytes: &[u8], at: usize) -> Option<[u8; N]> {
    bytes.get(at..at.checked_add(N)?)?.try_into().ok()
}

fn word(bytes: &[u8], at: usize) -> Option<usize> {
    number(bytes, at).map(|bytes| u32::from_le_bytes(bytes) as usize)
}

fn long(bytes: &[u8], at: usize) -> Option<u64> {
    number(bytes, at).map(u64::from_le_bytes)
}

/// The kernel's description of its own types (BTF).
pub struct Types {
    raw: Vec<u8>,
}

impl Types {
    pub fn open() -> Result<Types, String> {
        Ok(Types { raw: fs::read(TYPES).map_err(|error| format!("{TYPES}: {error}"))? })
    }

    /// Where a member of a structure starts, in bytes.
    pub fn offset(&self, of: &str, member: &str) -> Result<usize, String> {
        self.find(of, member).ok_or(format!("this kernel's types have no {member} in struct {of}"))
    }

    /// How many bytes a structure has.
    fn size(&self, of: &str) -> Result<usize, String> {
        self.each(of, |raw, at, _| word(raw, at + 8)).ok_or(format!("this kernel's types have no struct {of}"))
    }

    fn find(&self, of: &str, member: &str) -> Option<usize> {
        self.each(of, |raw, at, named| {
            let info = word(raw, at + 4)?;
            let (count, bits) = (info & 0xffff, info >> 31 == 1);
            (0..count).map(|entry| at + 12 + 12 * entry).find_map(|entry| {
                let offset = word(raw, entry + 8)?;
                let offset = if bits { offset & 0xff_ffff } else { offset };
                (named(entry, member)? && offset % 8 == 0).then_some(offset / 8)
            })
        })
    }

    /// Asks the structure of this name, which is given by its place in the types.
    fn each(
        &self,
        of: &str,
        ask: impl Fn(&[u8], usize, &dyn Fn(usize, &str) -> Option<bool>) -> Option<usize>,
    ) -> Option<usize> {
        let raw = self.raw.as_slice();
        if number(raw, 0)? != 0xeb9f_u16.to_le_bytes() {
            return None;
        }
        let head = word(raw, 4)?;
        let mut at = head + word(raw, 8)?;
        let end = at + word(raw, 12)?;
        let names = head + word(raw, 16)?;
        let named = |at: usize, name: &str| {
            let start = names + word(raw, at)?;
            Some(raw.get(start..start + name.len())? == name.as_bytes() && *raw.get(start + name.len())? == 0)
        };
        while at < end {
            let info = word(raw, at + 4)?;
            let count = info & 0xffff;
            let kind = info >> 24 & 0x1f;
            if kind == 4 && named(at, of)? {
                return ask(raw, at, &named);
            }
            at += 12
                + match kind {
                    1 | 14 | 17 => 4,
                    3 => 12,
                    4 | 5 | 15 | 19 => 12 * count,
                    6 | 13 => 8 * count,
                    2 | 7..=12 | 16 | 18 => 0,
                    _ => return None,
                };
        }
        None
    }
}

/// The address of a variable of the kernel.
pub fn address(name: &str) -> Result<u64, String> {
    addresses([name]).map(|[at]| at)
}

/// The same for several of them. To read the kernel's names takes a while, and they are read once.
pub fn addresses<const COUNT: usize>(names: [&str; COUNT]) -> Result<[u64; COUNT], String> {
    let text = fs::read_to_string(NAMES).map_err(|error| format!("{NAMES}: {error}"))?;
    among(&text, names)
}

fn among<const COUNT: usize>(text: &str, names: [&str; COUNT]) -> Result<[u64; COUNT], String> {
    let mut all = [None; COUNT];
    for line in text.lines() {
        let mut words = line.split(' ');
        let (Some(at), Some(_), Some(found)) = (words.next(), words.next(), words.next()) else { continue };
        for (place, _) in all.iter_mut().zip(names).filter(|(place, name)| place.is_none() && found == *name) {
            *place = u64::from_str_radix(at, 16).ok();
        }
        if all.iter().all(Option::is_some) {
            break;
        }
    }
    let mut places = [0; COUNT];
    for ((place, at), name) in places.iter_mut().zip(all).zip(names) {
        *place = match at {
            Some(0) => return Err(format!("{NAMES} hides where {name} is: this needs root")),
            Some(at) => at,
            None => return Err(format!("this kernel has no {name}")),
        };
    }
    Ok(places)
}

/// Where the kernel has what it knows of the second Linux. Neither changes as long as this Linux runs.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Held {
    /// Of the pointer to it.
    pub pointer: u64,
    pub bytes: usize,
}

impl Held {
    pub fn find() -> Result<Held, String> {
        Ok(Held { pointer: address("kexec_crash_image")?, bytes: Types::open()?.size("kimage")? })
    }
}

/// This kernel's build id.
pub fn build() -> Result<String, String> {
    let notes = fs::read(NOTES).map_err(|error| format!("{NOTES}: {error}"))?;
    build_id(&notes).ok_or(format!("{NOTES} names no build of this kernel"))
}

/// Where this kernel will count its processors when it stops them for a crash. What stands there now has to fit to
/// what it is said to be: nothing was asked yet, nobody is missing, and as many run as Linux says elsewhere.
pub fn counted(running: usize) -> Result<Places, String> {
    let build = build()?;
    let mut at = [0; COUNTED.len()];
    for (at, name) in at.iter_mut().zip(COUNTED) {
        *at = address(name)?;
    }
    let memory = Memory::open()?;
    let mut there = [0; COUNTED.len() - 1];
    for (there, at) in there.iter_mut().zip(&at[1..]) {
        *there = word(&memory.at(*at, 4)?, 0).unwrap_or_default();
    }
    if there != [0, 0, running] {
        return Err(format!(
            "{} are {there:?} in this kernel, and [0, 0, {running}] was expected: whether all processors stopped could \
             not be told after a crash",
            COUNTED[1..].join(", ")
        ));
    }
    Ok(Places { build, at })
}

/// Where this kernel will count the processors that end it for a machine check. None has yet.
pub fn hardware() -> Result<Places<{ HARDWARE.len() }>, String> {
    let at = [address(HARDWARE[0])?, address(HARDWARE[1])?];
    match word(&Memory::open()?.at(at[1], 4)?, 0) {
        Some(0) => Ok(Places { build: build()?, at }),
        there => Err(format!("{} is {there:?} in this kernel, and 0 was expected", HARDWARE[1])),
    }
}

/// In hexadecimal digits, as a dead kernel tells it.
fn build_id(mut notes: &[u8]) -> Option<String> {
    const BUILD: usize = 3;
    loop {
        let (name, size, kind) = (word(notes, 0)?, word(notes, 4)?, word(notes, 8)?);
        let at = 12 + name.next_multiple_of(4);
        if kind == BUILD && notes.get(12..12 + name)? == b"GNU\0" {
            return Some(notes.get(at..at + size)?.iter().map(|byte| format!("{byte:02x}")).collect());
        }
        notes = notes.get(at + size.next_multiple_of(4)..)?;
    }
}

struct Part {
    virtual_at: u64,
    physical_at: u64,
    size: u64,
    file_at: u64,
}

/// The running kernel's memory.
pub struct Memory {
    file: File,
    parts: Vec<Part>,
}

impl Memory {
    pub fn open() -> Result<Memory, String> {
        let failed = |error| format!("{MEMORY}: {error}");
        let file = File::open(MEMORY).map_err(failed)?;
        let mut head = [0; 64];
        file.read_exact_at(&mut head, 0).map_err(failed)?;
        let place = |at| long(&head, at).unwrap_or_default();
        let count = usize::from(u16::from_le_bytes([head[56], head[57]]));
        if head[..5] != *b"\x7fELF\x02" || head[54] != 56 || count == 0 {
            return Err(format!("{MEMORY} is not laid out as expected"));
        }
        let mut table = vec![0; 56 * count];
        file.read_exact_at(&mut table, place(32)).map_err(failed)?;
        let parts = table
            .as_chunks::<56>()
            .0
            .iter()
            .filter(|part| part[0] == 1)
            .filter_map(|part| {
                Some(Part {
                    file_at: long(part, 8)?,
                    virtual_at: long(part, 16)?,
                    physical_at: long(part, 24)?,
                    size: long(part, 40)?,
                })
            })
            .collect();
        Ok(Memory { file, parts })
    }

    pub fn at(&self, address: u64, size: usize) -> Result<Vec<u8>, String> {
        self.read(address, size, |part| part.virtual_at)
    }

    pub fn physical(&self, address: u64, size: usize) -> Result<Vec<u8>, String> {
        self.read(address, size, |part| part.physical_at)
    }

    pub fn long(&self, address: u64) -> Result<u64, String> {
        Ok(long(&self.at(address, 8)?, 0).unwrap_or_default())
    }

    fn read(&self, address: u64, size: usize, start: impl Fn(&Part) -> u64) -> Result<Vec<u8>, String> {
        let part = self
            .parts
            .iter()
            .find(|part| {
                address.checked_sub(start(part)).is_some_and(|into| into < part.size && part.size - into >= size as u64)
            })
            .ok_or(format!("{MEMORY} does not show {size} bytes at {address:#x}"))?;
        let mut bytes = vec![0; size];
        let mut at = part.file_at + (address - start(part));
        for piece in bytes.chunks_mut(pace::PIECE) {
            pace::piece(|| self.file.read_exact_at(piece, at))
                .map_err(|error| format!("{MEMORY} at {address:#x}: {error}"))?;
            at += piece.len() as u64;
        }
        Ok(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Two structures: `other { a: at 0 }` and `wanted { a: at 8, bits: at 12.5, b: at 16 }`, an array between them.
    fn types(kind: u32) -> Types {
        let names = b"\0other\0wanted\0a\0b\0bits\0";
        let name = |text: &str| {
            let text = format!("\0{text}\0");
            names.windows(text.len()).position(|part| part == text.as_bytes()).expect("a name") as u32 + 1
        };
        let mut body: Vec<u32> = vec![name("other"), 4 << 24 | 1, 8, name("a"), 0, 0];
        body.extend([0, kind << 24, 0, 1, 1, 4]);
        body.extend([name("wanted"), 1 << 31 | 4 << 24 | 3, 24, name("a"), 0, 64]);
        body.extend([name("bits"), 0, 3 << 24 | 101, name("b"), 0, 128]);
        let size = 4 * body.len() as u32;
        let head = [0x0001_eb9f, 24, 0, size, size, names.len() as u32];
        let mut raw: Vec<u8> = head.into_iter().chain(body).flat_map(u32::to_le_bytes).collect();
        raw.extend(names);
        Types { raw }
    }

    #[test]
    fn members_are_found_by_name() {
        let types = types(3);
        assert_eq!(types.offset("wanted", "a"), Ok(8));
        assert_eq!(types.offset("wanted", "b"), Ok(16));
        assert_eq!(types.offset("other", "a"), Ok(0));
        assert_eq!((types.size("other"), types.size("wanted")), (Ok(8), Ok(24)));
        assert!(types.size("want").is_err());
        for (of, member) in [("wanted", "bits"), ("wanted", "c"), ("want", "a"), ("other", "b")] {
            assert!(types.offset(of, member).expect_err(member).contains(member), "{of}.{member}");
        }
    }

    #[test]
    fn names_are_found_in_one_go() {
        let text = "ffffffff81000000 T _stext\nffffffff82000000 d other [a_module]\nffffffff83000010 D wanted\n\
                    ffffffff84000000 b wanted\n0000000000000000 D hidden\n";
        // The first one counts, and a longer name is another one.
        assert_eq!(among(text, ["wanted", "_stext"]), Ok([0xffff_ffff_8300_0010, 0xffff_ffff_8100_0000]));
        assert!(among(text, ["_stext", "hidden"]).expect_err("hidden").contains("hides where hidden is"));
        assert_eq!(among(text, ["_stext", "want"]), Err("this kernel has no want".into()));
    }

    #[test]
    fn the_build_is_found_behind_other_notes() {
        let note = |name: &[u8], kind: u32, value: &[u8]| {
            let mut all: Vec<u8> =
                [name.len() as u32, value.len() as u32, kind].iter().flat_map(|n| n.to_le_bytes()).collect();
            for part in [name, value] {
                all.extend(part);
                all.resize(all.len().next_multiple_of(4), 0);
            }
            all
        };
        let notes = [note(b"Xen\0", 3, b"abc"), note(b"GNU\0", 1, b"x"), note(b"GNU\0", 3, &[0xab, 0x0c, 1])].concat();
        assert_eq!(build_id(&notes).as_deref(), Some("ab0c01"));
        assert_eq!(build_id(&notes[..20]), None);
        assert_eq!(build_id(&[]), None);
    }

    #[test]
    fn an_unknown_kind_of_type_is_no_answer() {
        assert!(types(30).offset("wanted", "a").is_err());
        assert!(Types { raw: vec![1, 2, 3] }.offset("wanted", "a").is_err());
    }
}
