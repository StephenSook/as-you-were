#!/usr/bin/env python3
"""What secrets.sh needs besides gitleaks. Run at the root of a repository.

scan.py count <revisions of git log>...    prints "<n> <bytes>": so many of these commits have a changed line, and so many bytes are in their
                                           new lines. gitleaks has to say the same two numbers of them
scan.py write <folder> <list> <digits> <revisions>...
                                           writes what is behind the revisions into the empty folder, each object whole, when its id begins with
                                           one of the digits: every version of every file, every commit and every tag, with their messages. What
                                           gzip, xz or bzip2 packed is there unpacked too. One more file has the names of all files, and what
                                           comes on the standard input. The list says which paths a file had. All revisions go to one
                                           "git rev-list". Prints "<files> <bytes> <packed> <broken off> <objects>": gitleaks has to have read
                                           that many bytes
scan.py hits <report> <list> <not-keys.txt>
                                           prints where gitleaks found a value that not-keys.txt does not have, and ends with 1 then

The commits alone do not do. gitleaks reads no line of a file whose name says picture, archive or list of packages, it does not see what
two commits make together, or a key between NUL bytes, and a message, a tag and a name are in no file.

What stays unread here too: a file that is packed in another way (zip, zstd), one that lies packed inside an archive, a key of more than
20,000 bytes across the end of a piece, and what only an eye can read in a picture."""
import bz2
import hashlib
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys
import zlib

# gitleaks looks at the first bytes of a file, and passes over what begins like a program, a PDF or an archive. So this comes first. A tar has
# its sign at byte 257, so this is longer than that: a text can have that word anywhere.
LINE = b"one object of the history:" + b" " * 300 + b"\n"
# Some of its rules hold only for files with such a name. Every other name is left out, because it passes over many of them.
KIND = re.compile(rb"\.(?:php|tf|hcl|ya?ml|p12|pfx)$|nuget\.config$", re.I)
# It reads a file in goes of 100,000 bytes, and later of fewer, and it does not see a key across the end of one. So a file is written in pieces
# that it reads in one go. Each piece begins again so many bytes before the end of the one before it.
PIECE, AGAIN = 90_000, 20_000
# So many bytes and so many layers come out of one packed file at most. More is a finding, and so is one that breaks with an error.
MOST, DEEPEST = 1 << 28, 5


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


class Deflate:
    """zlib with the same words as lzma and bz2. It reads the bare stream: with its head and its end zlib throws away what it has when the sum
    at the end is wrong."""

    def __init__(self):
        self.inner = zlib.decompressobj(-15)

    def decompress(self, data, most):
        return self.inner.decompress(self.inner.unconsumed_tail + data, most)

    needs_input = property(lambda self: not self.inner.unconsumed_tail)
    eof = property(lambda self: self.inner.eof)
    unused_data = property(lambda self: self.inner.unused_data)


def steps(new, data, room, known=None):
    """Unpacks one stream: gives what came out, how much of the data that took, and None, "cut" when the data ends before the stream does,
    "broken" or "large". A step that fails gives nothing, also when it had unpacked something before. So then it goes to the same place once
    more ("known" bytes), and on from there byte by byte."""
    one, out, size, at = new(), [], 0, 0
    while not one.eof:
        fine = known is not None and size >= known
        give = data[at:at + (1 if fine else 1 << 16)] if one.needs_input else b""
        if one.needs_input and not give:
            return b"".join(out), at, "cut"
        most = 1 if fine else min(1 << 18, room + 1 - size if known is None else known - size)
        try:
            out.append(one.decompress(give, most))
        except (zlib.error, lzma.LZMAError, OSError, EOFError):
            return steps(new, data, room, size) if known is None else (b"".join(out), at, "broken")
        at, size = at + len(give), size + len(out[-1])
        if size > room:
            return b"".join(out), at, "large"
    return b"".join(out), at - len(one.unused_data), None


def gzip_member(data, room):
    flags, at = data[3] if len(data) > 9 else 0, 10
    if flags & 4:
        at += 2 + int.from_bytes(data[at:at + 2], "little")
    for flag in 8, 16:  # a name, and a remark
        if flags & flag:
            at = data.find(b"\0", at) + 1 or len(data)
    at += 2 if flags & 2 else 0
    if data[2:3] != b"\x08" or at >= len(data):
        return b"", 0, "broken"
    out, used, how = steps(Deflate, data[at:], room)
    at += used
    if how is None and len(data) < at + 8:
        how = "cut"
    elif how is None and data[at:at + 8] != zlib.crc32(out).to_bytes(4, "little") + (len(out) & 0xFFFFFFFF).to_bytes(4, "little"):
        how = "broken"
    return out, at + 8 if how in (None, "broken") and used and len(data) >= at + 8 else at, how


PACKED = {b"\x1f\x8b": gzip_member,
          b"\xfd7zXZ\0": lambda data, room: steps(lzma.LZMADecompressor, data, room),
          b"BZh": lambda data, room: steps(bz2.BZ2Decompressor, data, room)}


def unpacked(data):
    """Each layer that is packed in the data, what is left in it that could not be unpacked, and what is wrong with it: None, "cut", or the name
    of a finding. All layers of one file share the room that they have."""
    layers, wrong, room, before = [], None, MOST, None
    while data.startswith(tuple(PACKED)):
        # A file can also be made to unpack into itself.
        if len(layers) == DEEPEST or layers and data == before:
            return layers, "pack-too-deep"
        before, out, how = data, [], None
        # Several can stand one behind the other. Zeros at the end are no fault, and anything else there is one.
        while data.strip(b"\0") and how is None:
            read = next((PACKED[magic] for magic in PACKED if data.startswith(magic)), None)
            if read is None:
                how = "broken"
                break
            one, used, how = read(data, room)
            out.append(one)
            data, room = data[used:], room - len(one)
        layers.append((b"".join(out), data))
        if how == "large":
            return layers, "pack-too-large"
        wrong = "pack-broken" if how == "broken" else wrong or how
        data = layers[-1][0]
    return layers, wrong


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
    files = size = packed = cut = 0
    wrongs = []
    pieces = {}
    reader = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def put(name, data, kind=""):
        nonlocal files, size
        lines = 0
        for start in range(0, max(len(data) - AGAIN, 1), PIECE - AGAIN):
            piece = f"{name}-{start}{kind}"
            files, size = files + 1, size + (into / piece).write_bytes(LINE + data[start:start + PIECE])
            pieces[piece] = [start > 0, start + PIECE < len(data), lines]
            lines += data.count(b"\n", start, start + PIECE - AGAIN)

    def put_both(name, data, kind=""):
        # Without the NUL bytes, for text of 16 and 32 bits, and with each as the end of a line, for words that stand between two.
        put(name, data.replace(b"\0", b""), kind)
        if b"\0" in data:
            put(name + "-lines", data.replace(b"\0", b"\n"), kind)
    for name in own:
        reader.stdin.write(f"{name}\n".encode())
        reader.stdin.flush()
        length = int(reader.stdout.readline().split()[2])
        data = reader.stdout.read(length)
        if len(data) != length or reader.stdout.read(1) != b"\n":
            sys.exit(f"scan: {name} could not be read whole")
        kind = next((found[0].decode().lower() for path in sorted(paths.get(name, ())) if (found := KIND.search(path))), "")
        put_both(name, data, kind)
        if data.startswith(tuple(PACKED)):
            layers, wrong = unpacked(data)
            packed, cut = packed + 1, cut + (wrong == "cut")
            if wrong not in (None, "cut"):
                wrongs.append([name, wrong])
            for n, (inside, left) in enumerate(layers, 1):
                put_both(f"{name}-unpacked-{n}", inside)
                if left:
                    put_both(f"{name}-unpacked-{n}-left", left)
    reader.stdin.close()
    if reader.wait():
        sys.exit("scan: not every object was read")
    put("names", b"\n".join(sorted(set().union(*paths.values()))) + b"\n" + sys.stdin.buffer.read())
    if len(list(into.iterdir())) != files:
        sys.exit("scan: not every object was written")
    listed = {n: [kinds[n], *sorted(p.decode("utf-8", "replace") for p in paths.get(n, ()))] for n in own}
    Path(listing).write_text(json.dumps([listed, pieces, wrongs]), encoding="utf-8")
    print(files, size, packed, cut, len(own))


def beside(hit, before, after):
    """Does the finding touch an end of its piece where the file goes on? A part of a value can look like a value there. The piece beside
    this one has the whole of it, and gitleaks says it there if it is one."""
    data = Path(hit["File"]).read_bytes()
    # It counts lines and columns from 1, and in every line but the first the end of the line before it is column 1.
    ends = [0] + [found.start() for found in re.finditer(b"\n", data)]
    start, end = ends[hit["StartLine"] - 1] + hit["StartColumn"] - 1, ends[hit["EndLine"] - 1] + hit["EndColumn"]
    return before and start <= len(LINE) and end < len(LINE) + AGAIN or after and end >= len(data) and start > len(data) - AGAIN


def hits(report, listing, not_keys):
    listed, pieces, wrongs = json.loads(Path(listing).read_text(encoding="utf-8"))
    allowed = {tuple(line.split()[:2]) for line in Path(not_keys).read_text(encoding="utf-8").splitlines() if line and line[0] != "#"}
    found = set()
    for name, rule in wrongs:
        if (hashlib.sha256(name.encode()).hexdigest(), rule) not in allowed:
            found.add(f"{rule}: blob {name}: {', '.join(listed[name][1:4]) or 'a file that only a tag holds'}")
    for hit in json.loads(Path(report).read_text(encoding="utf-8")):
        name = re.split(r"[\\/]", hit["File"])[-1]
        kind, *paths = listed.get(name[:40], ["the names", "a file, a folder, a branch or a tag"])
        before, after, lines = pieces[name]
        # Some rules go by the name of a file alone. Its value is the id of the file.
        value = hit["Secret"] or name[:40]
        if (hashlib.sha256(value.encode()).hexdigest(), hit["RuleID"]) in allowed or hit["Secret"] and beside(hit, before, after):
            continue
        what = name[:40] + (", unpacked" if "-unpacked-" in name else "")
        line = lines + max(hit["StartLine"] - LINE.count(b"\n"), 1)
        found.add(f"{hit['RuleID']}: {kind} {what}, line {line}: {', '.join(paths[:3]) or 'its message, or a file that only a tag holds'}")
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
