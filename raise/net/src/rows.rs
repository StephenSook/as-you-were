//! Tables whose rows are chains, as the kernel keeps connections and the entries of maps (hlist_nulls).

/// Rows whose chain breaks off at something that cannot be an entry. What came behind it is lost.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Broken {
    /// Their numbers, in order.
    pub rows: Vec<u64>,
    /// Why the first of them breaks off.
    pub why: Option<String>,
}

/// Goes through every chain of a table that may be damaged. `first` has the first link of each row, `entries` is how many
/// entries there can be. `step` looks at the entry behind a link and returns what that one leads to.
pub fn walk(
    first: impl Iterator<Item = u64>,
    mut entries: u64,
    mut step: impl FnMut(u64, u64) -> Result<u64, String>,
) -> Broken {
    /// More entries in one row than the kernel itself lets grow there.
    const CHAIN: usize = 512;
    let mut broken = Broken::default();
    let mut links = Vec::new();
    let mut table = (0_u64..).zip(first);
    for (row, mut next) in table.by_ref() {
        links.clear();
        let ended = (0..CHAIN).find_map(|_| {
            // The end of a chain is no address but the number of its row.
            if next & 1 == 1 {
                return Some(if next >> 1 == row { Ok(()) } else { Err("a chain ends in another row".to_owned()) });
            }
            if links.contains(&next) {
                return Some(Err("a chain leads in a circle".to_owned()));
            }
            links.push(next);
            entries = match entries.checked_sub(1) {
                Some(left) => left,
                None => return Some(Err("the table has more entries than it can have".to_owned())),
            };
            match step(row, next) {
                Ok(then) => next = then,
                Err(error) => return Some(Err(error)),
            }
            None
        });
        if let Err(error) = ended.unwrap_or_else(|| Err(format!("a chain of more than {CHAIN} entries"))) {
            broken.rows.push(row);
            broken.why.get_or_insert(format!("row {row}: {error}"));
        }
        if entries == 0 {
            break;
        }
    }
    // Where there are more entries than there can be, nobody has looked at the rows behind that place.
    broken.rows.extend(table.map(|(row, _)| row));
    broken
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A table of two rows in which the entry behind link `at` leads to `chain[at]`.
    fn walked(first: [u64; 2], chain: &[(u64, u64)], entries: u64) -> (Vec<u64>, Broken) {
        let mut seen = Vec::new();
        let broken = walk(first.into_iter(), entries, |_, link| {
            seen.push(link);
            let next = chain.iter().find(|(at, _)| *at == link);
            next.map(|(_, next)| *next).ok_or_else(|| "nothing there".to_owned())
        });
        (seen, broken)
    }

    #[test]
    fn a_damaged_chain_ends_and_the_next_row_goes_on() {
        assert_eq!(walked([8, 24], &[(8, 16), (16, 1), (24, 3)], 9), (vec![8, 16, 24], Broken::default()));
        for (chain, why) in [
            ([(8, 16), (16, 3), (24, 3)], "row 0: a chain ends in another row"),
            ([(8, 16), (16, 8), (24, 3)], "row 0: a chain leads in a circle"),
            ([(8, 16), (99, 1), (24, 3)], "row 0: nothing there"),
        ] {
            let (seen, broken) = walked([8, 24], &chain, 9);
            assert_eq!((seen, broken.rows, broken.why.as_deref()), (vec![8, 16, 24], vec![0], Some(why)));
        }
    }

    #[test]
    fn there_are_never_more_steps_than_entries() {
        let mut steps = 0;
        let broken = walk([8, 8, 8].into_iter(), 700, |_, link| {
            steps += 1;
            Ok(link + 8)
        });
        assert_eq!((steps, broken.rows), (700, vec![0, 1, 2]), "the last row was not looked at");
    }
}
