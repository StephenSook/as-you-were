"""bindiff.py [--selftest] <commit a> <commit b> <tree a> <tree b> <program a> <program b> [...pairs]: shows that two builds of one program differ only where the id of
virtax's inner commit stands, or in the two build ids the linkers make from the content. release.sh makes that inner commit of the
virtax tree with a fixed name and time (2026-12-01T00:00:00Z), so its id follows from the tree id; this script computes it from the
tree, finds it in the program, and puts every differing byte in one of seven places:
  gnu   the descriptor of .note.gnu.build-id (a hash of the program's content)
  go    the descriptor of .note.go.buildid (Go's hash of its inputs and content)
  id40  the inner commit's 40 hex letters where they stand (Go's vcs.revision)
  id12  its first 12 hex letters (the version that virtax builds in)
  our40 our own commit's 40 hex letters (VIRTAX_COMMIT of release.sh)
  our12 its first 12 (VIRTAX_RELEASE, <version>+ayw.<12>)
  imm   the 8 bytes of a movabs (REX.W B8+r) that the compiler made of a piece of these ids: in both programs the same piece
Anything else counts as OTHER, and then the exit is 1. --selftest flips one byte of the middle of the second program first: that must
give one OTHER byte, or this check could never fail."""
import hashlib, struct, sys, datetime

def inner(tree):
    t = int(datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc).timestamp())
    body = f"tree {tree}\nauthor ayw <ayw@localhost> {t} +0000\ncommitter ayw <ayw@localhost> {t} +0000\n\nvirtax\n".encode()
    return hashlib.sha1(b"commit %d\0" % len(body) + body).hexdigest()

def notes(data):
    shoff, = struct.unpack_from("<Q", data, 0x28); shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    stroff = secs[shstrndx][4]
    out = {}
    for s in secs:
        name = data[stroff + s[0]:data.index(b"\0", stroff + s[0])].decode()
        if name in (".note.gnu.build-id", ".note.go.buildid"):
            namesz, descsz, _ = struct.unpack_from("<III", data, s[4])
            start = s[4] + 12 + (namesz + 3) // 4 * 4
            out["gnu" if "gnu" in name else "go"] = (start, start + descsz)
    return out

def places(data, word):
    at, i = [], data.find(word)
    while i >= 0:
        at.append(i); i = data.find(word, i + 1)
    return at

def piece(a, b, i, words):
    """The 8-byte immediate of a movabs that holds byte i, if it is in both programs the same piece of an id."""
    for p in range(max(0, i - 9), i - 1):
        if a[p] in (0x48, 0x49) and 0xB8 <= a[p + 1] <= 0xBF and a[p:p + 2] == b[p:p + 2] and p + 2 <= i < p + 10:
            ia, ib = a[p + 2:p + 10].decode("latin-1"), b[p + 2:p + 10].decode("latin-1")
            if any(wa[k:k + 8] == ia and wb[k:k + 8] == ib for _, wa, wb in words for k in range(len(wa) - 7)):
                return True
    return False

def check(name, a, b, words):
    print(f"== {name}: {len(a)} and {len(b)} bytes")
    if len(a) != len(b):
        print("   NOT THE SAME LENGTH"); return 1
    na, nb = notes(a), notes(b)
    if na != nb:
        print("   the notes stand in other places", na, nb); return 1
    spans = [(k, s, e) for k, (s, e) in na.items()]
    for k, wa, wb in words:
        pa, pb = places(a, wa.encode()), places(b, wb.encode())
        print(f"   {k}: {wa[:12]}.. at {len(pa)} places, {wb[:12]}.. at {len(pb)} places, the same places: {pa == pb}")
        if pa != pb:
            return 1
        spans += [(k, s, s + len(wa)) for s in pa]
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    kinds = {}
    for i in diff:
        k = next((k for k, s, e in spans if s <= i < e), "OTHER")
        k = "imm" if k == "OTHER" and piece(a, b, i, words) else k
        kinds[k] = kinds.get(k, 0) + 1
        if k == "OTHER" and kinds[k] <= 3:
            print(f"   OTHER at {i:#x}: {a[max(0, i - 24):i + 24]!r}")
    print(f"   differing bytes {len(diff)}: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    return 1 if "OTHER" in kinds else 0

args = sys.argv[1:]
selftest = args[:1] == ["--selftest"]
args = args[1:] if selftest else args
ca, cb, ta, tb, rest = args[0], args[1], args[2], args[3], args[4:]
ida, idb = inner(ta), inner(tb)
words = [("id40", ida, idb), ("id12", ida[:12], idb[:12]), ("our40", ca, cb), ("our12", ca[:12], cb[:12])]
print(f"inner commit of virtax tree {ta[:12]}: {ida}\ninner commit of virtax tree {tb[:12]}: {idb}")
bad = 0
for pa, pb in zip(rest[::2], rest[1::2]):
    a, b = open(pa, "rb").read(), bytearray(open(pb, "rb").read())
    if selftest:
        b[len(b) // 2] ^= 0x01
    bad |= check(pa.rsplit("/", 1)[-1], a, bytes(b), words)
print("RESULT", "every differing byte lies in the ids" if not bad else "NOT ONLY THE IDS")
sys.exit(bad)
