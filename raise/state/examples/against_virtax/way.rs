/// How many ticks a timer needs at least to show these counts one after the other. It counts down to 0 and goes on from
/// `round`.
pub fn way(round: u64, counts: [u64; 3]) -> Option<u64> {
    let down = |from: u64, to: u64| if to <= from { from - to } else { from + round - to };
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
    }
}
