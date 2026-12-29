#!/usr/bin/env python3
"""The front page was made short on 29 December 2026. Nothing of the old one may be gone: each of its lines stands somewhere still.

moved.py [<folder of the repository>]

front-page-before.txt is README.md as it was. Each line of it has to be in README.md or in a page of docs/ today, word for word. A link may
lead there from another folder, and a remark for the checks (<!-- ... -->) is not a word. A line that was changed on purpose is in
moved.txt, with the page that has its place, words that stand on that page now, and why it was changed. So a line cannot go without a word
about it, and that word goes red when the page loses what it points to."""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent


def plain(text):
    """The words of a line without where its links lead, its remarks and the mark of a heading."""
    text = re.sub(r"<!--.*?-->", "", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r'(src|srcset)="(?:docs/)?pictures/', r'\1="pictures/', text)
    return " ".join(re.sub(r"^#+ ", "", text).split())


def pages(root):
    return {path.relative_to(root).as_posix(): [plain(line) for line in path.read_text(encoding="utf-8").splitlines()]
            for path in (root / "README.md", *sorted((root / "docs").glob("*.md")))}


def look(root, before=None, changed=None):
    """The lines of the old page that stand nowhere, and what is wrong with the list of the changed ones."""
    before = (root / "tests/ci/front-page-before.txt" if before is None else before).read_text(encoding="utf-8").splitlines()
    changed = (root / "tests/ci/moved.txt" if changed is None else changed).read_text(encoding="utf-8").splitlines()
    today = pages(root)
    every = [line for lines in today.values() for line in lines]
    faults, old = [], [(number, plain(line)) for number, line in enumerate(before, 1) if re.search(r"[A-Za-z]", plain(line))]
    gone = {number: line for number, line in old if not any(line in one for one in every)}
    told = set()
    for row in (row for row in changed if row and not row.startswith("#")):
        try:
            number, page, words, why = row.split("\t")
        except ValueError:
            faults.append(f"moved.txt: not a number, a page, words and a reason: {row[:80]}")
            continue
        number = int(number)
        if number not in gone:
            faults.append(f"moved.txt: line {number} of the old page is not gone")
        if plain(words) not in "\n".join(today.get(page, [])):
            faults.append(f"moved.txt: line {number}: {page} does not say: {words[:80]}")
        if len(why.split()) < 3:
            faults.append(f"moved.txt: line {number} has no reason of three words or more")
        told.add(number)
    faults += [f"line {number} of the old front page stands nowhere: {line[:120]}" for number, line in gone.items() if number not in told]
    return len(old), len(old) - len(gone), len(told), faults


def main(root):
    lines, found, told, faults = look(root)
    print("\n".join(faults) or f"moved: {lines} lines of the old front page: {found} stand word for word, {told} were changed on purpose")
    return bool(faults) or lines < 100


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]))
