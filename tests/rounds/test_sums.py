"""Each SHA256SUMS below results/ fits what lies beside it, as `sha256sum -c` says it. Whoever changes a page of such a folder gives
the list the new sum of that page, and then writes results/facts.json again (tests/facts.py): some facts keep one sum over a whole
folder. The sum of a raw file never changes: then the file is what is wrong."""
import hashlib
import os
from pathlib import Path
import subprocess

RESULTS = Path(__file__).resolve().parents[2] / "results"
LISTS, FILES = 180, 6600  # so many there were when this was written: with fewer this reading of the folders is wrong
# A file that a list names and that is not here. The page of the folder has to say so.
NOT_HERE = {("worker-restarts/crash", "./console.txt"), ("worker-restarts/crash-after", "./console.txt")}
# A copy of a round with one answer taken out. It lies here with the two files in which it differs, and its list names the others too.
COPY, ROUND = "lab-plain-0.1.26/refused-copy", "lab-plain-0.1.26/round-1"


# Consoles in which one word is taken out: the name of an application in Ubuntu's own list of AppArmor profiles. Their lists keep the
# sum of the file as it was recorded, and the page of the folder says what was taken out. These are the sums of the files as they lie here,
# and SHA256SUMS.published in each of these folders has them too.
CHANGED = {
    ("again/iommu/26-1120", "./again-1/console.txt"): "cf8fbaa1887521c4092d412cb47480fd2423c17479d3c1197ce2701edddf091d",
    ("again/iommu/26-1120", "./again-2/console.txt"): "aba8e0928c16b37935aa8ef5832a83ecdd93c8c28ef2926c615b74093cb42b8c",
    ("again/iommu/26-1120", "./twice-1/console.txt"): "bb5ad333d8fe2b31644ce457547ac202cf36b8a6967df2d4a845cee3f5532bf7",
    ("again/iommu/26-1120", "./twice-2/console.txt"): "a7f4fe43e7909a7f1dfb4c61f698e018d7c01c74cee25744e0093e5c0f66b337",
    ("again/iommu/26-1310", "./again-1/console.txt"): "c50319186d82f12341d34e495c8a14f0852e37cf00c5e7036735d9e2f3198860",
    ("again/iommu/26-1310", "./twice-1/console.txt"): "0eff3b247e45e8a6541f94bfa2c500f5ad9b3c4e531fb5e3e6fd628901e37288",
    ("again/iommu/26-1647", "./again-1/console.txt"): "546da01bd441276dbda19af821f0f5adbf2d2ed86d70553283ade0ca559e6f74",
    ("again/iommu/26-1647", "./twice-1/console.txt"): "75f0e580bcaa27999a6e36da5e972148f4ee1b6acddd5ccf66319b88f1d81dff",
    ("again/iommu/26-2110", "./again-1/console.txt"): "8786163a13e6cc84ef0bb26c96918df9cf5eeb3b3596c712ea56da218becc7e9",
    ("again/iommu/26-2110", "./twice-1/console.txt"): "f151fe10e4d71c1fdf0fd1624317c852c98ee622d6d28d82ac886c99d48d9a46",
    ("again/iommu/27-0453", "./again-1/console.txt"): "7804b488752a9e0936479e580d6e02e6988d07642d5dc7bc7f09171a491c758f",
    ("again/iommu/27-0453", "./twice-1/console.txt"): "fdc6ff37877b765ec2cc2e05bc2456b38cac7e4bcb8764d84a21d00e4d69d276",
}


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


def listed(folder):
    return {name: total for total, name in (line.split(maxsplit=1) for line in (RESULTS / folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines())}


def only_in_the_round():
    """The files that the copy's list has with the very sum that the round's own list has: those lie there."""
    return {name for name, total in listed(COPY).items() if listed(ROUND).get(name) == total}


def test_the_copy_that_was_refused_differs_in_one_raw_file_from_its_round():
    assert sorted(listed(COPY).keys() - only_in_the_round()) == ["caller.jsonl"] and listed(COPY).keys() == listed(ROUND).keys()
    page = " ".join((RESULTS / "lab-plain-0.1.26/README.md").read_text(encoding="utf-8").split())
    assert "`refused-copy` has the two files in which the copy differs. The others are those of `round-1`." in page


def test_every_list_fits_its_folder():
    lists = len(list(RESULTS.rglob("SHA256SUMS")))
    said, looked = faults(RESULTS, NOT_HERE | {(COPY, name) for name in only_in_the_round()}, CHANGED.keys())
    assert said == [], "\n".join(said)
    assert lists >= LISTS and looked >= FILES


def test_what_is_not_here_is_said_on_the_page():
    page = " ".join((RESULTS / "worker-restarts/README.md").read_text(encoding="utf-8").split())
    assert "`console.txt` of both crashes is not here" in page and len(NOT_HERE) == 2


def test_the_page_says_what_was_taken_out_of_these_consoles():
    page = " ".join((RESULTS / "again/iommu/README.md").read_text(encoding="utf-8").split())
    assert "Taken out of the consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles" in page
    for (folder, name), pinned in CHANGED.items():
        raw = (RESULTS / folder / name).read_bytes()
        assert b" name=(name) pid=" in raw and hashlib.sha256(raw).hexdigest() == pinned, (folder, name)


def test_the_published_lists_fit_and_differ_from_the_recorded_ones_in_these_consoles_alone():
    folders = {folder for folder, _ in CHANGED}
    assert {path.parent.relative_to(RESULTS).as_posix() for path in RESULTS.rglob("SHA256SUMS.published")} == folders
    differ = {}
    for folder in folders:
        subprocess.run(["sha256sum", "-c", "--strict", "--quiet", "SHA256SUMS.published"], cwd=RESULTS / folder, check=True, capture_output=True)
        recorded, published = ({line[66:]: line[:64] for line in (RESULTS / folder / name).read_text(encoding="utf-8").splitlines()}
                               for name in ("SHA256SUMS", "SHA256SUMS.published"))
        assert recorded.keys() == published.keys()
        differ |= {(folder, name): published[name] for name in recorded if recorded[name] != published[name]}
    assert differ == CHANGED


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
