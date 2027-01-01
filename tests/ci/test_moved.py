"""moved.py finds a line of the old front page that is gone, and a word in moved.txt that is not so any more."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import moved  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class Moved(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "tests/ci").mkdir(parents=True)
        (self.root / "docs").mkdir()
        for name in ("README.md", "tests/ci/front-page-before.txt", "tests/ci/moved.txt"):
            shutil.copy(ROOT / name, self.root / name)
        for page in (ROOT / "docs").glob("*.md"):
            shutil.copy(page, self.root / "docs")

    def change(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, f"{name}: {old}")
        path.write_text(text.replace(old, new), encoding="utf-8")

    def faults(self):
        return moved.look(self.root)[3]

    def test_nothing_is_gone_today(self):
        lines, found, told, faults = moved.look(ROOT)
        self.assertEqual(faults, [])
        self.assertEqual(lines, found + told)
        self.assertTrue(lines > 200 and found >= 5 * told, (lines, found, told))

    def test_a_link_from_another_folder_and_a_remark_make_no_other_line(self):
        self.assertEqual(moved.plain("## A [word](docs/X.md#a) <!-- fact: b -->"), moved.plain("A [word](../X.md)"))
        self.assertNotEqual(moved.plain("3 of 3"), moved.plain("3 of 4"))

    def test_a_line_that_is_gone_is_seen(self):
        self.change("docs/MORE-TESTS.md", "Across those runs 32 of 32 machines resumed.", "")
        fault, = self.faults()
        self.assertRegex(fault, r"^line \d+ of the old front page stands nowhere: I crashed the \*\*rented server\*\* four times")

    def test_one_other_number_is_seen(self):
        self.change("docs/EARLIER-BUILDS.md", "[10 of 10](../results/rented-4/README.md#the-old-connections)", "[9 of 10](../results/rented-4/README.md#the-old-connections)")
        self.assertEqual(len(self.faults()), 1)

    def test_a_changed_line_whose_new_words_go_is_seen(self):
        self.change("docs/LIMITS.md", "Eleven releases came after v0.1.19", "Some releases came after v0.1.19")
        self.assertRegex(" ".join(self.faults()), r"^moved\.txt: line \d+: docs/LIMITS\.md does not say: Eleven releases")

    def test_the_list_cannot_name_a_line_that_stands_or_give_no_reason(self):
        with (self.root / "tests/ci/moved.txt").open("a", encoding="utf-8") as out:
            out.write("1\tREADME.md\tAs You Were\tno\nonly words\n")
        first, second, third = self.faults()
        self.assertEqual(first, "moved.txt: line 1 of the old page is not gone")
        self.assertEqual(second, "moved.txt: line 1 has no reason of three words or more")
        self.assertRegex(third, "^moved.txt: not a number, a page, words and a reason")


if __name__ == "__main__":
    unittest.main()
