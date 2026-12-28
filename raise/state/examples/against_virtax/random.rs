//! The numbers of a round. A run with the same seed gets the same ones.
//!
//! They are those of SplitMix64, written from the public reference by Sebastiano Vigna, which is in the public domain:
//! https://prng.di.unimi.it/splitmix.c

/// How far the state goes on for each number.
const STEP: u64 = 0x9e37_79b9_7f4a_7c15;
/// A number is folded and multiplied twice, and folded once more at the end.
const TURNS: [(u32, u64); 2] = [(30, 0xbf58_476d_1ce4_e5b9), (27, 0x94d0_49bb_1331_11eb)];
const LAST_FOLD: u32 = 31;

/// Lays the upper bits over the lower ones.
fn folded(word: u64, by: u32) -> u64 {
    word ^ word >> by
}

pub struct Draws {
    state: u64,
}

impl Draws {
    pub fn seeded(seed: u64) -> Self {
        Self { state: seed }
    }

    /// The next number, any of 64 bits.
    pub fn draw(&mut self) -> u64 {
        self.state = self.state.wrapping_add(STEP);
        let turned = TURNS.iter().fold(self.state, |word, &(by, factor)| folded(word, by).wrapping_mul(factor));
        folded(turned, LAST_FOLD)
    }

    /// One of the numbers from 0 up to the one before `end`.
    pub fn under(&mut self, end: u64) -> u64 {
        self.draw() % end
    }

    pub fn fill(&mut self, bytes: &mut [u8]) {
        for part in bytes.chunks_mut(size_of::<u64>()) {
            part.copy_from_slice(&self.draw().to_le_bytes()[..part.len()]);
        }
    }

    /// An address as a processor takes it: the upper bits are those of the last one it uses.
    pub fn address(&mut self) -> u64 {
        ((self.draw() << 16) as i64 >> 16) as u64
    }
}

#[cfg(test)]
mod tests {
    use super::Draws;

    /// What this file gave before it was written anew. A run that is played again with its seed has to get the same.
    const RECORDED: &str = include_str!("../../tests/random.txt");

    #[test]
    fn a_seed_gives_the_numbers_that_it_always_gave() {
        let mut seeds = Vec::new();
        for part in RECORDED.split("\nseed ").skip(1) {
            let mut words = part.split_whitespace().map(|word| u64::from_str_radix(word, 16).expect("a number"));
            let seed = words.next().expect("a seed");
            let numbers: Vec<u64> = words.collect();
            assert_eq!(numbers.len(), 1000);
            let mut random = Draws::seeded(seed);
            for (at, number) in numbers.into_iter().enumerate() {
                assert_eq!(random.draw(), number, "number {at} of seed {seed}");
            }
            seeds.push(seed);
        }
        assert_eq!(seeds, [0, 1, u64::MAX]);
    }

    #[test]
    fn what_is_made_of_the_numbers_stays_the_same() {
        let mut random = Draws::seeded(7);
        let mut bytes = [0; 13];
        random.fill(&mut bytes);
        assert_eq!(bytes, [215, 13, 50, 89, 228, 225, 203, 99, 28, 102, 60, 244, 215]);
        assert_eq!((random.under(224), random.under(3)), (98, 0));
        let addresses = [random.address(), random.address(), random.address()];
        assert_eq!(addresses, [0x3b66_6a1e_21da, 0xffff_be86_cbbe_aa11, 0xffff_c4a1_33c2_d0f6]);
    }
}
