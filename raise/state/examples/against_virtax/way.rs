/// How many ticks a timer needs at least to show these counts one after the other. It counts down to 0 and goes on from
/// `round`. One that has run out stands at 0 until KVM starts it again. That can take a while, and KVM counts the new round
/// from the moment at which the old one ended: so from 0 to any other count it may take no time at all.
pub fn way(round: u64, counts: [u64; 3]) -> Option<u64> {
    let down = |from: u64, to: u64| match from {
        _ if to <= from => from - to,
        0 => 0,
        _ => from + round - to,
    };
    let [first, ours, second] = counts;
    counts.iter().all(|&count| count <= round).then(|| down(first, ours) + down(ours, second))
}

#[cfg(test)]
mod tests {
    use super::way;

    #[test]
    fn the_way_of_a_timer() {
        assert_eq!(way(200, [150, 120, 90]), Some(60));
        // It started again before ours was read, after it, and both.
        assert_eq!(way(200, [20, 190, 150]), Some(70));
        assert_eq!(way(200, [20, 5, 150]), Some(70));
        assert_eq!(way(200_000, [12_581, 117_084, 154_312]), Some(258_269));
        // Ours one tick above virtax's first: that takes a whole round.
        assert_eq!(way(200, [120, 121, 90]), Some(230));
        assert_eq!(way(200, [120, 201, 90]), None);
        // It had run out, and KVM started it again only after virtax's first look: seen on Linux 7.0.0-44, with 442 us between
        // the end of the old round and virtax's second look, and less than that between the two looks.
        assert_eq!(way(1_648_207, [0, 1_273_246, 1_205_849]), Some(67_397));
        // The same between ours and virtax's second one.
        assert_eq!(way(200, [20, 0, 150]), Some(20));
    }
}
