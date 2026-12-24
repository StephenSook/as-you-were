//! The page in which the machine's program (guest.c) has its numbers, read out of the memory of a machine that stands.

use serde::Serialize;
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::Path;

/// The program works them out, so they are in this page and nowhere else.
const MARK: [u64; 2] = [0xc950_ac8e_a16f_4eda, 0xfbc2_879c_0899_85a3];
const PAGE: usize = 4096;
const MOST: usize = 32;

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Numbers {
    pub me: String,
    pub sent: u64,
    pub got: u64,
    pub lines: u64,
    pub disk: u64,
    pub work: Vec<u64>,
    pub tick: Vec<u64>,
    /// Whether each processor's program had its values in the registers.
    pub holds: Vec<u64>,
}

fn numbers(page: &[u8]) -> Option<Numbers> {
    let word = |at: usize| u64::from_le_bytes(std::array::from_fn(|byte| page[at * 8 + byte]));
    let processors = usize::try_from(word(3)).ok().filter(|count| (1..=MOST).contains(count))?;
    (MARK == [word(0), word(1)]).then(|| Numbers {
        me: format!("{:x}", word(2)),
        sent: word(4),
        got: word(5),
        lines: word(6),
        disk: word(7),
        work: (0..processors).map(|at| word(8 + at)).collect(),
        tick: (0..processors).map(|at| word(8 + MOST + at)).collect(),
        holds: (0..processors).map(|at| word(8 + 2 * MOST + at)).collect(),
    })
}

/// The numbers at the moment the machine stopped. More than one such page would leave open which one counts.
pub fn read(memory: &Path) -> Result<Numbers, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", memory.display());
    let file = File::open(memory).map_err(failed)?;
    let size = file.metadata().map_err(failed)?.len();
    let mut found = Vec::new();
    let mut piece = vec![0; 1 << 20];
    for at in (0..size).step_by(piece.len()) {
        file.read_exact_at(&mut piece, at).map_err(failed)?;
        found.extend(piece.as_chunks::<PAGE>().0.iter().filter_map(|page| numbers(page)));
    }
    match found.pop() {
        Some(only) if found.is_empty() => Ok(only),
        Some(_) => Err(format!("{} pages of the machine look like its numbers", found.len() + 1)),
        None => Err("the machine's numbers are nowhere in its memory".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_page_is_the_programs() {
        let mix = |x: u64| {
            let x = (x ^ x >> 30).wrapping_mul(0xbf58_476d_1ce4_e5b9);
            let x = (x ^ x >> 27).wrapping_mul(0x94d0_49bb_1331_11eb);
            x ^ x >> 31
        };
        let program = include_str!("../guest.c");
        assert!(program.contains("shown->mark[0] = mix(0x6d61726b), shown->mark[1] = mix(0x6e756d62);"));
        assert_eq!(MARK, [mix(0x6d61_726b), mix(0x6e75_6d62)]);
        assert!(program.contains(
            "  u64 mark[2], name, processors;\n  count sent, got, lines, disk;\n  count work[MOST], tick[MOST], holds[MOST];\n"
        ));
        assert!(program.contains(&format!("MOST = {MOST},")));
    }

    #[test]
    fn the_numbers_are_found_once() {
        let folder = std::env::temp_dir().join(format!("numbers-{}", std::process::id()));
        let mut memory = vec![0u8; 2 << 20];
        let put = |memory: &mut [u8], page: usize, at: usize, value: u64| {
            memory[page * PAGE + at * 8..][..8].copy_from_slice(&value.to_le_bytes());
        };
        let words = [MARK[0], MARK[1], 0xab, 2, 1, 2, 3, 4, 5, 6];
        words.iter().zip(0..).for_each(|(value, at)| put(&mut memory, 300, at, *value));
        put(&mut memory, 300, 8 + MOST, 7);
        put(&mut memory, 300, 8 + 2 * MOST + 1, 1);
        std::fs::write(&folder, &memory).expect("a file");
        let (work, tick, holds) = (vec![5, 6], vec![7, 0], vec![0, 1]);
        let right = Numbers { me: "ab".into(), sent: 1, got: 2, lines: 3, disk: 4, work, tick, holds };
        assert_eq!(read(&folder), Ok(right));
        words.iter().zip(0..).for_each(|(value, at)| put(&mut memory, 5, at, *value));
        std::fs::write(&folder, &memory).expect("a file");
        assert!(read(&folder).is_err_and(|why| why.contains("2 pages")));
        std::fs::write(&folder, vec![0u8; 1 << 20]).expect("a file");
        assert!(read(&folder).is_err_and(|why| why.contains("nowhere")));
        std::fs::remove_file(&folder).expect("it goes");
    }
}
