"""Independent edits to a real recording and a 100-order replay."""

import ctypes
import gzip
import io
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

import pytest

import count


ROOT = Path(__file__).resolve().parent
FILES = ("panics.txt", "asks.txt", "listens.txt", "numbers.txt.gz", "asks.pcap", "listens.pcap")
SECOND = 10**9


@pytest.fixture
def folder():
    scratch = ROOT / ".pytest_cache"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as d:
        yield Path(d)


@pytest.fixture
def copy(folder):
    for name in FILES:
        shutil.copyfile(ROOT / "runs/s2" / name, folder / name)
    return folder


def read(folder):
    out = io.StringIO()
    with redirect_stdout(out):
        count.analyze(folder)
    return out.getvalue()


def changed(folder, finding, verdict="LOST"):
    result = read(folder)
    assert finding in result
    assert result.splitlines()[-1].startswith(verdict)


def test_unchanged_copy(copy):
    result = read(copy)
    assert result.endswith("HELD through 3\n")
    assert "listens packets 1101.598 ms" in result
    assert "listens new data 1322.605 ms" in result
    assert "repeated data packets=1 holes=0" in result


def test_late_reply_and_catch_up():
    result = read(ROOT / "runs/s4")
    assert "uptime #3941..3942 guest=55.000 caller=2636.840" in result
    assert "next interval #3942..3943 guest=2657.000 caller=92.518" in result
    assert "difference=-739.370 ms in step=no" in result
    assert result.endswith("HELD through 5\n")


def test_identity_changes_are_located_to_the_end(copy):
    path = copy / "listens.txt"
    rows = path.read_bytes().splitlines()
    for j in range(100, 140, 2):
        fields = rows[j].split()
        fields[6] = b"0"*len(fields[6])
        rows[j] = b" ".join(fields)
    path.write_bytes(b"\n".join(rows) + b"\n")
    result = read(copy)
    assert "listens program change line 140" in result
    assert "identity transitions=40" in result
    assert result.splitlines()[-1].startswith("LOST before panic 1")


def test_disk_records_restart_after_last_answer():
    result = read(ROOT / "runs/s1")
    assert "disk start 2 line 480 after 315 asks and 163 says" in result
    assert "disk Linux change" in result and "disk program change" in result
    assert "asks lines >=13374.914" in result
    assert result.splitlines()[-1].startswith("LOST panic 1")


def test_original_socket_did_not_receive_wrong_port_data():
    result = read(ROOT / "runs/s3")
    assert "disk only=29 #163..191" in result
    assert "192.0.2.2/8080 data=0" in result and "RST=1" in result
    assert "after 7700.740 ms, next expected seq=3014832092" in result
    assert "listens packets >=70184.690" in result
    assert result.splitlines()[-1].startswith("LOST panic 1, listens")


@pytest.mark.parametrize("edit, finding", [
    ("missing", "asks number jump"),
    ("twice", "asks duplicate"),
    ("order", "asks out of order"),
    ("boot", "asks Linux changed"),
    ("program", "asks program changed"),
    ("page", "asks wrong page"),
    ("uptime", "asks uptime reversed"),
    ("echo", "asks echo mismatch"),
    ("count", "asks count mismatch"),
])
def test_changed_answer(copy, edit, finding):
    path = copy / "asks.txt"
    rows = path.read_bytes().splitlines()
    j = len(rows) // 2
    if edit == "missing":
        del rows[j]
    elif edit == "twice":
        rows.insert(j, rows[j])
    elif edit == "order":
        rows[j:j+2] = rows[j:j+2][::-1]
    elif edit == "program":
        old = rows[j].split()[6]
        for k in range(j, len(rows)):
            rows[k] = rows[k].replace(old, b"0"*len(old))
    else:
        col, replacement = {
            "boot": (5, b"00000000-0000-0000-0000-000000000000"),
            "page": (9, b"1"),
            "uptime": (7, b"900.000"),
            "echo": (2, b"1234"),
            "count": (4, b"1234"),
        }[edit]
        fields = rows[j].split()
        fields[col] = replacement
        rows[j] = b" ".join(fields)
    path.write_bytes(b"\n".join(rows) + b"\n")
    changed(copy, finding, "LOST panic 1")


@pytest.mark.parametrize("key, label", [(b"100 ", "asks"), (b"say 100 ", "listens")])
def test_row_missing_on_disk(copy, key, label):
    path = copy / "numbers.txt.gz"
    rows = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
    j, = [j for j, row in enumerate(rows) if row.startswith(key)]
    del rows[j]
    path.write_bytes(gzip.compress(b"".join(rows)))
    changed(copy, label + " disk disagreement")
    assert "caller only=1 first #100 disk only=0" in read(copy)


def frames(path):
    # Fixture captures are nanosecond, little endian, raw IPv4.
    with path.open("rb") as f:
        header = f.read(24)
        assert header[:4] == b"\x4d\x3c\xb2\xa1"
        yield header
        while h := f.read(16):
            size, = struct.unpack_from("<I", h, 8)
            raw = f.read(size)
            assert len(raw) == size and raw[0] == 0x45
            yield bytearray(h + raw)


@pytest.mark.parametrize("edit, finding", [
    ("rst", "asks TCP reset"),
    ("syn", "asks TCP second opening"),
    ("fin", "asks TCP early FIN"),
    ("seq", "asks TCP in sequence gap"),
    ("port", "asks TCP endpoints changed"),
])
def test_tcp_change(copy, edit, finding):
    path = copy / "asks.pcap"
    header, *body = frames(path)
    # Use a server data packet with a unique span, after the second panic.
    data = [p for p in body if p[31] == 2 and struct.unpack_from("<I", p, 12)[0] > len(p)-16]
    p = data[2 * len(data) // 3]
    if edit in ("rst", "syn", "fin"):
        p[49] = {"rst": 4, "syn": 2, "fin": 17}[edit]
    elif edit == "seq":
        seq, = struct.unpack_from("!I", p, 40)
        struct.pack_into("!I", p, 40, seq+1)
    else:
        p[37] ^= 1
    path.write_bytes(header + b"".join(body))
    changed(copy, finding, "LOST panic 2")


@pytest.mark.parametrize("name", FILES)
def test_partial_record(copy, name):
    path = copy / name
    path.write_bytes(path.read_bytes()[:-1])
    changed(copy, "bad " + name, "NOT KNOWN")


@pytest.mark.parametrize("name", ["asks.txt", "listens.txt", "asks.pcap", "listens.pcap", "numbers.txt.gz"])
def test_clean_cut(copy, name):
    path = copy / name
    if name.endswith("pcap"):
        path.write_bytes(b"".join(list(frames(path))[:-1]))
    elif name.endswith("gz"):
        rows = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
        path.write_bytes(gzip.compress(b"".join(rows[:-1])))
    else:
        path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
    changed(copy, "Uncertain", "NOT KNOWN")


def add_order(folder, t):
    with (folder / "panics.txt").open("ab") as f:
        f.write(f"{t} {t+20_000_000} B\n".encode())


def test_order_without_pause(copy):
    last = int((copy / "asks.txt").read_bytes().splitlines()[-1].split()[1])
    add_order(copy, last - 5*SECOND)
    changed(copy, "panic 4 asks pause unconfirmed", "NOT KNOWN")


def test_last_second(copy):
    last = int((copy / "asks.txt").read_bytes().splitlines()[-1].split()[1])
    add_order(copy, last - SECOND//2)
    changed(copy, "less than one second after last panic", "NOT KNOWN")


def test_asks_ends_early_even_with_matching_disk_and_packets(copy):
    # A complete prefix, several seconds after the last order.
    path = copy / "asks.txt"
    rows = path.read_bytes().splitlines(keepends=True)
    limit = len(rows)-200
    path.write_bytes(b"".join(rows[:limit]))
    path = copy / "numbers.txt.gz"
    lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
    path.write_bytes(gzip.compress(b"".join(
        row for row in lines if not row[:1].isdigit() or int(row.split()[0]) <= limit)))
    path = copy / "asks.pcap"
    header, *body = frames(path)
    incoming = [i for i, p in enumerate(body)
                if p[31] == 2 and struct.unpack_from("<I", p, 12)[0] > len(p)-16]
    assert len(incoming) == len(rows)
    path.write_bytes(header + b"".join(body[:incoming[limit-1]+2]))
    changed(copy, "streams end far apart", "NOT KNOWN")


def test_jump_in_both_copies_of_uptime(copy):
    # Preserve row lengths and order. An upward step need not reverse.
    for name, col in (("asks.txt", 7), ("numbers.txt.gz", 4)):
        path = copy / name
        raw = path.read_bytes()
        rows = (gzip.decompress(raw) if name.endswith("gz") else raw).splitlines()
        for i, row in enumerate(rows):
            fields = row.split()
            if fields[0].isdigit() and int(fields[col-4]) >= 3000:
                s, fraction = fields[col].split(b".")
                fields[col] = number(int(s)+2) + b"." + fraction
                rows[i] = b" ".join(fields)
        data = b"\n".join(rows)+b"\n"
        path.write_bytes(gzip.compress(data) if name.endswith("gz") else data)
    changed(copy, "asks unexplained uptime jump", "NOT KNOWN")


@pytest.mark.parametrize("name", FILES)
def test_empty_evidence(copy, name):
    (copy / name).write_bytes(b"")
    changed(copy, "Uncertain", "NOT KNOWN")


def test_wrap_and_hole_filled_out_of_order():
    direction = count.Direction()
    direction.add(0xfffffff0, 0, 2, 0)
    direction.add(1, 5, 16, 1)
    assert direction.holes == [(1, 17, 1)]
    direction.add(0xfffffff1, 16, 16, 2)
    direction.add(0xfffffffe, 6, 16, 3)
    assert direction.holes == []
    assert (direction.high, direction.payload, direction.overlap) == (22, 21, 6)


def number(x):
    return str(x).encode("ascii")


def advance(fields, shift, n, up_shift, progress):
    sent, came, request, *reply = fields
    request = number(int(request) + n)
    if len(reply) == 7:
        reply[:2] = [request, request]
        up = int(reply[4].replace(b".", b"")) + up_shift
        reply[4] = f"{up // 1000}.{up % 1000:03}".encode()
        reply[5] = number(int(reply[5]) + progress)
    return (b" ".join([number(int(sent)+shift), number(int(came)+shift), request]) + b" ",
            b" ".join(reply) + b"\n", len(request)+1)


def replay_packets(src, dest, listens, repeats, stride, byte_counts):
    """Map both ends of each old span, including ACKs and retransmissions."""
    header, *packets = frames(src)
    initial = [struct.unpack_from("!I", p, 40)[0] for p in packets[:2]]
    cursors = initial.copy()
    with dest.open("wb") as out:
        out.write(header)
        for k in range(repeats):
            maps = [{initial[s]: cursors[s]} for s in (0, 1)]
            begin = 0
            if k:
                begin = 5 if listens else 3
                maps[0][initial[0] + (8 if listens else 1)] = cursors[0]
                maps[1][initial[1] + 1] = cursors[1]
            end = len(packets) - (3 if listens and k+1 < repeats else 0)
            lengths = [iter(v) for v in byte_counts[k]]
            for p in packets[begin:end]:
                sec, ns, size, old_len = struct.unpack_from("<IIII", p)
                assert size == len(p)-16
                src_side = p[31]-1
                seq, ack, off, flags = struct.unpack_from("!IIBB", p, 40)
                mapping = maps[src_side]
                new_seq = mapping[seq]
                new_ack = maps[1-src_side][ack] if flags & 16 else 0
                assert 20 + 4*(off >> 4) == size
                old_size = old_len-size
                syn = int(bool(flags & 2))
                endpoint = seq + old_size + syn
                if endpoint not in mapping:
                    assert new_seq == cursors[src_side]
                    new_size = next(lengths[src_side]) if old_size else 0
                    cursors[src_side] += syn + new_size
                    mapping[endpoint] = cursors[src_side]
                length = size + mapping[endpoint] - new_seq - syn
                packet = p.copy()
                stamp = sec*SECOND + ns + k*stride
                struct.pack_into("<IIII", packet, 0, *divmod(stamp, SECOND), size, length)
                struct.pack_into("!II", packet, 40, new_seq & 0xffffffff, new_ack & 0xffffffff)
                struct.pack_into("!H", packet, 18, length)
                packet[26:28] = b"\0\0"
                total = sum(struct.unpack_from("!10H", packet, 16))
                while total >> 16:
                    total = (total & 65535) + (total >> 16)
                struct.pack_into("!H", packet, 26, total ^ 65535)
                out.write(packet)
            assert all(next(it, None) is None for it in lengths)


def repeat_run(dest):
    src = ROOT / "runs/s4"
    orders = [line.split() for line in (src / "panics.txt").read_bytes().splitlines()]
    repeats, remainder = divmod(100, len(orders))
    assert repeats > 1 and remainder == 0
    with gzip.open(src / "numbers.txt.gz", "rb") as f:
        start, *disk = f.readlines()
    order = [int(row.startswith(b"say ")) for row in disk]
    names = ["asks", "listens"]
    template = [[row.split() for row in (src / (name+".txt")).read_bytes().splitlines()]
                for name in names]
    stop = template[1].pop()
    assert stop[-1] == b"stopped"
    stride = int(stop[1]) - min(int(v[0][0]) for v in template) + 50_000_000
    guest_stride = (max(int(v[-1][7].replace(b".", b"")) for v in template)
                    - min(int(v[0][7].replace(b".", b"")) for v in template) + 50)
    checks = max(int(v[-1][8]) for v in template)
    counts = [[], []]
    with ((dest / "asks.txt").open("wb") as asks,
          (dest / "listens.txt").open("wb") as listens,
          gzip.open(dest / "numbers.txt.gz", "wb", compresslevel=1) as numbers,
          (dest / "panics.txt").open("wb") as panics):
        numbers.write(start)
        for k in range(repeats):
            for a, b, server in orders:
                panics.write(b" ".join([number(int(a)+stride*k), number(int(b)+stride*k), server])+b"\n")
            replies = [[], []]
            for s, f in enumerate([asks, listens]):
                requests = []
                for row in template[s]:
                    prefix, data, width = advance(row, stride*k, k*len(template[s]), guest_stride*k, checks*k)
                    f.write(prefix + data)
                    replies[s].append(data)
                    if not s:
                        requests.append(width)
                sizes = list(map(len, replies[s]))
                if s and k == 0:
                    requests.append(7)
                if s and k+1 == repeats:
                    prefix, data, _ = advance(stop, stride*k, k*len(template[s]), 0, 0)
                    f.write(prefix + data)
                    requests.append(5)
                    sizes.append(len(data))
                counts[s].append((requests, sizes))
            streams = [iter(rows) for rows in replies]
            for s in order:
                numbers.write((b"say " if s else b"") + next(streams[s]))
            assert all(next(it, None) is None for it in streams)
    for s, name in enumerate(names):
        replay_packets(src / (name+".pcap"), dest / (name+".pcap"), s, repeats, stride, counts[s])
    return repeats * len(order)


def peak_bytes(process):
    if sys.platform == "win32":
        # PROCESS_MEMORY_COUNTERS has two DWORDs then eight SIZE_Ts.
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                        ("peak", ctypes.c_size_t), ("rest", ctypes.c_size_t * 7)]

        stats = Counters()
        stats.cb = ctypes.sizeof(stats)
        ok = ctypes.WinDLL("psapi").GetProcessMemoryInfo(
            ctypes.c_void_p(int(process._handle)), ctypes.byref(stats), stats.cb)
        assert ok and stats.peak > 0
        return stats.peak
    import resource
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def test_hundred(folder):
    rows = repeat_run(folder)
    start = time.perf_counter()
    with subprocess.Popen([sys.executable, "-I", "-B", str(ROOT/"count.py"), str(folder)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as program:
        try:
            output, errors = program.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            program.kill()
            program.communicate()
            raise
        elapsed = time.perf_counter()-start
        assert program.returncode == 0, errors.decode()
        peak = peak_bytes(program)
    print(f"100 panics, {rows} replies, {sum(p.stat().st_size for p in folder.iterdir())} bytes,"
          f" {elapsed:.3f} seconds, peak {peak} bytes")
    lines = output.decode().splitlines()
    assert lines[-1] == "HELD through 100", [line for line in lines if line.startswith(("Break", "Uncertain"))]
    assert sum(line.startswith("Panic ") for line in lines) == 100
    assert "Panics=100 both open on entry=100 both replied across=100" in lines
    assert 0 < peak < 500_000_000 and elapsed < 180
