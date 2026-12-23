//! Looks into the running kernel: at its own memory, and at how its structures are laid out. Only for reading.

use std::fs::{self, File};
use std::os::unix::fs::FileExt;

const TYPES: &str = "/sys/kernel/btf/vmlinux";
const MEMORY: &str = "/proc/kcore";
const NAMES: &str = "/proc/kallsyms";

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

    fn find(&self, of: &str, member: &str) -> Option<usize> {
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
            let (kind, bits) = (info >> 24 & 0x1f, info >> 31 == 1);
            let body = at + 12;
            if kind == 4 && named(at, of)? {
                return (0..count).map(|entry| body + 12 * entry).find_map(|entry| {
                    let offset = word(raw, entry + 8)?;
                    let offset = if bits { offset & 0xff_ffff } else { offset };
                    (named(entry, member)? && offset % 8 == 0).then_some(offset / 8)
                });
            }
            at = body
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
    let text = fs::read_to_string(NAMES).map_err(|error| format!("{NAMES}: {error}"))?;
    let found = text.lines().find_map(|line| {
        let mut words = line.split(' ');
        let (at, _, found) = (words.next()?, words.next()?, words.next()?);
        (found == name).then(|| u64::from_str_radix(at, 16).ok())?
    });
    match found {
        Some(0) => Err(format!("{NAMES} hides where {name} is: this needs root")),
        Some(at) => Ok(at),
        None => Err(format!("this kernel has no {name}")),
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
        self.file
            .read_exact_at(&mut bytes, part.file_at + (address - start(part)))
            .map_err(|error| format!("{MEMORY} at {address:#x}: {error}"))?;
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
        for (of, member) in [("wanted", "bits"), ("wanted", "c"), ("want", "a"), ("other", "b")] {
            assert!(types.offset(of, member).expect_err(member).contains(member), "{of}.{member}");
        }
    }

    #[test]
    fn an_unknown_kind_of_type_is_no_answer() {
        assert!(types(30).offset("wanted", "a").is_err());
        assert!(Types { raw: vec![1, 2, 3] }.offset("wanted", "a").is_err());
    }
}
