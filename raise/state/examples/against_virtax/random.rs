//! The numbers of a round, each run with the same seed the same.

pub struct Random(pub u64);

impl Random {
    pub fn next(&mut self) -> u64 {
        // SplitMix64.
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut mixed = self.0;
        mixed = (mixed ^ (mixed >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        mixed = (mixed ^ (mixed >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        mixed ^ (mixed >> 31)
    }

    pub fn below(&mut self, most: u64) -> u64 {
        self.next() % most
    }

    pub fn fill(&mut self, bytes: &mut [u8]) {
        for chunk in bytes.chunks_mut(8) {
            let next = self.next().to_le_bytes();
            chunk.copy_from_slice(&next[..chunk.len()]);
        }
    }

    /// An address as a processor takes it: the upper bits are those of the last one it uses.
    pub fn address(&mut self) -> u64 {
        ((self.next() << 16) as i64 >> 16) as u64
    }
}

#[cfg(test)]
mod tests {
    use super::Random;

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
            let mut random = Random(seed);
            for (at, number) in numbers.into_iter().enumerate() {
                assert_eq!(random.next(), number, "number {at} of seed {seed}");
            }
            seeds.push(seed);
        }
        assert_eq!(seeds, [0, 1, u64::MAX]);
    }

    #[test]
    fn what_is_made_of_the_numbers_stays_the_same() {
        let mut random = Random(7);
        let mut bytes = [0; 13];
        random.fill(&mut bytes);
        assert_eq!(bytes, [215, 13, 50, 89, 228, 225, 203, 99, 28, 102, 60, 244, 215]);
        assert_eq!((random.below(224), random.below(3)), (98, 0));
        let addresses = [random.address(), random.address(), random.address()];
        assert_eq!(addresses, [0x3b66_6a1e_21da, 0xffff_be86_cbbe_aa11, 0xffff_c4a1_33c2_d0f6]);
    }
}
