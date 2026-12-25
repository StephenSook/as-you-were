//! Where things lie in this kernel, asked while it is healthy: the addresses of its variables from /proc/kallsyms and
//! the places of the members of its structures from its own type information (BTF).

use std::collections::BTreeMap;
use std::fs;
use std::os::unix::fs::MetadataExt;

use raise_dead::{Dead, Memory, Vmcore};
use serde::{Deserialize, Serialize};

const TYPES: &str = "/sys/kernel/btf";
const SYMBOLS: &str = "/proc/kallsyms";
const NOTES: &str = "/sys/kernel/notes";

/// What a reader of this kernel's memory has to know, once this kernel is dead.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Shape {
    /// The kernel's build id, in hexadecimal digits: everything else here holds for this build alone.
    pub build: String,
    /// How often its clock ticks in a second.
    pub ticks: u64,
    addresses: BTreeMap<String, u64>,
    places: BTreeMap<String, usize>,
    /// Each module that is asked for, and what tells one loading of it from another.
    modules: BTreeMap<String, u64>,
}

/// Names of variables, of members ("structure.member.member") and of structures (for their size), which are in a module.
#[derive(Debug, Clone, Copy)]
pub struct Wanted {
    pub module: Option<&'static str>,
    pub variables: &'static [&'static str],
    pub members: &'static [&'static str],
}

impl Shape {
    pub fn take(wanted: &[Wanted]) -> Result<Self, String> {
        let read = |path: &str| fs::read(path).map_err(|error| format!("{path}: {error}"));
        let build = build_id(&read(NOTES)?).ok_or(format!("{NOTES} has no build id"))?;
        let symbols = String::from_utf8_lossy(&read(SYMBOLS)?).into_owned();
        let kernel = read(&format!("{TYPES}/vmlinux"))?;
        let mut found = Self {
            build,
            ticks: ticks()?,
            addresses: BTreeMap::new(),
            places: BTreeMap::new(),
            modules: BTreeMap::new(),
        };
        // Before the addresses: a module that is loaded again in between is then seen as another one.
        for module in wanted.iter().filter_map(|of| of.module) {
            found.modules.insert(module.to_owned(), loading_of(module)?);
        }
        found.addresses.insert(BEGINNING.to_owned(), address_of(&symbols, BEGINNING, None)?);
        for of in wanted {
            for name in of.variables {
                found.addresses.insert((*name).to_owned(), address_of(&symbols, name, of.module)?);
            }
            let more = of.module.map(|module| read(&format!("{TYPES}/{module}"))).transpose()?;
            let types = Types::read(&kernel, more.as_deref())?;
            for name in of.members {
                found.places.insert((*name).to_owned(), types.place(name)?);
            }
        }
        Ok(found)
    }

    /// Whether everything lies where it did. Only a module can have been taken out and loaded again.
    pub fn stands(&self) -> bool {
        self.modules.iter().all(|(module, loading)| loading_of(module).is_ok_and(|now| now == *loading))
    }

    /// Whether this module was there to be asked for.
    pub fn has(&self, module: &str) -> bool {
        self.modules.contains_key(module)
    }

    pub fn address(&self, name: &str) -> Result<u64, String> {
        self.addresses.get(name).copied().ok_or(format!("the address of {name} was not kept"))
    }

    /// The place of a member in its structure, or the size of a structure.
    pub fn place(&self, name: &str) -> Result<usize, String> {
        self.places.get(name).copied().ok_or(format!("the place of {name} was not kept"))
    }

    /// The kernel that this is about, now that it is dead.
    pub fn dead(&self) -> Result<Dead<Vmcore>, String> {
        Dead::open(&self.build, self.address(BEGINNING)?)
    }

    /// The same kernel in memory that is read in another way. `told` is what it left for readers of its memory.
    pub fn of_kernel<M: Memory>(&self, memory: M, told: &str) -> Result<Dead<M>, String> {
        Dead::new(memory, told, &self.build, self.address(BEGINNING)?)
    }

    #[cfg(test)]
    pub fn of(addresses: &[(&str, u64)], places: &[(&str, usize)]) -> Self {
        Self {
            build: raise_dead::made_up::BUILD.to_owned(),
            ticks: 1000,
            addresses: addresses.iter().map(|(name, at)| ((*name).to_owned(), *at)).collect(),
            places: places.iter().map(|(name, at)| ((*name).to_owned(), *at)).collect(),
            modules: BTreeMap::new(),
        }
    }
}

/// The beginning of the kernel's code. It is moved at every start, so it tells one start from another.
const BEGINNING: &str = "_stext";

/// The number of its folder, which the kernel makes at each loading and does not give twice.
fn loading_of(module: &str) -> Result<u64, String> {
    let folder = format!("/sys/module/{module}");
    fs::metadata(&folder).map(|about| about.ino()).map_err(|error| format!("{folder}: {error}"))
}

fn ticks() -> Result<u64, String> {
    let mut one = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // SAFETY: the kernel writes one timespec, and it lives through the call. This clock moves with each tick.
    match unsafe { libc::clock_getres(libc::CLOCK_MONOTONIC_COARSE, &mut one) } {
        0 if one.tv_sec == 0 && one.tv_nsec > 0 => Ok(1_000_000_000 / u64::try_from(one.tv_nsec).unwrap_or(1)),
        _ => Err("the length of the kernel's tick is not known".to_owned()),
    }
}

fn address_of(symbols: &str, name: &str, module: Option<&str>) -> Result<u64, String> {
    let mut found = symbols.lines().filter_map(|line| {
        let mut words = line.split_whitespace();
        let (address, _, called) = (words.next()?, words.next()?, words.next()?);
        let inside = words.next().map(|text| text.trim_matches(['[', ']']));
        (called == name && inside == module).then(|| u64::from_str_radix(address, 16).ok()).flatten()
    });
    match (found.next(), found.next()) {
        (Some(0), _) => Err("this kernel does not tell its addresses".to_owned()),
        (Some(address), None) => Ok(address),
        (Some(_), Some(_)) => Err(format!("this kernel has {name} twice")),
        (None, _) => Err(format!("this kernel has no {name}")),
    }
}

/// The build id among a kernel's notes.
fn build_id(notes: &[u8]) -> Option<String> {
    let mut at = 0;
    loop {
        let [name, length, kind] = [at, at + 4, at + 8].map(|at| number(notes, at));
        let (name, length) = (name? as usize, length? as usize);
        let value = at + 12 + name.next_multiple_of(4);
        if kind? == 3 && notes.get(at + 12..at + 12 + name)? == b"GNU\0" {
            return Some(notes.get(value..value + length)?.iter().map(|byte| format!("{byte:02x}")).collect());
        }
        at = value + length.next_multiple_of(4);
    }
}

fn number(bytes: &[u8], at: usize) -> Option<u32> {
    Some(u32::from_ne_bytes(bytes.get(at..at + 4)?.try_into().ok()?))
}

/// The types of the kernel, and those of one module, which are numbered on from the kernel's.
struct Types<'a> {
    parts: Vec<Part<'a>>,
}

struct Part<'a> {
    bytes: &'a [u8],
    /// Where each type begins.
    types: Vec<usize>,
    /// Where the names begin and how many bytes they are.
    names: (usize, usize),
}

/// One type: what it is, how many members it has, whether they can be bit fields, and its size or the type it is made of.
#[derive(Clone, Copy)]
struct Type {
    at: usize,
    name: u32,
    kind: u32,
    count: usize,
    bits: bool,
    size_or_type: u32,
}

const ARRAY: u32 = 3;
const STRUCT: u32 = 4;
const UNION: u32 = 5;
/// typedef, volatile, const, restrict and the tag of a type: the same thing under another name.
const SAME: [u32; 5] = [8, 9, 10, 11, 18];

impl<'a> Part<'a> {
    fn read(bytes: &'a [u8]) -> Option<Self> {
        if u16::from_ne_bytes([*bytes.first()?, *bytes.get(1)?]) != 0xeb9f {
            return None;
        }
        let [head, types, length, names, names_length] =
            [4, 8, 12, 16, 20].map(|at| number(bytes, at).map(|number| number as usize));
        let (head, names) = (head?, (head? + names?, names_length?));
        let (mut at, end) = (head + types?, head + types? + length?);
        let mut types = Vec::new();
        while at < end {
            types.push(at);
            let info = number(bytes, at + 4)?;
            let count = (info & 0xffff) as usize;
            at += 12
                + match info >> 24 & 0x1f {
                    1 | 14 | 17 => 4,
                    ARRAY => 12,
                    STRUCT | UNION | 15 | 19 => count * 12,
                    6 | 13 => count * 8,
                    2 | 7..=12 | 16 | 18 => 0,
                    _ => return None,
                };
        }
        Some(Self { bytes, types, names })
    }
}

impl<'a> Types<'a> {
    fn read(kernel: &'a [u8], module: Option<&'a [u8]>) -> Result<Self, String> {
        let parts = [Some(kernel), module].into_iter().flatten().map(Part::read).collect::<Option<_>>();
        Ok(Self { parts: parts.ok_or("this kernel's description of its types cannot be read")? })
    }

    /// Type `number`, counted from 1 through all parts.
    fn get(&self, number_of: u32) -> Option<(usize, Type)> {
        let mut index = (number_of as usize).checked_sub(1)?;
        for (part, of) in self.parts.iter().enumerate() {
            if let Some(at) = of.types.get(index) {
                let [name, info, size_or_type] = [0, 4, 8].map(|more| number(of.bytes, at + more));
                let info = info?;
                let (kind, count) = (info >> 24 & 0x1f, (info & 0xffff) as usize);
                let found =
                    Type { at: *at, name: name?, kind, count, bits: info >> 31 == 1, size_or_type: size_or_type? };
                return Some((part, found));
            }
            index -= of.types.len();
        }
        None
    }

    fn name(&self, at: u32) -> Option<&'a str> {
        let mut at = at as usize;
        for of in &self.parts {
            if at < of.names.1 {
                let text = of.bytes.get(of.names.0 + at..of.names.0 + of.names.1)?;
                return std::str::from_utf8(text.split(|byte| *byte == 0).next()?).ok();
            }
            at -= of.names.1;
        }
        None
    }

    fn structure(&self, name: &str) -> Option<(usize, Type)> {
        let all = self.parts.iter().map(|part| part.types.len()).sum::<usize>();
        (1..=u32::try_from(all).ok()?)
            .filter_map(|number| self.get(number))
            .find(|(_, of)| of.kind == STRUCT && of.count > 0 && self.name(of.name) == Some(name))
    }

    /// The byte at which a member begins, or the size of a structure when no member is named. A member that is a table
    /// stands for the beginning of its first entry.
    fn place(&self, path: &str) -> Result<usize, String> {
        let missing = || format!("this kernel has no {path}");
        let mut words = path.split('.');
        let mut now = words.next().and_then(|name| self.structure(name)).ok_or_else(missing)?;
        let mut place = None;
        for word in words {
            let (at, of) = self.member(now, word).ok_or_else(missing)?;
            place = Some(place.unwrap_or(0) + at);
            now = self.bare(of).unwrap_or(now);
        }
        Ok(place.unwrap_or(now.1.size_or_type as usize))
    }

    /// The type behind other names of it and behind tables of it.
    fn bare(&self, mut number_of: u32) -> Option<(usize, Type)> {
        for _ in 0..32 {
            let (part, of) = self.get(number_of)?;
            number_of = match of.kind {
                kind if SAME.contains(&kind) => of.size_or_type,
                ARRAY => number(self.parts[part].bytes, of.at + 12)?,
                _ => return Some((part, of)),
            };
        }
        None
    }

    /// Where a member begins and its type. Members of a member without a name count as the structure's own.
    fn member(&self, (part, of): (usize, Type), name: &str) -> Option<(usize, u32)> {
        if ![STRUCT, UNION].contains(&of.kind) {
            return None;
        }
        (0..of.count).find_map(|index| {
            let [called, kind, bits] =
                [12, 16, 20].map(|more| number(self.parts[part].bytes, of.at + index * 12 + more));
            // In a structure with bit fields the upper byte is the size of such a field.
            let (kind, bits) = (kind?, if of.bits { bits? & 0x00ff_ffff } else { bits? });
            let at = bits as usize / 8;
            match self.name(called?)? {
                "" => self.member(self.bare(kind)?, name).map(|(more, kind)| (at + more, kind)),
                called => (called == name && bits % 8 == 0).then_some((at, kind)),
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A description of types as a compiler writes it: a head, the types, the names.
    fn described(types: &[&[u32]], names: &str) -> Vec<u8> {
        let types: Vec<u8> = types.concat().iter().flat_map(|word| word.to_ne_bytes()).collect();
        let sizes = [24, 0, types.len(), types.len(), names.len()];
        let mut out = vec![0x9f, 0xeb, 1, 0];
        out.extend(sizes.iter().flat_map(|size| u32::try_from(*size).expect("small").to_ne_bytes()));
        out.extend(types);
        out.extend(names.as_bytes());
        out
    }

    const fn info(kind: u32, count: u32) -> u32 {
        kind << 24 | count
    }

    #[test]
    fn members_are_found_through_tables_other_names_and_nameless_parts() {
        // names: 1 int, 5 one, 9 two, 13 inner, 19 outer, 25 list, 30 same
        let kernel = described(
            &[
                &[1, info(1, 0), 4, 32],                                 // 1: int
                &[13, info(STRUCT, 2), 8, 5, 1, 0, 9, 1, 32],            // 2: inner { one; two }
                &[0, info(ARRAY, 0), 0, 4, 1, 3],                        // 3: same[3]
                &[30, info(8, 0), 2],                                    // 4: same = inner
                &[0, info(UNION, 1), 24, 25, 3, 0],                      // 5: { list }
                &[19, info(STRUCT, 2) | 1 << 31, 32, 5, 1, 0, 0, 5, 64], // 6: outer { one; <5> }
            ],
            "\0int\0one\0two\0inner\0outer\0list\0same\0",
        );
        let types = Types::read(&kernel, None).expect("it can be read");
        assert_eq!(types.place("outer"), Ok(32));
        assert_eq!(types.place("outer.list"), Ok(8));
        assert_eq!(types.place("outer.list.two"), Ok(12));
        assert!(types.place("outer.three").is_err() && types.place("other").is_err());

        // A module's types and names are numbered on from the kernel's: 35 mine.
        let module = described(&[&[36, info(STRUCT, 1), 40, 9, 6, 64]], "\0mine\0");
        let both = Types::read(&kernel, Some(&module)).expect("both can be read");
        assert_eq!(both.place("mine.two.list.two"), Ok(20));
    }

    #[test]
    fn a_variable_is_that_of_its_module() {
        let symbols = "ffffffff81000000 T _stext\nffffffffc0000010 d table\t[one]\nffffffffc0000020 d table\t[two]\n\
                       ffffffffc0000030 d twice\nffffffffc0000040 d twice\n0000000000000000 d hidden\n";
        assert_eq!(address_of(symbols, "_stext", None), Ok(0xffff_ffff_8100_0000));
        assert_eq!(address_of(symbols, "table", Some("two")), Ok(0xffff_ffff_c000_0020));
        for (name, why) in [("table", "no table"), ("twice", "twice"), ("hidden", "does not tell")] {
            assert!(address_of(symbols, name, None).expect_err(name).contains(why));
        }
    }

    #[test]
    fn the_build_id_is_found_among_other_notes() {
        let mut notes = Vec::new();
        for (kind, name, value) in
            [(3_u32, "Xen\0", vec![9_u8; 5]), (1, "GNU\0", vec![8; 4]), (3, "GNU\0", vec![0xab; 20])]
        {
            for word in [4, u32::try_from(value.len()).expect("small"), kind] {
                notes.extend(word.to_ne_bytes());
            }
            notes.extend(name.as_bytes());
            notes.extend(&value);
            notes.resize(notes.len().next_multiple_of(4), 0);
        }
        assert_eq!(build_id(&notes), Some("ab".repeat(20)));
        assert_eq!(build_id(&notes[..36]), None);
    }
}
