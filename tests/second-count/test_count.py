"""Change one observation per copy. The original recordings stay read-only."""

import json
import struct
from itertools import pairwise

import pytest

import count

SOURCE = count.RESULTS / "rented-2/b-1/judged/1-panic"


def again(series):
    """Read both verdicts and the silence between answers from the judges' table."""
    expected = {}
    for line in (series / "again.txt").read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] not in ("PASS", "FAIL"):
            continue
        name, first, second, went_on, _, _, silence, _, *reasons = fields
        assert first == second, line
        assert name not in expected, line
        if first == "PASS":
            assert went_on == "yes" and "crash_survived" in reasons and silence.isdigit(), line
            expected[name] = ("WENT ON", silence)
        else:
            # A failure alone does not tell us that the machine started again.
            assert went_on == "no" and "guest_restarted" in reasons and silence == "-", line
            expected[name] = ("BEGAN ANEW", None)
    return expected


@pytest.mark.parametrize(("series", "total"), [(2, 8), (1, 6)])
def test_against_both_judges(series, total):
    rounds = []
    for prefix in ("rented", "rented-controls"):
        root = count.RESULTS / f"{prefix}-{series}"
        expected = again(root)
        folders = [path.parent for path in root.glob("*/judged")]
        assert expected and expected.keys() == {folder.name for folder in folders}
        for folder in folders:
            result = count.rented(folder)
            verdict, silence = expected[folder.name]
            assert result.name == folder.name
            assert result.verdict == verdict, result.details()
            if silence is not None:
                assert result.answer_gap == silence, folder.name
        rounds.extend(folders)
    assert len(rounds) == total
    if series == 2:
        assert sorted(rounds) == sorted(count.ROUNDS)


@pytest.fixture(scope="module")
def recording():
    names = ("caller.jsonl", "guest.jsonl", "tcp.jsonl", "events.jsonl", "packets.pcap")
    return {name: (SOURCE / name).read_bytes() for name in names}


@pytest.fixture
def copy(tmp_path, recording):
    folder = tmp_path / SOURCE.name
    folder.mkdir()
    for name, data in recording.items():
        (folder / name).write_bytes(data)
    return folder


def test_unchanged(copy):
    result = count.analyze(copy)
    assert result == count.analyze(SOURCE)
    assert result.verdict == "WENT ON"
    assert result.answers.ok and result.disk.ok and result.clock.ok
    assert all(flow.label == "on/FIN" for flow in result.flows)


def change_log(folder, name, edit):
    path = folder / (name + ".jsonl")
    old = path.read_bytes().splitlines(keepends=True)
    rows = [json.loads(line) for line in old]
    original = {id(row): line for row, line in zip(rows, old, strict=True)}
    edit(rows)
    # Preserve all other lines, including their original formatting.
    lines = []
    for row in rows:
        line = original[id(row)]
        lines.append(line if row == json.loads(line) else (json.dumps(row) + "\n").encode())
    new = b"".join(lines)
    assert new != b"".join(old)
    path.write_bytes(new)


def changed(folder):
    result = count.analyze(folder)
    assert result.verdict == "NOT KNOWN", result.details()
    return result


def test_missing_answer(copy):
    change_log(copy, "guest", lambda rows: rows.pop(10))
    result = changed(copy)
    assert "missing 11" in result.answers.detail
    assert "TCP reads disagree" in result.answers.detail


def test_duplicate_answer(copy):
    change_log(copy, "guest", lambda rows: rows.insert(11, rows[10]))
    assert "duplicate 11" in changed(copy).answers.detail


def test_reordered_answers(copy):
    def swap(rows):
        rows[10], rows[11] = rows[11], rows[10]

    change_log(copy, "guest", swap)
    assert "out of order" in changed(copy).answers.detail


def test_missing_disk_line_even_with_full_reported_length(copy):
    # The final answer has an inspection count but no separate TCP snapshot.
    change_log(copy, "guest", lambda rows: rows.pop())
    result = changed(copy)
    assert "misplaced disk row" in result.disk.detail
    assert "inspection count differs" in result.answers.detail


def test_one_block_gone_afterwards(copy):
    def shrink(rows):
        inspection = next(row for row in rows if row["step"] == "inspection")
        inspection["data"]["devices"]["kept"][0] -= 4096

    change_log(copy, "events", shrink)
    result = changed(copy)
    assert result.answers.ok and result.boot.ok
    assert "final length differs" in result.disk.detail


def test_changed_disk_digest_at_same_length(copy):
    def corrupt(rows):
        rows[1]["found"][1] = "0" * 64

    change_log(copy, "guest", corrupt)
    assert "prefix digest mismatch" in changed(copy).disk.detail


def test_changed_boot_inside_stream(copy):
    change_log(copy, "guest", lambda rows: rows[-3].update(boot="another-boot"))
    assert changed(copy).boot.label == "unknown"


def test_changed_boot_on_fresh_reply_only(copy):
    def conflict(rows):
        fresh = next(row for row in rows if row["step"] == "new_connection")
        fresh["data"]["boot"] = "different"

    change_log(copy, "events", conflict)
    assert changed(copy).boot.label == "unknown"


def test_clock_steps_back(copy):
    def jump(rows):
        rows[10]["clock"] = rows[9]["clock"] - 1

    change_log(copy, "guest", jump)
    assert "failed to advance" in changed(copy).clock.detail


def test_clock_jumps_forward_at_interruption(copy):
    def jump(rows):
        i = max(range(1, len(rows)), key=lambda j: rows[j]["t_ms"] - rows[j - 1]["t_ms"])
        for row in rows[i:]:
            row["clock"] += 1_000_000_000

    change_log(copy, "guest", jump)
    assert "recovery outside tolerance" in changed(copy).clock.detail


@pytest.mark.parametrize(("log", "edit", "part", "reason"), [
    ("guest", lambda rows: rows[4].update(proof="wrong"), "answers", "bad answer 5"),
    ("caller", lambda rows: rows[4].update(op="arm"), "answers", "bad answer 5"),
    ("caller", lambda rows: rows[4].update(session="other"), "answers", "session changed"),
    ("guest", lambda rows: rows[4].update(reverse="wrong"), "disk", "chain mismatch"),
    ("tcp", lambda rows: rows.pop(4), "answers", "TCP reads disagree"),
    ("events", lambda rows: rows.remove(next(r for r in rows if r["step"] == "inspection")),
     "boot", "Missing or conflicting"),
])
def test_inconsistent_record(copy, log, edit, part, reason):
    change_log(copy, log, edit)
    check = getattr(changed(copy), part)
    assert not check.ok and reason in check.detail


def test_replaced_socket(copy):
    change_log(copy, "tcp", lambda rows: rows[10]["from_guest"].update(socket=-1))
    a, b = changed(copy).flows
    assert a.ok and not b.ok
    assert "socket or endpoints changed" in b.detail


def tcp_headers(data):
    # Walk the recorded little-endian nanosecond format independently.
    assert data[:4] == bytes.fromhex("4d3cb2a1")
    offset = 24
    while offset < len(data):
        sec, ns, captured, size = struct.unpack_from("<IIII", data, offset)
        ip = offset + 16
        tcp = ip + 4 * (data[ip] & 15)
        headers = tcp - ip + (data[tcp + 12] >> 4) * 4
        assert captured == headers
        yield sec * 10**9 + ns, data[ip + 12:ip + 16], tcp, size - headers
        offset = ip + captured
    assert offset == len(data)


@pytest.mark.parametrize("fault", ["reset", "early_fin", "gap", "port", "new_syn"])
def test_fault_on_original_connection(copy, fault):
    path = copy / "packets.pcap"
    data = bytearray(path.read_bytes())
    records = list(tcp_headers(data))
    guest_ip = records[1][1]
    guest_port = struct.unpack_from("!H", data, records[1][2])[0]
    offsets = [tcp for _, ip, tcp, size in records
               if ip == guest_ip and size and struct.unpack_from("!H", data, tcp)[0] == guest_port]
    tcp = offsets[10]
    if fault == "gap":
        seq = struct.unpack_from("!I", data, tcp + 4)[0]
        struct.pack_into("!I", data, tcp + 4, (seq + 1) % 2**32)
    elif fault == "port":
        struct.pack_into("!H", data, tcp, guest_port + 1)
    else:
        data[tcp + 13] |= {"reset": 4, "early_fin": 1, "new_syn": 2}[fault]
    path.write_bytes(data)
    result = changed(copy)
    a, b = result.flows
    assert not a.ok and b.ok
    assert result.answers.ok
    assert {"reset": "RST 1", "early_fin": "early or incomplete close",
            "gap": "holes 0/1 B", "port": "sequence gap",
            "new_syn": "new SYN"}[fault] in a.detail


def test_truncated_packet(copy):
    path = copy / "packets.pcap"
    path.write_bytes(path.read_bytes()[:-1])
    result = changed(copy)
    assert not result.packet_gap.ok
    assert "short packet" in result.packet_gap.detail


def test_two_flows_pooled_by_packet_time():
    folder = count.RESULTS / "rented-2/b-3/judged/3-panic"
    records = list(tcp_headers((folder / "packets.pcap").read_bytes()))
    times = sorted(t for t, source, _, n in records if source == records[1][1] and n > 0)
    longest = max(b - a for a, b in pairwise(times))
    result = count.analyze(folder)
    assert result.packet_gap.label == f"{longest / 1_000_000:.3f}"
    assert result.verdict == "WENT ON"
    assert "overlap 0/92 B" in result.flows[1].detail
    assert result.answers.ok


def test_reboot_with_full_length():
    result = count.rented(count.RESULTS / "rented-controls-2/d-no-capture")
    assert result.verdict == "BEGAN ANEW"
    assert result.disk.ok and not result.answers.ok and not result.clock.ok
    assert all(flow.label == "RST" for flow in result.flows)


def test_wrap_overlap_and_reordering():
    def packet(seq, size, flags=0):
        return count.Packet(0, (), (), seq, 0, flags, size)

    sent = [packet(2**32 - 3, 0, 2), packet(1, 2), packet(2**32 - 2, 3), packet(1, 2)]
    assert count.coverage(sent, []) == count.Coverage(holes=0, overlap=2, content=5)


def ended_with(monkeypatch, *folders):
    monkeypatch.setattr("sys.argv", ["count.py", "--table", *map(str, folders)])
    return count.main()


def test_a_round_that_it_cannot_decide_ends_with_1(copy, monkeypatch):
    change_log(copy, "guest", lambda rows: rows.pop(10))
    changed(copy)
    assert ended_with(monkeypatch, SOURCE, copy) == 1


def test_the_eight_rounds_end_with_0(monkeypatch):
    # In five of them the machine began anew. That is an answer too.
    assert ended_with(monkeypatch) == 0
