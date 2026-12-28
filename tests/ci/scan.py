#!/usr/bin/env python3
"""What secrets.sh needs besides gitleaks. Run at the root of a repository.

scan.py count <revisions of git log>...    prints "<n> <bytes>": so many of these commits have a changed line, and so many bytes are in their
                                           new lines. gitleaks has to say the same two numbers of them
scan.py write <folder> <list> <digits> <revisions>...
                                           writes what is behind the revisions into the empty folder, each object whole, when its id begins with
                                           one of the digits: every version of every file, every commit and every tag, with their messages. One
                                           more file has the names of all files, and what comes on the standard input. The list says which
                                           paths a file had. All revisions go to one "git rev-list". Prints "<files> <bytes> <objects>":
                                           gitleaks has to have read that many bytes
scan.py hits <report> <list> <not-keys.txt>
                                           prints where gitleaks found a value that not-keys.txt does not have, and ends with 1 then

The commits alone do not do. gitleaks reads no line of a file whose name says picture, archive or list of packages, it does not see what
two commits make together, or a key between NUL bytes, and a message, a tag and a name are in no file."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

# gitleaks looks at the first bytes of a file, and passes over what begins like a program, a PDF or an archive. So this comes first.
LINE = b"one object of the history:\n"
# Some of its rules hold only for files with such a name. Every other name is left out, because it passes over many of them.
KIND = re.compile(rb"\.(?:php|tf|hcl|ya?ml)$", re.I)


def git(*words, data=None):
    return subprocess.run(["git", *words], input=data, stdout=subprocess.PIPE, check=True).stdout


def count(revisions):
    # These signs begin a line of a file and no line of git, so a file cannot look like the head of a patch.
    log = subprocess.Popen(["git", "log", *revisions, "-m", "--text", "-p", "-U0", "--diff-filter=d", "--format=commit %H",
                            "--output-indicator-new=\x01", "--output-indicator-old=\x02"], stdout=subprocess.PIPE)
    head = re.compile(rb"^(?:commit ([0-9a-f]{40})$|(diff --git )|(deleted file mode )|@@ )", re.M)
    new, open_end = re.compile(rb"^\x01.*", re.M), re.compile(rb"^\x01.*\n\\ ", re.M)
    commit, deleted, with_text, size, rest = None, False, set(), 0, b""
    while True:
        chunk = log.stdout.read(1 << 22)
        part = rest + chunk
        if chunk:
            # The last whole line waits until it is known what comes after it, and so does the line before a "\ No newline".
            cut = part.rfind(b"\n", 0, max(part.rfind(b"\n"), 0)) + 1
            if part[cut:cut + 1] == b"\\":
                cut = part.rfind(b"\n", 0, max(cut - 1, 0)) + 1
            part, rest = part[:cut], part[cut:]
        for found in head.finditer(part):
            if found[1]:
                commit = found[1]
            elif found[2]:
                deleted = False
            elif found[3]:
                deleted = True
            elif not deleted:
                with_text.add(commit)
        # With the sign and without the end of the line that is as long as the line in the file.
        size += sum(map(len, new.findall(part))) - len(open_end.findall(part))
        if not chunk:
            break
    if log.wait():
        sys.exit("scan: git log broke off")
    print(len(with_text), size)


def paths_of(revisions):
    """Every path that a version of a file had, by its id."""
    paths = {}
    said = git("-c", "log.showRoot=true", "log", *revisions, "-m", "--raw", "--no-renames", "--no-abbrev", "-z", "--format=")
    for found in set(re.findall(rb":\d{6} \d{6} [0-9a-f]{40} ([0-9a-f]{40}) [A-Z]\d*\0([^\0]+)\0", said)):
        paths.setdefault(found[0].decode(), set()).add(found[1])
    return paths


def names_of(revisions):
    """Every path in a folder that a tag stands on, by the id of the file. "rev-list --objects" gives one path for each file."""
    paths = {}
    # What the revisions are, without what comes behind a "--not", and then what stands at the end of each tag.
    starts = [start for start in git("rev-parse", *revisions).decode().split() if start[0] != "^"]
    ends = git("cat-file", "--batch-check=%(objectname) %(objecttype)", data="".join(f"{start}^{{}}\n" for start in starts).encode()).decode().split("\n")
    for folder in {end.split()[0] for end in ends if end.endswith(" tree")}:
        for entry in git("ls-tree", "-r", "-t", "-z", folder).split(b"\0"):
            if entry:
                about, _, path = entry.partition(b"\t")
                paths.setdefault(about.split()[2].decode(), set()).add(path)
    return paths


def write(into, listing, digits, revisions):
    into, paths, objects = Path(into), paths_of(revisions), []
    for line in git("rev-list", "--objects", *revisions).split(b"\n"):
        name, _, path = line.partition(b" ")
        if name:
            objects.append(name.decode())
            if path:
                paths.setdefault(name.decode(), set()).add(path)
    kinds = git("cat-file", "--batch-check=%(objectname) %(objecttype)", data="".join(f"{n}\n" for n in objects).encode()).decode()
    kinds = dict(line.split() for line in kinds.splitlines())
    if len(kinds) != len(objects):
        sys.exit(f"scan: git knows {len(kinds)} of {len(objects)} objects")
    for name, more in names_of(revisions).items():
        paths.setdefault(name, set()).update(more)
    own = [n for n in objects if kinds[n] != "tree" and n[0] in digits]
    files = size = 0
    reader = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def put(name, data):
        nonlocal files, size
        files, size = files + 1, size + (into / name).write_bytes(LINE + data)
    for name in own:
        reader.stdin.write(f"{name}\n".encode())
        reader.stdin.flush()
        length = int(reader.stdout.readline().split()[2])
        data = reader.stdout.read(length)
        if len(data) != length or reader.stdout.read(1) != b"\n":
            sys.exit(f"scan: {name} could not be read whole")
        kind = next((found[0].decode().lower() for path in sorted(paths.get(name, ())) if (found := KIND.search(path))), "")
        # Without the NUL bytes, for text of 16 and 32 bits, and with each as the end of a line, for words that stand between two.
        put(name + kind, data.replace(b"\0", b""))
        if b"\0" in data:
            put(name + "-lines" + kind, data.replace(b"\0", b"\n"))
    reader.stdin.close()
    if reader.wait():
        sys.exit("scan: not every object was read")
    put("names", b"\n".join(sorted(set().union(*paths.values()))) + b"\n" + sys.stdin.buffer.read())
    if len(list(into.iterdir())) != files:
        sys.exit("scan: not every object was written")
    listed = {n: [kinds[n], *sorted(p.decode("utf-8", "replace") for p in paths.get(n, ()))] for n in own}
    Path(listing).write_text(json.dumps(listed), encoding="utf-8")
    print(files, size, len(own))


def hits(report, listing, not_keys):
    listed = json.loads(Path(listing).read_text(encoding="utf-8"))
    allowed = {tuple(line.split()[:2]) for line in Path(not_keys).read_text(encoding="utf-8").splitlines() if line and line[0] != "#"}
    found = []
    for hit in json.loads(Path(report).read_text(encoding="utf-8")):
        name = re.split(r"[\\/]", hit["File"])[-1]
        kind, *paths = listed.get(name[:40], ["the names", "a file, a folder, a branch or a tag"])
        line = hit["StartLine"] - LINE.count(b"\n")
        if (hashlib.sha256(hit["Secret"].encode()).hexdigest(), hit["RuleID"]) not in allowed:
            found.append(f"{hit['RuleID']}: {kind} {name}, line {line}: {', '.join(paths[:3]) or 'its message, or a file that only a tag holds'}")
    print("\n".join(sorted(found)))
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["count", *revisions] if revisions:
            count(revisions)
        case ["write", into, listing, digits, *revisions] if revisions:
            write(into, listing, digits, revisions)
        case ["hits", report, listing, not_keys]:
            hits(report, listing, not_keys)
        case _:
            sys.exit(__doc__)
