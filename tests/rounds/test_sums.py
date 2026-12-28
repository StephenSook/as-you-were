"""Each SHA256SUMS below results/ fits what lies beside it, as `sha256sum -c` says it. Whoever changes a page of such a folder gives
the list the new sum of that page, and then writes results/facts.json again (tests/facts.py): some facts keep one sum over a whole
folder. The sum of a raw file never changes: then the file is what is wrong."""
import os
from pathlib import Path
import subprocess

RESULTS = Path(__file__).resolve().parents[2] / "results"
LISTS, FILES = 180, 6600  # so many there were when this was written: with fewer this reading of the folders is wrong
# A file that a list names and that is not here. The page of the folder has to say so.
NOT_HERE = {("worker-restarts/crash", "./console.txt"), ("worker-restarts/crash-after", "./console.txt")}


# Consoles in which one word is taken out: the name of an application in Ubuntu's own list of AppArmor profiles. Their lists keep the
# sum of the file as it was recorded, and the page of the folder says what was taken out.
CHANGED = {(f"again/iommu/{turn}", f"./{one}/console.txt") for turn, ones in {
    "26-1120": ("again-1", "again-2", "twice-1", "twice-2"), "26-1310": ("again-1", "twice-1"), "26-1647": ("again-1", "twice-1"),
    "26-2110": ("again-1", "twice-1"), "27-0453": ("again-1", "twice-1")}.items() for one in ones}


def faults(results, not_here=frozenset(), changed=frozenset()):
    """What does not fit, one line each, and how many files were looked at. A file of `changed` has to be here and must not fit."""
    said, looked, missing, other = [], 0, set(), set()
    for path in sorted(results.rglob("SHA256SUMS")):
        folder = path.parent.relative_to(results).as_posix()
        run = subprocess.run(["sha256sum", "-c", "--strict", path.name], cwd=path.parent, capture_output=True, text=True, encoding="utf-8",
                             env=dict(os.environ, LC_ALL="C"))
        wrong = 0
        for name, _, word in (line.rpartition(": ") for line in run.stdout.splitlines()):
            looked += 1
            if word == "OK":
                continue
            wrong += 1
            if word == "FAILED open or read" and (folder, name) in not_here:
                missing.add((folder, name))
            elif word == "FAILED" and (folder, name) in changed:
                other.add((folder, name))
            else:
                said.append(f"{folder}: {name}: {word}")
        # An empty list, or a line that is no sum: sha256sum says so only here.
        if run.returncode and not wrong:
            said.append(f"{folder}: {run.stderr.strip()}")
    return said + [f"{folder}: {name} is here, or its list does not name it" for folder, name in sorted(not_here - missing)] + [
        f"{folder}: {name} fits, or its list does not name it" for folder, name in sorted(changed - other)], looked


def test_every_list_fits_its_folder():
    lists = len(list(RESULTS.rglob("SHA256SUMS")))
    said, looked = faults(RESULTS, NOT_HERE, CHANGED)
    assert said == [], "\n".join(said)
    assert lists >= LISTS and looked >= FILES


def test_what_is_not_here_is_said_on_the_page():
    page = " ".join((RESULTS / "worker-restarts/README.md").read_text(encoding="utf-8").split())
    assert "`console.txt` of both crashes is not here" in page and len(NOT_HERE) == 2


def test_the_page_says_what_was_taken_out_of_these_consoles():
    page = " ".join((RESULTS / "again/iommu/README.md").read_text(encoding="utf-8").split())
    assert "Taken out of the consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles" in page
    for folder, name in CHANGED:
        assert " name=(name) pid=" in (RESULTS / folder / name).read_text(encoding="utf-8", errors="replace"), (folder, name)


def test_a_file_that_is_named_as_changed_has_to_be_so(tmp_path):
    folder = tmp_path / "one"
    folder.mkdir()
    (folder / "raw.txt").write_text("as it was\n", encoding="utf-8")
    (folder / "SHA256SUMS").write_text(subprocess.run(["sha256sum", "raw.txt"], cwd=folder, capture_output=True, text=True, check=True).stdout)
    named = {("one", "raw.txt")}
    assert faults(tmp_path, changed=named)[0] == ["one: raw.txt fits, or its list does not name it"]
    (folder / "raw.txt").write_text("another one\n", encoding="utf-8")
    assert faults(tmp_path, changed=named)[0] == [] and faults(tmp_path)[0] == ["one: raw.txt: FAILED"]
    (folder / "raw.txt").unlink()
    assert len(faults(tmp_path, changed=named)[0]) == 2


def test_a_list_that_does_not_fit_is_seen(tmp_path):
    folder = tmp_path / "one/job-1"
    folder.mkdir(parents=True)
    for name in ("README.md", "raw.txt"):
        (folder / name).write_text(f"{name}\n", encoding="utf-8")
    good = subprocess.run(["sha256sum", "README.md", "raw.txt"], cwd=folder, capture_output=True, text=True, check=True).stdout
    sums = folder / "SHA256SUMS"

    def said(text, not_here=frozenset()):
        sums.write_text(text, encoding="utf-8")
        return faults(tmp_path, not_here)[0]

    assert said(good) == []
    # One wrong sum in the list, and a page that was changed after it.
    assert said(good.replace(good[:8], "00000000", 1)) == ["one/job-1: README.md: FAILED"]
    (folder / "README.md").write_text("another page\n", encoding="utf-8")
    assert said(good) == ["one/job-1: README.md: FAILED"]
    (folder / "README.md").write_text("README.md\n", encoding="utf-8")
    # A file that is gone, and one that is named as gone and is here.
    gone = good + good.splitlines()[1].replace("raw.txt", "gone.txt") + "\n"
    assert said(gone) == ["one/job-1: gone.txt: FAILED open or read"]
    assert said(gone, {("one/job-1", "gone.txt")}) == []
    assert said(good, {("one/job-1", "raw.txt")}) == ["one/job-1: raw.txt is here, or its list does not name it"]
    # A list without a sum, and a line that is none.
    assert len(said("")) == 1 and len(said(good + "no sum\n")) == 1
