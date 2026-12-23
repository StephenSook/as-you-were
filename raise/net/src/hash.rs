//! The hash maps of packet programs, read out of a dead kernel's memory.
//!
//! What the programs keep about each connection is written with every packet, so only the memory of the dead Linux has it
//! as it was at the end.

use serde::{Deserialize, Serialize};

use crate::dead::{Dead, Memory};
use crate::rows::{self, Broken};
use crate::shape::{Shape, Wanted};

/// One of them, asked for while its kernel was alive. Its number is given once in the life of a kernel, so a map of the
/// same name that came before or after is another one.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Map {
    pub name: String,
    pub id: u32,
    pub key: usize,
    pub value: usize,
    pub most: u32,
}

pub const WANTED: Wanted = Wanted {
    module: None,
    variables: &["map_idr"],
    members: &[
        "idr.idr_rt.xa_head",
        "xa_node.shift",
        "xa_node.slots",
        "xa_node.marks",
        "bpf_map.map_type",
        "bpf_map.key_size",
        "bpf_map.value_size",
        "bpf_map.max_entries",
        "bpf_map.id",
        "bpf_map.name",
        "bpf_htab.map",
        "bpf_htab.buckets",
        "bpf_htab.n_buckets",
        "bpf_htab.hashrnd",
        "bucket",
        "bucket.head",
        "htab_elem.hash_node",
        "htab_elem.hash",
        "htab_elem.key",
    ],
};

/// Every entry of a map, each key once: while an entry is changed the new one stands before the old one.
pub fn read<M: Memory>(dead: &Dead<M>, shape: &Shape, map: &Map) -> Result<(Vec<Entry>, Broken), String> {
    /// BPF_MAP_TYPE_HASH and BPF_MAP_TYPE_LRU_HASH. The kinds with a value for each processor are laid out in another way.
    const KINDS: [u32; 2] = [1, 9];
    let at = find(dead, shape, map.id)?;
    let member = |name: &str| Ok::<_, String>(at.wrapping_add(shape.place(&format!("bpf_map.{name}"))? as u64));
    let number = |name: &str| dead.u32(member(name)?);
    let mut name = [0; 15];
    dead.read(member("name")?, &mut name)?;
    let name = name.split(|byte| *byte == 0).next().unwrap_or_default();
    let sizes = [number("key_size")?, number("value_size")?].map(|size| size as usize);
    if name != &map.name.as_bytes()[..map.name.len().min(15)]
        || number("id")? != map.id
        || sizes != [map.key, map.value]
        || number("max_entries")? != map.most
        || !KINDS.contains(&number("map_type")?)
    {
        return Err(format!("map {} of the dead kernel is not {} as it was known", map.id, map.name));
    }
    let table = at.wrapping_sub(shape.place("bpf_htab.map")? as u64);
    let member = |name: &str| Ok::<_, String>(table.wrapping_add(shape.place(&format!("bpf_htab.{name}"))? as u64));
    let rows = dead.u32(member("n_buckets")?)?;
    if !rows.is_power_of_two() || rows != map.most.next_power_of_two() {
        return Err(format!("{} has {rows} rows for {} entries", map.name, map.most));
    }
    let (wide, head) = (shape.place("bucket")?.max(8), shape.place("bucket.head")?);
    let mut buckets = vec![0; rows as usize * wide];
    dead.read(dead.u64(member("buckets")?)?, &mut buckets)?;
    let first = buckets
        .chunks_exact(wide)
        .map(|bucket| bucket.get(head..head + 8).and_then(|link| link.try_into().ok()).map_or(0, u64::from_ne_bytes));

    let seed = dead.u32(member("hashrnd")?)?;
    let [link, hash, key] =
        [shape.place("htab_elem.hash_node")?, shape.place("htab_elem.hash")?, shape.place("htab_elem.key")?];
    let value = key + map.key.next_multiple_of(8);
    let mut element = vec![0; value + map.value];
    let mut seen = std::collections::HashSet::new();
    let mut entries = Vec::new();
    let broken = rows::walk(first, 2 * u64::from(map.most), |row, at| {
        dead.read(at.wrapping_sub(link as u64), &mut element)?;
        let word = |at: usize| element[at..at + 4].try_into().map(u32::from_ne_bytes).unwrap_or(0);
        // The number that the kernel worked out from the key tells whether these bytes are an entry of this row.
        let told = word(hash);
        let name = &element[key..key + map.key];
        if u64::from(told & (rows - 1)) != row || told != mixed(name, seed) {
            return Err(format!("what is at {at:#x} is no entry of {}", map.name));
        }
        if seen.insert(name.to_vec()) {
            entries.push((name.to_vec(), element[value..].to_vec()));
        }
        Ok(u64::from(word(link)) | u64::from(word(link + 4)) << 32)
    });
    Ok((entries, broken))
}

/// A key and its value.
pub type Entry = (Vec<u8>, Vec<u8>);

/// The address of a map (struct bpf_map) in the kernel's list of all maps.
fn find<M: Memory>(dead: &Dead<M>, shape: &Shape, id: u32) -> Result<u64, String> {
    let gone = || format!("the dead kernel has no map {id}");
    let [shift, slots, marks] =
        [shape.place("xa_node.shift")?, shape.place("xa_node.slots")?, shape.place("xa_node.marks")?];
    let wide = (marks.saturating_sub(slots) / 8) as u64;
    if !wide.is_power_of_two() {
        return Err(format!("a list of this kernel has {wide} places in a node"));
    }
    let mut entry = dead.u64(shape.address("map_idr")?.wrapping_add(shape.place("idr.idr_rt.xa_head")? as u64))?;
    let mut above = u32::from(u8::MAX);
    loop {
        // An address that ends in 2 is a node with further places, and any other one is that of a map.
        if entry & 3 != 2 {
            return if entry & 3 == 0 && entry != 0 && above == 0 { Ok(entry) } else { Err(gone()) };
        }
        let node = entry - 2;
        let mut low = [0];
        dead.read(node.wrapping_add(shift as u64), &mut low)?;
        let low = u32::from(low[0]);
        let place = u64::from(id).checked_shr(low).unwrap_or(0);
        // Each node is for fewer bits of the number than the one above it, and the uppermost is for all that are left.
        if low >= above || (above == u32::from(u8::MAX) && place >= wide) {
            return Err(gone());
        }
        above = low;
        entry = dead.u64(node.wrapping_add(slots as u64 + place % wide * 8))?;
    }
}

/// What the kernel works out from a key to find its row (Bob Jenkins' lookup3, for keys of whole words).
fn mixed(key: &[u8], seed: u32) -> u32 {
    let words: Vec<u32> = key.as_chunks::<4>().0.iter().map(|word| u32::from_ne_bytes(*word)).collect();
    let begin = 0xdead_beef_u32.wrapping_add(u32::try_from(key.len()).unwrap_or(0)).wrapping_add(seed);
    let (mut a, mut b, mut c) = (begin, begin, begin);
    let mut rest = words.as_slice();
    while let [one, two, three, more @ ..] = rest {
        if more.is_empty() {
            break;
        }
        (a, b, c) = (a.wrapping_add(*one), b.wrapping_add(*two), c.wrapping_add(*three));
        a = a.wrapping_sub(c) ^ c.rotate_left(4);
        c = c.wrapping_add(b);
        b = b.wrapping_sub(a) ^ a.rotate_left(6);
        a = a.wrapping_add(c);
        c = c.wrapping_sub(b) ^ b.rotate_left(8);
        b = b.wrapping_add(a);
        a = a.wrapping_sub(c) ^ c.rotate_left(16);
        c = c.wrapping_add(b);
        b = b.wrapping_sub(a) ^ a.rotate_left(19);
        a = a.wrapping_add(c);
        c = c.wrapping_sub(b) ^ b.rotate_left(4);
        b = b.wrapping_add(a);
        rest = more;
    }
    if rest.is_empty() {
        return c;
    }
    let word = |at: usize| rest.get(at).copied().unwrap_or(0);
    (a, b, c) = (a.wrapping_add(word(0)), b.wrapping_add(word(1)), c.wrapping_add(word(2)));
    c = (c ^ b).wrapping_sub(b.rotate_left(14));
    a = (a ^ c).wrapping_sub(c.rotate_left(11));
    b = (b ^ a).wrapping_sub(a.rotate_left(25));
    c = (c ^ b).wrapping_sub(b.rotate_left(16));
    a = (a ^ c).wrapping_sub(c.rotate_left(4));
    b = (b ^ a).wrapping_sub(a.rotate_left(14));
    (c ^ b).wrapping_sub(b.rotate_left(24))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::dead::made_up::*;
    use crate::shape::BEGINNING;

    #[test]
    fn a_key_is_mixed_as_the_kernel_does_it() {
        // Worked out by a program made with the kernel's own linux/jhash.h, without a seed and with 0x12345678.
        let key: Vec<u8> = [0x0200_400a_u32, 0x0c5d_a8c0, 0x5000_901f, 6, 7, 8].map(u32::to_ne_bytes).concat();
        for (words, plain, seeded) in [
            (1, 0x9a8d_2d72, 0x53f5_c4a2),
            (2, 0x42a4_47e6, 0x9b2b_02ed),
            (3, 0x491f_9cb2, 0x9229_ab2a),
            (4, 0x853e_69b3, 0x2b90_72a7),
            (5, 0xfda0_8198, 0xf070_9afa),
            (6, 0x1e25_ac83, 0x98fe_1424),
        ] {
            let key = &key[..words * 4];
            assert_eq!([mixed(key, 0), mixed(key, 0x1234_5678)], [plain, seeded], "{words} words");
        }
    }

    const SEED: u32 = 77;
    const ROWS: u64 = 4;
    /// Where the made-up map, its rows and its elements are.
    const MAP: u64 = IN_LARGE + 0x1000;
    const BUCKETS: u64 = IN_LARGE + 0x2000;
    const fn element(number: u64) -> u64 {
        IN_LARGE + 0x3000 + number * 0x40
    }
    const NODE: u64 = IN_LARGE + 0x8000;

    fn known() -> Map {
        Map { name: "A_NAME_LONGER_THAN_15".into(), id: 70, key: 4, value: 3, most: 3 }
    }

    /// A key that belongs into this row, the `number`th of them.
    fn key_in(row: u64, number: usize) -> [u8; 4] {
        let keys = (0_u32..).map(u32::to_ne_bytes);
        keys.filter(|key| u64::from(mixed(key, SEED)) % ROWS == row).nth(number).expect("there is always one more")
    }

    /// A dead kernel with one map, whose elements stand in the order given: row, key, value.
    fn kernel(elements: &[(u64, [u8; 4], [u8; 3])]) -> (Pages, Shape) {
        let pages = pages();
        let at = |address: u64| address - IN_LARGE + LARGE_AT;
        // The list of maps: a node for the upper bits of the number, and in its place 1 one for the lower six.
        pages.write(SMALL_AT + 8, &(NODE + 2).to_ne_bytes());
        pages.write(at(NODE), &[6]);
        pages.write(at(NODE) + 8 + 8, &(NODE + 0x402).to_ne_bytes());
        pages.write(at(NODE) + 0x400, &[0]);
        pages.write(at(NODE) + 0x408 + 6 * 8, &(MAP + 8).to_ne_bytes());
        for (place, number) in [(0, 9), (4, 4), (8, 3), (12, 3), (16, 70)] {
            pages.write(at(MAP) + 8 + place, &u32::to_ne_bytes(number));
        }
        pages.write(at(MAP) + 8 + 20, b"A_NAME_LONGER_T");
        pages.write(at(MAP) + 0x40, &BUCKETS.to_ne_bytes());
        pages.write(at(MAP) + 0x48, &[(ROWS as u32).to_ne_bytes(), SEED.to_ne_bytes()].concat());
        for row in 0..ROWS {
            let mut link = at(BUCKETS) + row * 16;
            for (number, (_, key, value)) in (0..).zip(elements).filter(|(_, (in_row, ..))| *in_row == row) {
                pages.write(link, &element(number).to_ne_bytes());
                link = at(element(number));
                pages.write(link + 16, &mixed(key, SEED).to_ne_bytes());
                pages.write(link + 24, key);
                pages.write(link + 32, value);
            }
            pages.write(link, &(row << 1 | 1).to_ne_bytes());
        }
        let shape = Shape::of(
            "ab",
            &[(BEGINNING, 0xffff_ffff_8100_0000), ("map_idr", SMALL)],
            &[
                ("idr.idr_rt.xa_head", 8),
                ("xa_node.shift", 0),
                ("xa_node.slots", 8),
                ("xa_node.marks", 8 + 64 * 8),
                ("bpf_map.map_type", 0),
                ("bpf_map.key_size", 4),
                ("bpf_map.value_size", 8),
                ("bpf_map.max_entries", 12),
                ("bpf_map.id", 16),
                ("bpf_map.name", 20),
                ("bpf_htab.map", 8),
                ("bpf_htab.buckets", 0x40),
                ("bpf_htab.n_buckets", 0x48),
                ("bpf_htab.hashrnd", 0x4c),
                ("bucket", 16),
                ("bucket.head", 0),
                ("htab_elem.hash_node", 0),
                ("htab_elem.hash", 16),
                ("htab_elem.key", 24),
            ],
        );
        (pages, shape)
    }

    fn read_from(pages: &Pages, shape: &Shape, map: &Map) -> Result<(Vec<Entry>, Broken), String> {
        read(&Dead::new(pages, TOLD, shape).expect("it is the kernel that was asked"), shape, map)
    }

    #[test]
    fn every_entry_is_read_and_the_new_one_of_two_with_one_key_counts() {
        let (one, two, three) = (key_in(0, 0), key_in(0, 1), key_in(3, 0));
        let elements = [(0, one, [1; 3]), (0, two, [2; 3]), (0, one, [9; 3]), (3, three, [3; 3])];
        let (pages, shape) = kernel(&elements);
        let (entries, broken) = read_from(&pages, &shape, &known()).expect("the map is there");
        assert_eq!(broken, Broken::default());
        assert_eq!(entries, [(one, 1), (two, 2), (three, 3)].map(|(key, value)| (key.to_vec(), vec![value; 3])));
    }

    #[test]
    fn a_damaged_entry_ends_its_row_and_no_other() {
        let elements = [(0, key_in(0, 0), [1; 3]), (0, key_in(0, 1), [2; 3]), (3, key_in(3, 0), [3; 3])];
        let place = element(1) - IN_LARGE + LARGE_AT;
        for (what, at, bytes) in [
            ("another key", place + 24, key_in(0, 2).to_vec()),
            ("the number of another row", place + 16, vec![0xff; 4]),
            ("a link to nowhere", element(0) - IN_LARGE + LARGE_AT, vec![0x40; 8]),
        ] {
            let (pages, shape) = kernel(&elements);
            pages.write(at, &bytes);
            let (entries, broken) = read_from(&pages, &shape, &known()).expect("the map is there");
            assert_eq!((entries.len(), broken.rows), (2, 1), "{what}: {broken:?}");
            assert_eq!([entries[0].1[0], entries[1].1[0]], [1, 3], "{what}");
        }
    }

    #[test]
    fn a_map_that_is_not_the_one_that_was_known_is_refused() {
        let (pages, shape) = kernel(&[]);
        assert_eq!(read_from(&pages, &shape, &known()), Ok((Vec::new(), Broken::default())));
        let refused = |map: Map, why: &str| {
            let error = read_from(&pages, &shape, &map).expect_err("it is another map");
            assert!(error.contains(why), "{error}");
        };
        refused(Map { name: "A_NAME".into(), ..known() }, "is not A_NAME as it was known");
        refused(Map { value: 4, ..known() }, "as it was known");
        refused(Map { most: 4, ..known() }, "as it was known");
        // Numbers without a map: in a node that is there, in one that is not, and beyond what the list has room for.
        for id in [71, 6, 70 + 64 * 64, u32::MAX] {
            refused(Map { id, ..known() }, "has no map");
        }
        // The place of map 70 in the list holds another map.
        pages.write(MAP + 8 + 16 - IN_LARGE + LARGE_AT, &71_u32.to_ne_bytes());
        refused(known(), "as it was known");
    }
}
