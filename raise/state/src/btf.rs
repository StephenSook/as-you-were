//! The running kernel's own description of its types (BTF), which it shows in /sys/kernel/btf.

use std::collections::HashMap;
use std::ops::Range;

/// Where a member lies in its struct, in bytes. A bit field also has a first bit and a count of bits.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Place {
    pub at: u32,
    pub size: u32,
    pub bit: u8,
    pub bits: u8,
}

const INT: u32 = 1;
const POINTER: u32 = 2;
const ARRAY: u32 = 3;
const STRUCT: u32 = 4;
const UNION: u32 = 5;
const ENUM: u32 = 6;
const TYPEDEF: u32 = 8;
const VOLATILE: u32 = 9;
const CONST: u32 = 10;
const RESTRICT: u32 = 11;
const FUNC: u32 = 12;
const FUNC_PROTO: u32 = 13;
const FLOAT: u32 = 16;
const TYPE_TAG: u32 = 18;
const ENUM64: u32 = 19;

/// The types of the kernel itself, or of a module on top of the kernel's.
pub struct Btf<'a> {
    under: Option<&'a Btf<'a>>,
    data: Vec<u8>,
    strings: Range<usize>,
    /// Where each type of this file starts. Numbers go on from those of the file under it.
    types: Vec<usize>,
    first: u32,
    /// The numbers of this file's types by name, and the constants of its enumerations.
    by_name: HashMap<Vec<u8>, Vec<u32>>,
    constants: HashMap<Vec<u8>, u64>,
}

struct Type {
    name: u32,
    kind: u32,
    count: u32,
    flag: bool,
    /// Its size, or the type it is made from.
    value: u32,
    /// Where what belongs to it starts.
    more: usize,
}

impl<'a> Btf<'a> {
    pub fn read(data: Vec<u8>, under: Option<&'a Btf<'a>>) -> Result<Self, String> {
        let word = |at: usize| -> Result<usize, String> {
            let bytes = data.get(at..at + 4).ok_or("the type information ends too early")?;
            Ok(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]) as usize)
        };
        if data.get(..3) != Some(&[0x9f, 0xeb, 1]) {
            return Err("this is no type information (BTF, version 1)".into());
        }
        let head = word(4)?;
        let (start, length) = (head + word(8)?, word(12)?);
        let strings = head + word(16)?..head + word(16)? + word(20)?;
        if start + length > data.len() || strings.end > data.len() {
            return Err("the type information is cut off".into());
        }
        let mut types = Vec::new();
        let mut at = start;
        while at < start + length {
            types.push(at);
            let info = word(at + 4)?;
            let (kind, count) = ((info >> 24 & 0x1f) as u32, info & 0xffff);
            at += 12
                + match kind {
                    INT | 14 | 17 => 4,
                    ARRAY => 12,
                    STRUCT | UNION | 15 | ENUM64 => 12 * count,
                    ENUM | FUNC_PROTO => 8 * count,
                    POINTER | 7..=FUNC | FLOAT | TYPE_TAG => 0,
                    _ => return Err(format!("the type information has a kind {kind} that is not known here")),
                };
        }
        let first = under.map_or(1, |under| under.first + under.types.len() as u32);
        let (by_name, constants) = (HashMap::new(), HashMap::new());
        let mut file = Self { under, data, strings, types, first, by_name, constants };
        file.sort();
        Ok(file)
    }

    fn sort(&mut self) {
        let (mut by_name, mut constants) = (HashMap::<_, Vec<u32>>::new(), HashMap::new());
        for id in self.first..self.first + self.types.len() as u32 {
            let Some((_, found)) = self.find(id) else { continue };
            if found.name != 0 {
                by_name.entry(self.string(found.name).as_bytes().to_vec()).or_default().push(id);
            }
            let step = match found.kind {
                ENUM => 8,
                ENUM64 => 12,
                _ => continue,
            };
            for at in (0..found.count as usize).map(|at| found.more + step * at) {
                let high = if step == 12 { u64::from(self.word(at + 8)) << 32 } else { 0 };
                let name = self.string(self.word(at)).as_bytes().to_vec();
                constants.entry(name).or_insert(high | u64::from(self.word(at + 4)));
            }
        }
        (self.by_name, self.constants) = (by_name, constants);
    }

    fn word(&self, at: usize) -> u32 {
        self.data.get(at..at + 4).map_or(0, |bytes| u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }

    fn string(&self, at: u32) -> &str {
        let under = self.under.map_or(0, |under| under.strings.len());
        let at = at as usize;
        if let (Some(file), true) = (self.under, at < under) {
            return file.string(at as u32);
        }
        let rest = self.data.get(self.strings.start + at - under..self.strings.end).unwrap_or_default();
        let end = rest.iter().position(|byte| *byte == 0).unwrap_or(rest.len());
        std::str::from_utf8(&rest[..end]).unwrap_or_default()
    }

    /// The type of this number and the file it is in.
    fn find(&self, id: u32) -> Option<(&Btf<'a>, Type)> {
        if id < self.first {
            return self.under?.find(id);
        }
        let at = *self.types.get((id - self.first) as usize)?;
        let info = self.word(at + 4);
        Some((
            self,
            Type {
                name: self.word(at),
                kind: info >> 24 & 0x1f,
                count: info & 0xffff,
                flag: info >> 31 == 1,
                value: self.word(at + 8),
                more: at + 12,
            },
        ))
    }

    /// The type under all names and qualifiers, by its number.
    fn plain(&self, mut id: u32) -> Option<u32> {
        for _ in 0..32 {
            let (_, found) = self.find(id)?;
            match found.kind {
                TYPEDEF | VOLATILE | CONST | RESTRICT | TYPE_TAG => id = found.value,
                _ => return Some(id),
            }
        }
        None
    }

    fn size(&self, id: u32) -> Option<u32> {
        let (file, found) = self.find(self.plain(id)?)?;
        match found.kind {
            POINTER => Some(8),
            ARRAY => self.size(file.word(found.more))?.checked_mul(file.word(found.more + 8)),
            INT | STRUCT | UNION | ENUM | ENUM64 | FLOAT => Some(found.value),
            _ => None,
        }
    }

    /// The types of this file alone with this name and one of these kinds.
    fn named(&self, name: &str, kinds: &[u32]) -> Vec<u32> {
        let ids = self.by_name.get(name.as_bytes()).into_iter().flatten().copied();
        ids.filter(|id| self.find(*id).is_some_and(|(_, found)| kinds.contains(&found.kind))).collect()
    }

    /// The member's place in bits, its own bits when it is a bit field, and its type.
    fn member(&self, id: u32, name: &str) -> Option<(u32, u32, u32)> {
        let (file, found) = self.find(self.plain(id)?)?;
        if !matches!(found.kind, STRUCT | UNION) {
            return None;
        }
        for member in 0..found.count as usize {
            let at = found.more + 12 * member;
            let (called, kind, offset) = (file.word(at), file.word(at + 4), file.word(at + 8));
            let (offset, bits) = if found.flag { (offset & 0xff_ffff, offset >> 24) } else { (offset, 0) };
            let called = file.string(called);
            if called == name {
                return Some((offset, bits, kind));
            }
            // A struct without a name lends its members to the one around it.
            if called.is_empty()
                && let Some((inner, bits, kind)) = self.member(kind, name)
            {
                return Some((offset + inner, bits, kind));
            }
        }
        None
    }

    /// Where `path` lies in the struct it starts with: "kvm_vcpu.arch.cr0", or "kvm_vcpu" for all of it. None when this
    /// file has no such struct. A file may describe a struct more than once, and then all have to say the same.
    pub fn place(&self, path: &str) -> Result<Option<Place>, String> {
        let (name, members) = path.split_once('.').map_or((path, None), |(name, rest)| (name, Some(rest)));
        let mut places = self.named(name, &[STRUCT, UNION]).into_iter().map(|mut id| {
            let (mut at, mut bits) = (0, 0);
            for member in members.into_iter().flat_map(|members| members.split('.')) {
                let (offset, width, kind) =
                    self.member(id, member).ok_or_else(|| format!("{path}: there is no {member}"))?;
                (at, bits, id) = (at + offset, width, kind);
            }
            let size = self.size(id).ok_or_else(|| format!("{path} has no size"))?;
            if bits == 0 && at % 8 != 0 || bits > 57 {
                return Err(format!("{path} lies at bit {at} with {bits} bits"));
            }
            Ok(Place { at: at / 8, size, bit: (at % 8) as u8, bits: bits as u8 })
        });
        let Some(place) = places.next().transpose()? else { return Ok(None) };
        for other in places {
            if other? != place {
                return Err(format!("{path} is described in two ways"));
            }
        }
        Ok(Some(place))
    }

    /// The value of a constant of an enumeration.
    pub fn constant(&self, name: &str) -> Option<u64> {
        self.constants.get(name.as_bytes()).copied()
    }

    /// What a function is handed, by the names of the types: "kvm_vcpu *", "int". None when it is not described.
    pub fn arguments(&self, function: &str) -> Option<Vec<String>> {
        self.handed(*self.named(function, &[FUNC]).first()?, 0)
    }

    /// The same for a tracepoint, which has a type of its own. A function may have the tracepoint's name.
    pub fn traced(&self, event: &str) -> Option<Vec<String>> {
        // The first argument is what was given when the tracepoint was asked for.
        self.handed(*self.named(&format!("btf_trace_{event}"), &[TYPEDEF]).first()?, 1)
    }

    fn handed(&self, id: u32, own: usize) -> Option<Vec<String>> {
        // A module's function can be described in the kernel's file, when a function there is handed the same.
        let (mut file, mut found) = self.find(self.plain(id)?)?;
        while matches!(found.kind, FUNC | POINTER) {
            (file, found) = self.find(found.value)?;
        }
        (found.kind == FUNC_PROTO)
            .then(|| (own..found.count as usize).map(|at| self.called(file.word(found.more + 8 * at + 4))).collect())
    }

    fn called(&self, id: u32) -> String {
        match self.plain(id).and_then(|id| self.find(id)) {
            Some((_, found)) if found.kind == POINTER => format!("{} *", self.called(found.value)),
            Some((file, found)) => file.string(found.name).to_owned(),
            None => String::from("?"),
        }
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;

    /// Writes type information, for tests.
    #[derive(Default)]
    pub struct Writer {
        pub types: Vec<u32>,
        pub strings: Vec<u8>,
        /// Bytes of strings in the file under this one.
        pub under: usize,
    }

    impl Writer {
        pub fn new(under: usize) -> Self {
            Self { types: Vec::new(), strings: if under == 0 { vec![0] } else { Vec::new() }, under }
        }

        fn string(&mut self, text: &str) -> u32 {
            if text.is_empty() {
                return 0;
            }
            let at = self.under + self.strings.len();
            self.strings.extend_from_slice(text.as_bytes());
            self.strings.push(0);
            at as u32
        }

        pub fn put(&mut self, name: &str, kind: u32, flag: bool, value: u32, more: &[(&str, &[u32])]) {
            let name = self.string(name);
            let count = if matches!(kind, STRUCT | UNION | ENUM | ENUM64 | FUNC_PROTO) { more.len() } else { 0 };
            self.types.extend([name, u32::from(flag) << 31 | kind << 24 | count as u32, value]);
            for (name, words) in more {
                if !matches!(kind, INT | ARRAY) {
                    let name = self.string(name);
                    self.types.push(name);
                }
                self.types.extend(*words);
            }
        }

        pub fn bytes(&self) -> Vec<u8> {
            let types = self.types.len() as u32 * 4;
            let mut data = vec![0x9f, 0xeb, 1, 0];
            for word in [24, 0, types, types, self.strings.len() as u32].iter().chain(&self.types) {
                data.extend(word.to_le_bytes());
            }
            data.extend(&self.strings);
            data
        }
    }

    /// 1 int, 2 long, 3 int[6], 4 outer {1 int a; union {long b; int c;}; int d[6]; int low:3, high:5}
    fn kernel() -> Writer {
        let mut file = Writer::new(0);
        file.put("int", INT, false, 4, &[("", &[32])]);
        file.put("long", INT, false, 8, &[("", &[64])]);
        file.put("", ARRAY, false, 0, &[("", &[1, 1, 6])]);
        file.put("", UNION, false, 8, &[("b", &[2, 0]), ("c", &[1, 0])]);
        file.put("wide", TYPEDEF, false, 2, &[]);
        file.put(
            "outer",
            STRUCT,
            true,
            48,
            &[
                ("a", &[1, 0]),
                ("", &[4, 64]),
                ("d", &[3, 128]),
                ("low", &[1, 3 << 24 | 320]),
                ("high", &[1, 5 << 24 | 323]),
                ("e", &[5, 352]),
            ],
        );
        file.put("", ENUM, false, 4, &[("ZERO", &[0]), ("SEVEN", &[7])]);
        file
    }

    fn place(at: u32, size: u32, bit: u8, bits: u8) -> Result<Option<Place>, String> {
        Ok(Some(Place { at, size, bit, bits }))
    }

    #[test]
    fn a_place_is_found_by_name() {
        let kernel = Btf::read(kernel().bytes(), None).expect("it reads");
        assert_eq!(kernel.place("outer"), place(0, 48, 0, 0));
        assert_eq!(kernel.place("outer.a"), place(0, 4, 0, 0));
        assert_eq!(kernel.place("outer.b"), place(8, 8, 0, 0));
        assert_eq!(kernel.place("outer.c"), place(8, 4, 0, 0));
        assert_eq!(kernel.place("outer.d"), place(16, 24, 0, 0));
        assert_eq!(kernel.place("outer.high"), place(40, 4, 3, 5));
        assert_eq!(kernel.place("outer.e"), place(44, 8, 0, 0));
        assert_eq!(kernel.place("inner"), Ok(None));
        assert_eq!(kernel.place("outer.f"), Err("outer.f: there is no f".into()));
        assert_eq!(kernel.place("outer.a.x"), Err("outer.a.x: there is no x".into()));
        assert_eq!((kernel.constant("SEVEN"), kernel.constant("EIGHT")), (Some(7), None));
    }

    #[test]
    fn a_module_goes_on_from_the_kernel() {
        let under = kernel();
        let kernel = Btf::read(under.bytes(), None).expect("the kernel's");
        let mut file = Writer::new(under.strings.len());
        file.put("around", STRUCT, false, 56, &[("first", &[1, 0]), ("outer", &[6, 64])]);
        file.put("", POINTER, false, 8, &[]);
        file.put("", FUNC_PROTO, false, 0, &[("around", &[9]), ("n", &[1])]);
        file.put("take", FUNC, false, 10, &[]);
        file.put("", POINTER, false, 13, &[]);
        file.put("", FUNC_PROTO, false, 0, &[("__data", &[9]), ("around", &[9])]);
        file.put("btf_trace_take", TYPEDEF, false, 12, &[]);
        let module = Btf::read(file.bytes(), Some(&kernel)).expect("the module's");
        assert_eq!(module.place("around.outer.b"), place(16, 8, 0, 0));
        // What only the kernel describes is asked of the kernel.
        assert_eq!(module.place("outer"), Ok(None));
        assert_eq!(module.arguments("take"), Some(vec!["around *".into(), "int".into()]));
        assert_eq!(module.traced("take"), Some(vec!["around *".into()]));
        assert_eq!((module.arguments("other"), module.traced("other")), (None, None));
    }

    #[test]
    fn what_a_module_is_handed_can_be_described_by_the_kernel() {
        let mut under = kernel();
        under.put("", POINTER, false, 6, &[]);
        under.put("", FUNC_PROTO, false, 0, &[("outer", &[8]), ("n", &[2])]);
        let kernel = Btf::read(under.bytes(), None).expect("the kernel's");
        let mut file = Writer::new(under.strings.len());
        file.put("take", FUNC, false, 9, &[]);
        file.put("", POINTER, false, 9, &[]);
        file.put("btf_trace_take", TYPEDEF, false, 11, &[]);
        let module = Btf::read(file.bytes(), Some(&kernel)).expect("the module's");
        assert_eq!(module.arguments("take"), Some(vec!["outer *".into(), "long".into()]));
        assert_eq!(module.traced("take"), Some(vec!["long".into()]));
    }

    #[test]
    fn two_answers_are_none() {
        let mut file = kernel();
        file.put("outer", STRUCT, false, 48, &[("a", &[1, 32])]);
        let kernel = Btf::read(file.bytes(), None).expect("it reads");
        assert_eq!(kernel.place("outer.a"), Err("outer.a is described in two ways".into()));
    }

    #[test]
    fn what_is_cut_off_is_refused() {
        let whole = kernel().bytes();
        for length in 0..whole.len() {
            assert!(Btf::read(whole[..length].to_vec(), None).is_err(), "{length}");
        }
    }
}
