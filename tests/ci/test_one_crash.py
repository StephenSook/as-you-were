"""docs/EARLIER-BUILDS.md lets a reader check one crash in four clicks. Each link names a line of a file in a commit, so the line cannot move.
Here each of these lines is read from its commit and has to hold what the page says of it.

The last answer is the last one before the silence, not before the panic: the crashing processor writes its trace first, and until it
stops the others the machine still answers. In this round the panic line was seen at 8,953 ms and the last answer came at 9,116 ms.

It needs the whole history, so it runs in the job papers and not beside the tests of tests/rounds."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
START = "Check the first of these crashes in four clicks: "
LINK = re.compile(r"\[([^]]+)\]\(https://github\.com/StephenSook/as-you-were/blob/([^/)]+)/([^)#]+)#L(\d+)\)")
PANIC = "Kernel panic - not syncing: sysrq triggered crash"


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True)


def file_of(commit, path):
    shown = git("show", f"{commit}:{path}")
    assert shown.returncode == 0, f"{path} is not in {commit}, or this clone is not whole: {shown.stderr.decode()}"
    return shown.stdout.decode("utf-8", "replace").split("\n")


def check(readme):
    lines = [line for line in readme.splitlines() if line.startswith(START)]
    assert len(lines) == 1, "the page has no such line, or more than one"
    found = LINK.findall(lines[0])
    assert len(found) == lines[0].count("](") == 4, "not four links to lines of this repository"
    commits = {commit for _, commit, _, _ in found}
    assert len(commits) == 1 and re.fullmatch("[0-9a-f]{40}", *commits), "not pinned to one whole commit"
    commit = commits.pop()
    assert git("merge-base", "--is-ancestor", commit, "HEAD").returncode == 0, "the commit is not in this history"
    texts = {path: file_of(commit, path) for _, _, path, _ in found}
    panic, last, after, verdict = ((words, path, int(n), texts[path][int(n) - 1]) for words, _, path, n in found)

    assert (panic[0], panic[1]) == ("the panic", "results/rented-4/h-001/console.txt")
    assert panic[3].endswith(PANIC)

    assert last[0] == "the machine's last answer before the silence" and after[0].endswith(", with the same `boot`")
    assert last[1] == after[1] == "results/rented-4/open/h-001/guest.jsonl"
    answers = [json.loads(line) for line in texts[last[1]] if line]
    before, then = json.loads(last[3]), json.loads(after[3])
    assert then["count"] == before["count"] + 1 and then["boot"] == before["boot"]
    # The machine's own clock, in ns. This has to be its longest wait in the round, or it is not the silence of the crash.
    wait = then["clock"] - before["clock"]
    assert wait == max(b["clock"] - a["clock"] for a, b in zip(answers, answers[1:]))
    ms = re.fullmatch(r"its next one ([\d,]+) ms later, with the same `boot`", after[0])
    assert ms and int(ms[1].replace(",", "")) == round(wait / 1e6)

    assert (verdict[0], verdict[1]) == ("the verdict", "results/rented-4/again.txt")
    heads = next(line for line in texts[verdict[1]] if line.startswith("round "))
    named = dict(zip(re.split(r"\s{2,}", heads), re.split(r"\s{2,}", verdict[3])))
    assert [named[head] for head in ("round", "judge.py", "recheck.go", "went on")] == ["h-001", "PASS", "PASS", "yes"]
    assert named["confirmed"] == named["on the disk"] == str(len(answers)) and int(named["silence_ms"]) == round(wait / 1e6)

    # Nobody changes these files afterwards, so today's say the same.
    for _, path, n, line in (panic, last, after, verdict):
        assert (ROOT / path).read_bytes().decode("utf-8", "replace").split("\n")[n - 1] == line, f"{path}:{n} is another line today"


WRONG = [
    ("console.txt#L4)", "console.txt#L3)"), ("guest.jsonl#L318)", "guest.jsonl#L317)"), ("guest.jsonl#L319)", "guest.jsonl#L320)"),
    ("again.txt#L4)", "again.txt#L3)"), ("again.txt#L4)", "again.txt#L5)"), ("1,900 ms later", "1,800 ms later"), ("the panic]", "the end]"),
    ("/blob/f3acbd55", "/blob/main55"), ("/console.txt#L4)", "/console.txt)"), (START, "Check it: ")]


class OneCrash(unittest.TestCase):
    def setUp(self):
        self.page = (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")

    def test_each_link_holds_what_it_names(self):
        check(self.page)

    def test_a_wrong_link_is_found(self):
        line = next(line for line in self.page.splitlines() if line.startswith(START))
        for old, new in WRONG:
            with self.subTest(new):
                self.assertIn(old, line)
                with self.assertRaises(AssertionError):
                    check(self.page.replace(line, line.replace(old, new)))

    def test_two_answers_in_a_row_elsewhere_are_not_the_silence(self):
        with self.assertRaises(AssertionError):
            check(self.page.replace("guest.jsonl#L318)", "guest.jsonl#L400)").replace("guest.jsonl#L319)", "guest.jsonl#L401)"))


class TheBuild(unittest.TestCase):
    """The front page names the build that is handed in by its commit here, and says how far this tree is that build."""

    def test_the_tree_is_the_build_that_the_front_page_names(self):
        page = (ROOT / "README.md").read_text(encoding="utf-8")
        short, whole = re.search(r"^\| \*\*The one that I hand in\*\*, \[`([0-9a-f]{12})`\]\(https://github\.com/StephenSook/as-you-were/commit/([0-9a-f]{40})\) \|", page, re.M).groups()
        self.assertTrue(whole.startswith(short) and git("merge-base", "--is-ancestor", whole, "HEAD").returncode == 0)
        changed = git("diff", "--name-only", whole, "HEAD", "--", "virtax", "raise").stdout.decode().splitlines()
        self.assertIn(f"but for [{len(changed)} files of tests and examples](docs/COMMITS.md#where-this-tree-is-not-the-build-that-i-hand-in).", page)
        self.assertEqual([path for path in changed if not re.match(r"(raise/\w+|virtax/control/bin)/(tests|examples)/", path)], [])
        # Both builds of that table by the ids that the result pages have.
        before = re.search(r"^\| The earlier build, \[`([0-9a-f]{12})`\]", page, re.M)[1]
        pairs = re.search(r"The result pages use lab ids: `([0-9a-f]{12})` = `([0-9a-f]{12})` and `([0-9a-f]{12})` = `([0-9a-f]{12})`, \[the same trees\]", page)
        lab, twin, lab_before, twin_before = pairs.groups()
        self.assertEqual((twin, twin_before), (short, before))
        listed = (ROOT / "docs/COMMITS.md").read_text(encoding="utf-8")
        # That page names each of them, and no other one.
        self.assertEqual(sorted(re.findall(r"^- `((?:virtax|raise)/[^`]+)`: ", listed, re.M)), sorted(changed))
        # And image.sh has each with the sum that it has here.
        sums = dict(line.split()[::-1] for line in (ROOT / "tests/qemu/differs.txt").read_text(encoding="utf-8").splitlines() if not line.startswith("#"))
        self.assertEqual(sums, {path: hashlib.sha256(git("cat-file", "blob", f"HEAD:{path}").stdout).hexdigest() for path in changed})
        for first, public in ((lab, short), (lab_before, before)):
            tree = git("rev-parse", f"{public}^{{tree}}").stdout.decode()[:12]
            self.assertIn(f"| `{first}` | `{public}` | same files, tree `{tree}` |", listed)
        # The front page has a command that shows it, and what the command says.
        asked, says = re.search(r"`git rev-parse ([0-9a-f]+)\^\{tree\}` says `([0-9a-f]{40})`", page).groups()
        self.assertTrue(whole.startswith(asked))
        self.assertEqual(git("rev-parse", f"{asked}^{{tree}}").stdout.decode().strip(), says)


if __name__ == "__main__":
    unittest.main()
