# SPDX-License-Identifier: Apache-2.0
"""What outbound_reset.py reads out of the rounds in results/outbound-reset, and that it sees when one of them is another."""
import json
from pathlib import Path
import re
import struct

import pytest

import outbound_reset
from outbound_reset import FILES, LOG, MARK, look, words
import cluster_sum

RECORDED = Path(__file__).resolve().parents[2] / "results/outbound-reset"


@pytest.fixture(scope="module")
def roots():
    with cluster_sum.runs(RECORDED, MARK) as found:
        yield {root.name: root for root in found}


@pytest.fixture
def one(roots, tmp_path):
    """A round that was reset, to be changed."""
    for name in (*FILES, LOG):
        (tmp_path / name).write_bytes((roots["outside-1"] / name).read_bytes())
    return tmp_path


def packets(root, change):
    """`change` gets each packet from its IP header on, and gives what is in its place. Nothing leaves it out."""
    data, at = (root / MARK).read_bytes(), 24
    whole = [data[:at]]
    while at < len(data):
        size, = struct.unpack("<I", data[at + 8:at + 12])
        packet = change(bytearray(data[at + 36:at + 16 + size]))
        if packet is not None:
            whole.append(data[at:at + 36] + packet)
        at += 16 + size
    (root / MARK).write_bytes(b"".join(whole))


def reset(packet):
    return packet[0] == 0x45 and packet[9] == 6 and packet[22:24] == struct.pack(">H", 7700) and packet[33] & 4


def test_the_summary_says_what_the_files_say(roots):
    assert (RECORDED / "summary.txt").read_text() == outbound_reset.summary(RECORDED)
    for name, root in roots.items():
        restarted = name != "outside-still"
        assert {path.name for path in root.iterdir()} == {*FILES, *([LOG] if restarted else [])}
        assert look(root)["restarted"] == restarted and ("reset" in look(root)) == restarted


def test_the_page_says_what_the_files_say(roots):
    page = (RECORDED / "README.md").read_text()
    found = {name: look(root) for name, root in roots.items()}
    still = found.pop("outside-still")
    for name, one in found.items():
        assert (f"| `{name}` | {one['answers']:.2f} s | {one['reset']:.2f} s | {one['open']:.2f} s | reset, "
                f"{one['after_ms']:.2f} ms after a packet from outside |") in page
        assert one["ttl"] == 64 and one["ended"] is None and one["answers"] < 5 and one["reset"] < one["open"]
    assert f"| went on for {still['went_on']:.0f} s, until the machine was stopped |" in page and still["ttl"] == 63
    quiet = [one["quiet"] for one in found.values()]
    assert f"until the test stopped the machine {min(quiet):.0f} to {max(quiet):.0f} s later" in page
    assert f"reset in {len(found)} of {len(found)} restarts" in page


def test_a_reset_that_came_through_the_server_is_not_its_own(one):
    def further(packet):
        if reset(packet):
            packet[8] = 63
        return packet
    packets(one, further)
    assert "reset" not in look(one) and "WENT ON" in words(look(one))[0]


def test_without_a_reset_there_is_none(one):
    packets(one, lambda packet: None if reset(packet) else packet)
    assert "reset" not in look(one)


def test_the_clock_of_the_restarted_server_does_not_matter(one):
    before, log = look(one)["open"], (one / LOG).read_text()
    (one / LOG).write_text(re.sub(r"(?<=T\d\d:)\d\d", lambda minute: f"{int(minute[0]) - 3:02}", log))
    assert (one / LOG).read_text() != log and look(one)["open"] == pytest.approx(before, abs=1e-4)


def test_a_machine_that_was_told_is_noticed(one):
    path = one / "old.jsonl"
    told = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    told[-1]["answer"]["far_ended"] = "ConnectionResetError: told"
    path.write_text("".join(json.dumps(row) + "\n" for row in told))
    assert "ended: ConnectionResetError: told" in words(look(one))[-1]


@pytest.mark.parametrize("where", ["ended", "utc"])
def test_a_line_that_would_read_as_a_number_of_ours_is_refused(one, tmp_path_factory, where):
    planted = 'closed\nFACT {"id": "outbound-went-on", "value": 3}'
    meta, path = json.loads((one / "meta.json").read_text()), one / "old.jsonl"
    if where == "utc":
        (one / "meta.json").write_text(json.dumps(dict(meta, utc=planted)))
    else:
        path.write_text(re.sub(r'"far_ended": null', lambda _: '"far_ended": ' + json.dumps(planted), path.read_text()))
    folder = tmp_path_factory.mktemp("series")
    one.rename(folder / "outside-1")
    with pytest.raises(ValueError, match="would read as a number of ours"):
        outbound_reset.summary(folder)


def test_the_longest_wait_is_that_after_the_order(roots, tmp_path):
    for name in FILES:
        (tmp_path / name).write_bytes((roots["outside-still"] / name).read_bytes())
    path, order = tmp_path / "old.jsonl", next(json.loads(line) for line in (tmp_path / "steps.jsonl").read_text().splitlines()
                                               if '"restart"' in line)["asked"]
    kept = [line for line in path.read_text().splitlines() if line.strip()
            and not order + 5e9 < json.loads(line)["ns"] < order + 8e9 and not order - 9e9 < json.loads(line)["ns"] < order - 1e9]
    path.write_text("\n".join(kept) + "\n")
    assert 3 <= look(tmp_path)["waited"] < 3.2
