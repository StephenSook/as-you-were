"""What ran.py reads in a log, and that ran.txt, docs/TESTS.md and the sources say the same of virtax's own tests."""
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ran  # noqa: E402
import theirs  # noqa: E402

ROOT, STAMP = theirs.ROOT, '2026-12-26T01:05:20.3528753Z '
LOG = """suite rest-1: virtax-cli all virtax all
     Running unittests src/main.rs (target/debug/build/virtax-cli/6a6c/out/vx-6a6c)
test names::one ... ok
test names::panics - should panic ... ok
test names::by_hand ... ignored, a measurement
test names::broken ... FAILED
     Running tests/two.rs (target/debug/build/virtax/77/out/two-77)
test talks ... test one ... ok
"""


def counts(page):
    """What docs/TESTS.md says: how many ran, of how many, and the parts of the others."""
    said = re.search(r"jobs ran ([\d,]+) of the ([\d,]+) on my build, and none failed\. "
                     r"\[The other ([\d,]+)\]\(\.\./tests/ci/ran\.txt\) did not run there: virtax itself marks ([\d,]+) as ignored, .*?"
                     r"([\d,]+) were not in that build, .*? I left out ([\d,]+) ", page)
    return said and [int(n.replace(',', '')) for n in said.groups()]


class Ran(unittest.TestCase):
    def test_a_pass_belongs_to_its_package_and_only_a_pass_counts(self):
        found = ran.passes(''.join(STAMP + line + '\n' for line in LOG.splitlines()))
        self.assertEqual(found, {'virtax-cli': Counter(one=1, panics=1), 'virtax': Counter(one=1)})

    def test_the_list_is_of_virtax_s_tests_and_the_page_of_the_tests_has_its_numbers(self):
        head, *lines = (ROOT / 'tests/ci/ran.txt').read_text(encoding='utf-8').splitlines()
        rows = [line.split('\t') for line in lines]
        page = (ROOT / 'docs/VIRTAX-IMPORT.md').read_text(encoding='utf-8')
        every = theirs.every(ROOT, re.search(r'^Import commit: `([0-9a-f]{40})`', page, re.M)[1])
        known = Counter((path, test) for (_, test), copies in every.items() for path, _ in copies)
        marked = {(path, test) for (_, test), copies in every.items() for path, text in copies if ran.IGNORED.search(text)}
        self.assertEqual(Counter((path, test) for _, path, test in rows) - known, Counter())
        self.assertEqual({tuple(row[1:]) for row in rows if row[0] == 'ignored'} - marked, set())
        total, why = sum(known.values()), Counter(row[0] for row in rows)
        numbers = [total - len(rows), total, len(rows), why['ignored'], why['not built'], why['left out']]
        self.assertEqual(len(rows), sum(numbers[3:]))
        self.assertTrue(head.startswith(f'{numbers[0]} of {total} passed in 25 logs. {len(rows)} did not run: '))
        told = (ROOT / 'docs/TESTS.md').read_text(encoding='utf-8')
        self.assertEqual(counts(told), numbers)
        self.assertNotEqual(counts(told.replace(f'{numbers[0]:,} of the', f'{numbers[0] + 1:,} of the')), numbers)


if __name__ == '__main__':
    unittest.main()
