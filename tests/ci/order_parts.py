#!/usr/bin/env python3
"""order_parts.py <file>: changes a copy of virtax's cluster/examples/order.rs, so that computers can share the work of its longest test.

That test runs eight seeds and then judges what all of them found together, so it cannot be cut into two tests. Here the runs of the seeds become
a test of their own, which writes down what they found, and virtax's test reads that in the place where it ran them. Nothing else of the file
changes, and no tree ever has this change: order.sh makes it on a computer of GitHub, just before it builds.
Prints the name of that test, and then its seeds. Ends with 1 when the file is not as this knows it."""
from pathlib import Path
import re
import sys

ADDED = r'''
/// Added by tests/ci/order_parts.py: the seeds, the rules and the steps of the test whose work is shared out.
#[cfg(test)]
const SHARED: (&[u64], &[u32], usize) = (@SEEDS@, @RULES@, @STEPS@);

#[cfg(test)]
fn found_by(folder: &std::path::Path, seed: u64) -> std::path::PathBuf {
    folder.join(format!("seed-{seed}.txt"))
}

/// What one seed finds, to a file of its own: seven lines for each entry, and a last line that says how many entries there are.
#[cfg(test)]
fn write_down(folder: &std::path::Path, seed: u64, found: &Tally) {
    let mut text = String::new();
    for ((kind, list, how), (tried, told, state, first)) in found {
        let first = first.as_ref().map_or(String::new(), |first| format!("first {first}"));
        assert!(!kind.contains('\n') && !first.contains('\n'), "a name with two lines");
        text += &format!("{kind}\n{list}\n{how:?}\n{tried}\n{told}\n{state}\n{first}\n");
    }
    text += &format!("{} entries\n", found.len());
    std::fs::write(found_by(folder, seed), text).expect("a file for a seed");
}

/// What `tallied` gives for the same words, from what each seed wrote down.
#[cfg(test)]
fn put_together(folder: &std::path::Path, seeds: &[u64]) -> Tally {
    let names: Vec<&'static str> = lists().into_iter().chain(["(maps)"]).collect();
    let mut all = Tally::new();
    for seed in seeds {
        let file = found_by(folder, *seed);
        let text = std::fs::read_to_string(&file).unwrap_or_else(|why| panic!("seed {seed}: {why}"));
        let lines: Vec<&str> = text.lines().collect();
        let (last, rows) = lines.split_last().expect("a last line");
        assert_eq!(*last, format!("{} entries", rows.len() / 7), "seed {seed}");
        for row in rows.chunks(7) {
            let [kind, list, how, tried, told, state, first] = row else {
                panic!("seed {seed}: an entry that breaks off")
            };
            let number = |text: &str| text.parse::<usize>().expect("a number");
            let (tried, told, state) = (number(tried), number(told), number(state));
            let first = first.strip_prefix("first ").map(str::to_owned);
            let list = names.iter().find(|name| *name == list).expect("a list of this program");
            let how = [How::Reversed, How::Shuffled, How::MapsAnew].into_iter().find(|one| format!("{one:?}") == *how).expect("a way of this program");
            let entry = all.entry(((*kind).to_owned(), *list, how)).or_default();
            entry.0 += tried;
            entry.1 += told;
            entry.2 += state;
            if entry.3.is_none() {
                entry.3 = first;
            }
        }
    }
    all
}

#[cfg(test)]
fn shared_folder() -> std::path::PathBuf {
    std::env::var_os("AYW_ORDER_DIR").expect("AYW_ORDER_DIR").into()
}

#[cfg(test)]
mod shares {
    #[test]
    fn a_share_of_the_seeds() {
        let share = std::env::var("AYW_ORDER_SHARE").expect("AYW_ORDER_SHARE");
        let (n, of) = share.split_once(" of ").expect("two numbers");
        let (n, of): (usize, usize) = (n.parse().expect("a number"), of.parse().expect("a number"));
        let (seeds, rules, steps) = super::SHARED;
        let folder = super::shared_folder();
        std::thread::scope(|scope| {
            for seed in seeds.iter().skip(n - 1).step_by(of) {
                let folder = &folder;
                scope.spawn(move || super::write_down(folder, *seed, &super::tallied(&[*seed], rules, steps)));
            }
        });
    }

    /// The same sums as in `tallied`: numbers are added, and the first change is that of the first seed that has one.
    #[test]
    fn what_seeds_wrote_down_is_put_together() {
        let folder = super::shared_folder().join("small");
        std::fs::create_dir_all(&folder).expect("a folder");
        let list = super::lists()[0];
        let both = |kind: &str| (kind.to_owned(), list, super::How::Shuffled);
        let one = super::Tally::from([(both("a"), (1, 2, 3, None)), (both("b b"), (4, 0, 0, Some("seed 1, change 9".to_owned())))]);
        let two = super::Tally::from([
            (both("a"), (10, 20, 30, Some("seed 2, change 0".to_owned()))),
            (both("b b"), (40, 0, 0, Some("seed 2, change 1".to_owned()))),
            ((String::new(), "(maps)", super::How::MapsAnew), (5, 6, 7, None)),
        ]);
        super::write_down(&folder, 1, &one);
        super::write_down(&folder, 2, &two);
        let whole = super::Tally::from([
            (both("a"), (11, 22, 33, Some("seed 2, change 0".to_owned()))),
            (both("b b"), (44, 0, 0, Some("seed 1, change 9".to_owned()))),
            ((String::new(), "(maps)", super::How::MapsAnew), (5, 6, 7, None)),
        ]);
        assert_eq!(super::put_together(&folder, &[1, 2]), whole);
    }
}

'''


def share(text):
    calls = [c for c in re.finditer(r"super::tallied\((&\[[0-9, ]+\]), (&\[[0-9, ]+\]), (\d+)\)", text) if "," in c[1]]
    tests = "#[cfg(test)]\nmod tests {\n"
    if len(calls) != 1 or text.count(tests) != 1 or "put_together" in text:
        sys.exit("order_parts: the test with several seeds is not as this script knows it, so its work cannot be shared out")
    call = calls[0]
    name = re.findall(r"\bfn (\w+)\(\) \{\n", text[:call.start()])[-1]
    text = text[:call.start()] + "super::put_together(&super::shared_folder(), super::SHARED.0)" + text[call.end():]
    added = ADDED.replace("@SEEDS@", call[1]).replace("@RULES@", call[2]).replace("@STEPS@", call[3])
    return text.replace(tests, added.lstrip("\n") + tests), [f"tests::{name}", *re.findall(r"\d+", call[1])]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    file = Path(sys.argv[1])
    changed, words = share(file.read_text(encoding="utf-8"))
    file.write_text(changed, encoding="utf-8", newline="\n")
    print(*words)
