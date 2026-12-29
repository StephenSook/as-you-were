"""Compare the published charts with both counts. Damage only temporary excerpts."""
import html
import json
import lzma
import os
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest

import hundred

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECORDED = ROOT / "results/hundred/hundred-1"
NS = 10**9


def packet_file(source, replies, lost):
    """Keep the real handshake. Adjust byte positions for the shorter logs."""
    with lzma.open(source) as packed:
        records = packed.read(1024)
    at = 24
    for i in range(6):
        _, _, kept, _ = struct.unpack_from("<4I", records, at)
        if i == 3:
            result = bytearray(records[:at])
        header = bytearray(records[at + 16:at + 16 + kept])
        at += 16 + kept
    assert header[33] == 24
    seq, = struct.unpack_from(">I", header, 24)
    for moment, reply in replies:
        size = len(reply) + 1 if reply else 0
        if not reply:
            assert lost
            header[33] = 4  # reset
        length = len(header) + size
        struct.pack_into(">H", header, 2, length)
        struct.pack_into(">I", header, 24, seq % 2**32)
        seq += size
        result.extend(struct.pack("<4I", *divmod(moment, NS), len(header), length))
        result.extend(header)
    return result


@cache
def windows(name):
    """Keep three real replies on each side of a silence, in order."""
    with lzma.open(RECORDED / f"{name}.txt.xz") as log:
        lines = log.read().splitlines()
    landed = [int(line.split(b" ", 2)[1]) for line in lines]
    found = [lines[i - 3:i + 3] for i, (a, b) in enumerate(pairwise(landed), 1)
             if b - a > LONG * 10**6]
    assert len(found) == TARGET
    return found


def make_run(folder, rounds, loss=None, delay=0):
    """Join the first N excerpts, removing idle time and renumbering both logs."""
    folder.mkdir()
    panics = (RECORDED / "panics.txt").read_text().splitlines()[:rounds]
    offsets = []
    order = []
    for i, row in enumerate(panics):
        before, seen, server = row.split()
        at = NS + i * 4 * NS + (delay if i else 0)
        offsets.append(at - int(before))
        order.append(f"{at} {int(seen) + offsets[-1]} {server}\n")
    (folder / "panics.txt").write_bytes("".join(order).encode())
    with lzma.open(RECORDED / "numbers.txt.xz") as disk:
        start = disk.readline()
    own = []
    for name in ("asks", "listens"):
        replies = []
        log = []
        lost = name == loss or loss == "both"
        previous = NS // 4
        for i, offset in enumerate(offsets):
            for j, row in enumerate(windows(name)[i]):
                if lost and i == rounds - 1 and j >= 3:
                    break
                _, came, _, _, _, tail = row.decode().split(" ", 5)
                moment = int(came) + offset
                if i == 0 and j >= 3:
                    moment += delay
                n = len(log) + 1
                line = f"{n} {n} {tail}"
                own.append((moment, ("say " if name == "listens" else "") + line))
                log.append(f"{previous} {moment} {n} {line}\n")
                replies.append((moment, line))
                previous = moment
        if lost or name == "listens":
            end = "ConnectionResetError: connection reset by peer" if lost else "stopped"
            clock = previous + NS
            log.append(f"{previous} {clock} {len(log) + 1} {end}\n")
            replies.append((clock, "" if lost else end))
        (folder / f"{name}.txt").write_bytes("".join(log).encode())
        (folder / f"{name}.pcap").write_bytes(packet_file(RECORDED / f"{name}.pcap.xz", replies, lost))
    with lzma.open(folder / "numbers.txt.xz", "wb", preset=0) as disk:
        disk.write(start + "".join(line + "\n" for _, line in sorted(own)).encode())


LARGE = ("hundred.svg", "hundred-narrow.svg")
STRIPS = ("hundred-strip.svg", "hundred-strip-narrow.svg")
NAMES = LARGE + STRIPS
ORDERS = (ROOT / "results/hundred/orders.txt").read_text(encoding="utf-8")
TARGET = len(re.findall(r"\d+ [AB] +\d+ s p[01]", ORDERS))
LONG = int(re.search(r"more than (\d+) ms of its own", ORDERS)[1])
BUILD = re.search(r"The build is (\w+)", ORDERS)[1][:12]
DAY = re.search(r"night to (.+?), from", ORDERS)[1]
NIGHT = "the rest did not fit into the night"


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    parent = tmp_path_factory.mktemp("series")
    for name, n, lost in [("short", 3, None), ("night", 88, None), ("loss", 63, "listens")]:
        make_run(parent / name, n, lost)
    make_run(parent / "outlier", 12, delay=150 * NS)
    return parent


def svg(data):
    return ET.fromstring(data.replace(b' xmlns="http://www.w3.org/2000/svg"', b""))


def numbers(words):
    return re.findall(r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?", words)


def counted():
    """Use the two independent reports, never the renderer, for expected values."""
    lines = (RECORDED / "rounds.txt").read_text().splitlines()
    assert len(lines) == TARGET
    pairs = []
    for i, row in enumerate(lines, 1):
        match = re.match(r" *(\d+) [AB] +panic .+?, silent ([\d,]+) and ([\d,]+) ms,", row)
        assert match and int(match[1]) == i
        pairs.append([int(v.replace(",", "")) for v in match.group(2, 3)])
    report = (RECORDED / "second-count.txt").read_text()
    assert report.splitlines()[-1] == "HELD"
    extras = []
    for name, column in zip(("asks", "listens"), zip(*pairs), strict=True):
        count = report.split(f"The connection that {name}:")[1].splitlines()[1]
        waits = sorted(column)
        middle = (waits[(TARGET - 1) // 2] + waits[TARGET // 2] + 1) // 2
        assert f"{TARGET} silences at a panic, from {min(waits):,} to {max(waits):,} ms, the middle {middle:,}." in count
        extras.append(int(re.search(rf"and (\d+) of them were over {LONG} ms", count)[1]))
    return pairs, extras


def independent(folder):
    """Assign gaps to panics by walking the replies, without calling either counter."""
    if folder == RECORDED:
        return counted()
    panics = [tuple(map(int, row.split()[:2])) for row in (folder / "panics.txt").read_text().splitlines()]
    times = [[None, None] for _ in panics]
    others = [0, 0]
    for side, file in enumerate(("asks.txt", "listens.txt")):
        rows = [line.split() for line in (folder / file).read_text().splitlines()]
        landed = [int(row[1]) for row in rows if row[3].isdigit()]
        for a, b in pairwise(landed):
            amount = b - a
            if amount <= LONG * 10**6:
                continue
            for i, (before, seen) in enumerate(panics):
                if a - NS <= seen and before <= b and times[i][side] is None:
                    times[i][side] = (amount + 500_000) // 10**6
                    break
            else:
                others[side] += 1
        if rows[-1][3].endswith("Error:"):
            assert times[-1][side] is None
            times[-1][side] = "lost"
    assert times and all(None not in pair for pair in times)
    return times, others


def axis_top(pairs):
    vals = sorted(x for pair in pairs for x in pair if x != "lost")
    if not vals:
        return 0
    twice_middle = vals[(len(vals) - 1) // 2] + vals[len(vals) // 2]
    peak = vals[-1] if 2 * vals[-1] <= 5 * twice_middle else twice_middle
    unit = 2
    while unit * 50 <= peak:
        unit *= 10
    return peak + (-peak % unit)


def check_summary(root, pairs):
    """Find the middle two entries by index, including the same entry twice for an odd count."""
    lines = [t.text for t in root.findall("text")]
    start = lines.index("Least / middle / most in ms")
    for i, name in enumerate(("asks", "listens")):
        waits = sorted(pair[i] for pair in pairs if pair[i] != "lost")
        expected = "no completed silences"
        if waits:
            # A half goes up, as in the counts beside the picture.
            middle = (waits[(len(waits) - 1) // 2] + waits[len(waits) // 2] + 1) // 2
            expected = f"{waits[0]:,} / {middle:,} / {waits[-1]:,}"
        line = f"{name}  {expected}"
        assert lines[start + 1 + i] == line
        assert line in root.findtext("desc")
    return numbers(" ".join(lines[start + 1:start + 3]))


def verify(data, folder):
    """Check every number in the text, titles and description, plus the actual bar positions."""
    root = svg(data)
    pairs, extras = independent(folder)
    groups = root.findall("g")
    assert len(groups) == len(pairs)
    high = axis_top(pairs)
    ticks = [item for item in root.findall("text") if item.get("class") == "axis"]
    repeats = sum(item.text == "0" for item in ticks)
    for name in ("asks", "listens"):
        assert name in root.findtext("title") and name in root.findtext("desc")
        assert sum(t.text == name for t in root.findall("text")) == repeats + 1
        assert all(name in g.findtext("title") for g in groups)
    assert "took turns" in root.findtext("desc")
    assert repeats and [t.text for t in ticks] == (["0", f"{high // 2:,}", f"{high:,}"] if high else ["0"]) * repeats
    if high:
        height = float(ticks[0].get("y")) - float(ticks[2].get("y"))
        assert height > 0

    for i, (group, pair) in enumerate(zip(groups, pairs, strict=True), 1):
        assert int(group.get("data-round")) == i
        labels = group.findall("text")
        assert [node.text for node in labels] == [str(i), *map(str, pair)]
        assert len({node.get("x") for node in labels}) == 1
        assert numbers(group.findtext("title")) == [str(i)] + [f"{v:,}" for v in pair if v != "lost"]
        bars = group.findall("rect")
        values = [v for v in pair if v != "lost"]
        assert len(bars) == len(values)
        for bar, value in zip(bars, values):
            assert float(bar.get("height")) == pytest.approx(height * min(value, high) / high, abs=0.001)
            assert float(bar.get("y")) + float(bar.get("height")) == pytest.approx(
                min((float(t.get("y")) for t in ticks if t.text == "0"),
                    key=lambda y: abs(y - float(labels[0].get("y"))))
                - (4 if root.get("width") == "375" else 5), abs=0.01)
        arrows = [p for p in group.findall("path") if p.get("fill")]
        assert len(arrows) == sum(v > high for v in values)
    header = [len(pairs)] + ([TARGET] if len(pairs) < TARGET or "lost" in pairs[-1] else [])
    assert numbers(root.findtext("title")) == list(map(str, header))
    peak = next(t.text for t in root.findall("text") if t.text.startswith(("Longest", "No silence")))
    footer = [*check_summary(root, pairs), f"{LONG:,}", *(f"{v:,}" for v in extras), *numbers(BUILD), *numbers(DAY)]
    assert numbers(root.findtext("desc")) == numbers(peak) + footer
    rest = [t.text for t in root.findall("text") if t not in ticks]
    clipped = any(v > high for pair in pairs for v in pair if v != "lost")
    expected = [*map(str, header), *numbers(peak), *([f"{high:,}"] if clipped else []), *footer]
    assert numbers(" ".join(rest)) == expected


@pytest.fixture(scope="module")
def played():
    return hundred.read_series()


def test_counts_and_both_peaks_on_every_published_picture(played):
    pairs, _ = counted()
    asks, listens = map(max, zip(*pairs))
    crash = pairs.index([asks, listens]) + 1
    assert played.context == f"build {BUILD} on {DAY} UTC"
    for name in NAMES:
        data = hundred.picture(played, "narrow" in name, "strip" in name)
        assert data == (ROOT / "docs/pictures" / name).read_bytes()
        root = svg(data)
        words = " ".join(t.text for t in root.findall("text"))
        assert f"Both connections stayed open through {TARGET} crashes." in words
        assert f"Longest at crash {crash} | asks {asks:,} ms | listens {listens:,} ms" in words
        for label in (f"Build {BUILD} on {DAY} UTC.", "Two virtual servers on one computer",
                      "A planned move followed each crash."):
            assert label in words and label in root.findtext("desc")
        assert "planned build" not in words.lower() and "made-up" not in words


def test_halves_round_up():
    assert hundred.milliseconds(1_636_500_000) == 1637
    assert hundred.summary_line("listens", [1636, 1637]) == "listens  1,636 / 1,637 / 1,637"


SERIES = [("recorded", ""), ("short", "practice"), ("loss", ""), ("night", NIGHT), ("outlier", "practice")]


@pytest.mark.parametrize("name,reason", SERIES)
def test_every_number_and_bar(samples, played, name, reason):
    folder = RECORDED if name == "recorded" else samples / name
    run = played if folder == RECORDED else hundred.read_series(folder, reason)
    for narrow in (False, True):
        verify(hundred.picture(run, narrow), folder)


@pytest.mark.parametrize("name,reason", SERIES)
def test_strip_shows_every_wait_from_zero(samples, played, name, reason):
    folder = RECORDED if name == "recorded" else samples / name
    run = played if folder == RECORDED else hundred.read_series(folder, reason)
    pairs, _ = independent(folder)
    peak = max(v for pair in pairs for v in pair if v != "lost")
    for narrow in (False, True):
        data = hundred.picture(run, narrow, strip=True)
        root = svg(data)
        full = svg(hundred.picture(run, narrow))
        assert int(root.get("width")) == (375 if narrow else 1200)
        assert 0 < int(root.get("height")) <= (520 if narrow else 460)
        assert root.findtext("title") == full.findtext("title")
        assert [t.text for t in root.findall("text") if "head" in t.get("class")] == [
            t.text for t in full.findall("text") if "head" in t.get("class")]
        words = [t.text for t in root.findall("text")]
        assert "asks" in words and "listens" in words and "Silence in ms" in words
        note = " ".join(t.text for t in root.findall('text[@class="note"]'))
        assert "virtual servers on one computer took turns" in note
        assert numbers(note) == numbers(run.context)
        longest = next(t for t in words if t.startswith("Longest"))
        assert longest in root.findtext("desc")
        for side, column in zip(("asks", "listens"), zip(*pairs), strict=True):
            wait = max(v for v in column if v != "lost")
            assert f"{side} {wait:,} ms" in longest

        ticks = root.findall('text[@class="axis"]')
        zeroes = [float(t.get("y")) - (4 if narrow else 5) for t in ticks if t.text == "0"]
        assert len(zeroes) == (2 if narrow else 1)
        high = max(int(t.text.replace(",", "")) for t in ticks)
        assert high >= peak
        # The scale is fixed. Only a silence that does not fit makes it higher.
        assert (high == 4000) == (peak <= 4000)
        if high == 4000:
            assert [t.text for t in ticks] == ["0", "1,000", "2,000", "3,000", "4,000"] * len(zeroes)
        assert all(t.text == f'{int(t.text.replace(",", "")):,}' for t in ticks)
        height = float(ticks[0].get("y")) - float(next(t for t in ticks if t.text == f"{high:,}").get("y"))
        assert height > 0
        groups = root.findall("g")
        original = full.findall("g")
        assert len(groups) == len(original) == len(pairs)
        for i, (group, pair) in enumerate(zip(groups, pairs, strict=True)):
            assert int(group.get("data-round")) == i + 1
            assert [t.text for t in group.findall("text")] in ([], [str(i + 1)])
            assert group.findtext("title") == original[i].findtext("title")
            bars = group.findall("rect")
            waits = [v for v in pair if v != "lost"]
            assert len(bars) == len(waits)
            for bar, wait in zip(bars, waits, strict=True):
                h = float(bar.get("height"))
                assert h == pytest.approx(height * wait / high, abs=0.001)
                assert float(bar.get("y")) + h == pytest.approx(zeroes[i * len(zeroes) // len(pairs)], abs=0.01)


def test_the_published_strip_has_the_scale_of_the_real_server():
    """Both hundreds on the two pages behind the front page: the same numbers on the axis, and the same height for them."""
    for end in ("", "-narrow"):
        found = []
        for name in ("hundred-strip", "hundred-real"):
            ticks = svg((ROOT / f"docs/pictures/{name}{end}.svg").read_bytes()).findall('text[@class="axis"]')
            zero = float(ticks[0].get("y"))
            found.append([(t.text, zero - float(t.get("y"))) for t in ticks[:5]])
        strip, real = found
        assert [text for text, _ in strip] == [text for text, _ in real] == ["0", "1,000", "2,000", "3,000", "4,000"]
        assert [y for _, y in strip] == pytest.approx([y for _, y in real], abs=0.01) and strip[4][1] > 100


def test_change_one_silence(played, tmp_path):
    make_run(tmp_path / "changed", TARGET)
    path = tmp_path / "changed/asks.txt"
    lines = path.read_bytes().splitlines()
    # Move the last line that came before the first crash, and the request it triggered.
    came = lines[2].split()[1]
    earlier = str(int(came) - 12_000_000).encode()
    lines[2] = lines[2].replace(came, earlier, 1)
    lines[3] = lines[3].replace(came, earlier, 1)
    path.write_bytes(b"\n".join(lines) + b"\n")
    second = hundred.read_series(path.parent)
    assert second.listens.gaps == played.listens.gaps
    assert second.asks.gaps == [played.asks.gaps[0] + 12_000_000, *played.asks.gaps[1:]]
    pairs, _ = counted()
    pairs[0][0] += 12
    for narrow in (True, False):
        for strip in (True, False):
            groups = svg(hundred.picture(second, narrow, strip)).findall("g")
            assert len(groups) == TARGET
            for group, (asks, listens) in zip(groups, pairs, strict=True):
                assert f"asks {asks:,} ms, listens {listens:,} ms" in group.findtext("title")
                if not strip:
                    assert [t.text for t in group.findall("text")[1:]] == [str(asks), str(listens)]


@pytest.mark.parametrize("lost,n", [
    ("asks", 63), ("listens", 63), ("both", 63), ("both", 1), ("asks", 1), ("asks", TARGET),
])
def test_loss_is_first_and_at_the_last_crash(tmp_path, lost, n):
    folder = tmp_path / "loss"
    make_run(folder, n, lost)
    run = hundred.read_series(folder)
    for narrow in (True, False):
        data = hundred.picture(run, narrow)
        verify(data, folder)
        root = svg(data)
        words = " ".join(t.text for t in root.findall("text") if "head" in t.get("class"))
        assert f"lost at crash {n} of {TARGET}." in words
        assert [name for name in ("asks", "listens") if name in words] == (
            ["asks", "listens"] if lost == "both" else [lost])
        assert root.findall("text")[0].get("class") == "head lost"
        groups = root.findall("g")
        assert [g.get("data-round") for g in groups if g.find('path[@stroke="var(--loss)"]') is not None] == [str(n)]
        assert "--loss:#D63F2A" in root.findtext("style") and "--loss:#FF6B57" in root.findtext("style")
        assert len(groups[-1].findall('text[@class="lost"]')) == (2 if lost == "both" else 1)
        strip = svg(hundred.picture(run, narrow, strip=True))
        assert strip.findall("text")[0].get("class") == "head lost"
        assert strip.findtext("title") == root.findtext("title")
        final = strip.findall("g")[-1]
        assert final.get("data-round") == str(n)
        assert len(final.findall('path[@stroke="var(--loss)"]')) == (2 if lost == "both" else 1)
        assert final.findtext('text[@class="round lost"]') == str(n)
        if n == 1 and lost == "both":
            assert not final.findall("rect")
            assert "No silence ended" in strip.findtext("desc")


def test_loss_after_a_completed_silence_keeps_it_in_the_summary(tmp_path):
    folder = tmp_path / "late"
    make_run(folder, 2)
    pairs, _ = independent(folder)
    path = folder / "asks.txt"
    _, came, number, _ = path.read_text().splitlines()[-1].split(" ", 3)
    with path.open("ab") as log:
        log.write(f"{came} {int(came) + NS} {int(number) + 1} ConnectionResetError: reset\n".encode())
    run = hundred.read_series(folder)
    assert run.asks.lost and run.asks.gaps[-1] is not None
    for narrow in (True, False):
        check_summary(svg(hundred.picture(run, narrow)), pairs)


def test_early_stop_needs_a_reason(samples, tmp_path, capsys):
    args = [str(samples / "night"), "--to", str(tmp_path)]
    for reason in ([], ["--reason", "   "]):
        assert hundred.main(args + reason) == 1
        assert "--reason" in capsys.readouterr().err
        assert not any(tmp_path.iterdir())
    assert hundred.main(args + ["--reason", NIGHT]) == 0
    for name in NAMES:
        root = svg((tmp_path / name).read_bytes())
        text = " ".join(node.text for node in root.findall("text"))
        assert text.startswith(f"88 of {TARGET}") and NIGHT in text
        assert "lost" not in text


@pytest.mark.parametrize("control,why", [
    ("control-second", "another start"), ("control-network", "ports changed"), ("trial", "panics.txt is empty"),
])
def test_controls_are_refused_even_with_a_reason(control, why, tmp_path, capsys):
    assert hundred.main([str(RECORDED.with_name(f"hundred-1-{control}")), "--to", str(tmp_path), "--reason", "practice"]) == 1
    assert why in capsys.readouterr().err
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("file,change", [
    ("panics.txt", lambda b: b.replace(b" A", b" B", 1)),
    ("panics.txt", lambda b: b"0 1 A\n" + b.split(b"\n", 1)[1]),
    ("asks.txt", lambda b: b.replace(b" 1 1 1 ", b" 1 2 1 ", 1)),
    ("asks.txt", lambda b: b.split(b"\n", 1)[1]),
    ("listens.txt", lambda b: b[:b.rfind(b"\n", 0, -1) + 1]),
    ("numbers.txt.xz", lambda b: b[:-2]),
    ("numbers.txt.xz", lambda b: lzma.compress(lzma.decompress(b).replace(b"say 1 ", b"say 2 ", 1))),
    ("asks.pcap", lambda b: b[:-1]),
    ("listens.pcap", lambda b: b[:24]),
])
def test_broken_recording_leaves_existing_files_alone(tmp_path, capsys, file, change):
    folder = tmp_path / "run"
    make_run(folder, 3)
    path = folder / file
    before = path.read_bytes()
    path.write_bytes(change(before))
    assert before != path.read_bytes()
    for name in NAMES:
        (tmp_path / name).write_bytes(b"existing")
    assert hundred.main([str(folder), "--reason", "practice", "--to", str(tmp_path)]) == 1
    assert file.removesuffix(".xz") in capsys.readouterr().err
    assert all((tmp_path / name).read_bytes() == b"existing" for name in NAMES)


def test_missing_packet_in_the_middle_and_retransmission(tmp_path):
    folder = tmp_path / "run"
    make_run(folder, 3)
    path = folder / "asks.pcap"
    raw = path.read_bytes()
    at = 24
    for _ in range(5):  # Skip the handshake and the first two replies.
        at += 16 + struct.unpack_from("<I", raw, at + 8)[0]
    end = at + 16 + struct.unpack_from("<I", raw, at + 8)[0]
    path.write_bytes(raw[:end] + raw[at:])  # same bytes twice
    assert hundred.read_series(folder, "practice").rounds == 3
    path.write_bytes(raw[:at] + raw[end:])  # same last sequence number but a hole
    with pytest.raises(hundred.draw.Refused, match="asks.pcap"):
        hundred.read_series(folder, "practice")


def test_loss_with_bytes_still_in_flight(tmp_path):
    folder = tmp_path / "run"
    make_run(folder, 63, "listens")
    path = folder / "listens.txt"
    lines = path.read_text().splitlines()
    # The machine wrote a last line and the packet came, but the caller saw a reset first.
    asked, _, number, _ = lines.pop(-2).split(" ", 3)
    _, came, _, error = lines[-1].split(" ", 3)
    lines[-1] = f"{asked} {came} {number} {error}"
    path.write_bytes(("\n".join(lines) + "\n").encode())
    series = hundred.read_series(folder)
    assert series.listens.lost and series.listens.gaps[-1] is None
    verify(hundred.picture(series, False), folder)


@pytest.mark.parametrize("extra_ns,count", [(0, 0), (1, 1)])
def test_wait_between_crashes_does_not_replace_a_crash(tmp_path, extra_ns, count):
    folder = tmp_path / "practice"
    make_run(folder, 2)
    pairs, others = independent(folder)
    path = folder / "asks.txt"
    lines = path.read_text().splitlines()
    shift = LONG * 10**6 + extra_ns - (int(lines[1].split()[1]) - int(lines[0].split()[1]))
    _, came, rest = lines[0].split(" ", 2)
    lines[0] = f"0 {int(came) - shift} {rest}"
    path.write_bytes(("\n".join(lines) + "\n").encode())
    series = hundred.read_series(folder, "practice")
    assert series.asks.other == count + others[0]
    assert independent(folder)[0] == pairs
    verify(hundred.picture(series, True), folder)


def test_plan_is_labelled_and_only_the_caption_can_be_overridden(samples):
    folder = samples / "night"
    build = re.search(r"The build is (\w+)", ORDERS)[1]
    day = re.search(r"^Written ([0-9-]+)", ORDERS, re.M)[1]
    planned = hundred.read_series(folder, NIGHT)
    actual = hundred.read_series(folder, NIGHT, build=build, day=day)
    assert "planned build" in planned.context
    assert actual.context == f"build {build[:12]} on {day} UTC"
    assert actual.result() == planned.result()
    assert (actual.asks, actual.listens) == (planned.asks, planned.listens)
    with pytest.raises(hundred.draw.Refused, match="--date"):
        hundred.read_series(folder, NIGHT, build=build)


def test_strip_shows_confirmed_build_and_keeps_long_reason_in_title(samples):
    build = re.search(r"The build is (\w+)", ORDERS)[1]
    day = re.search(r"^Written ([0-9-]+)", ORDERS, re.M)[1]
    reason = " ".join([NIGHT] * 8)
    run = hundred.read_series(samples / "night", reason, build=build, day=day)
    for narrow in (False, True):
        root = svg(hundred.picture(run, narrow, strip=True))
        assert reason in root.findtext("title")
        note = root.findall('text[@class="note"]')[-1].text
        assert f"Build {build[:12]}" in note and f"{day} UTC" in note and "planned" not in note
        assert any(t.text.endswith("...") for t in root.findall("text"))


def test_mismatched_console_rejects_the_run(tmp_path):
    folder = tmp_path / "with-consoles"
    make_run(folder, 3)
    record = b"Kernel panic - not syncing: sysrq triggered crash\nend Kernel panic - not syncing\n"
    (folder / "console-A.txt").write_bytes(record * 2)
    (folder / "console-B.txt").write_bytes(record)
    assert hundred.read_series(folder, "practice").rounds == 3
    for wrong in record * 2, b"":
        (folder / "console-B.txt").write_bytes(wrong)
        with pytest.raises(hundred.draw.Refused, match="console-B.txt"):
            hundred.read_series(folder, "practice")


def test_check_reads_all_four_files_byte_for_byte(played, tmp_path, monkeypatch, capsys):
    # Reuse the complete parse for the seven comparisons. Only the output files change.
    def already_read(folder, reason, example, build, day):
        assert (folder, reason, example, build, day) == (RECORDED, "", False, None, None)
        return played

    monkeypatch.setattr(hundred, "read_series", already_read)
    monkeypatch.setattr(hundred, "ROOT", tmp_path)
    target = tmp_path / "docs/pictures"
    assert hundred.main(["--check"]) == 1
    assert not target.exists()
    assert hundred.main([]) == 0
    assert hundred.main(["--check"]) == 0
    capsys.readouterr()
    for name in NAMES:
        path = target / name
        before = path.read_bytes()
        assert before == (ROOT / "docs/pictures" / name).read_bytes()
        path.write_bytes(before[:-1] + b" ")
        assert hundred.main(["--check"]) == 1
        assert name in capsys.readouterr().err
        assert path.read_bytes() == before[:-1] + b" "
        path.write_bytes(before)


def luminance(rgb):
    def linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return sum(k * linear(int(c) / 255) for c, k in zip(numbers(rgb), (0.2126, 0.7152, 0.0722), strict=True))


def measure(pictures, tmp_path):
    """Use real font metrics, including the condensed heading."""
    try:
        chrome = hundred.draw.browser()
    except hundred.draw.Refused as exc:
        if "CI" in os.environ:
            pytest.fail(str(exc))
        pytest.skip(str(exc))
    page = tmp_path / "test.html"
    script = """
    <script>
    document.fonts.ready.then(() => {
      const result = [];
      const rules = [...document.styleSheets].flatMap(s => [...s.cssRules]).filter(r => r instanceof CSSMediaRule);
      for (const dark of [false, true]) {
        for (const rule of rules) rule.media.mediaText = dark ? "all" : "not all";
        for (const svg of document.querySelectorAll("svg")) {
          const boxes = [...svg.querySelectorAll("text")].map(t => {
            const b = t.getBBox();
            return [t.textContent, b.x, b.y, b.x+b.width, b.y+b.height, getComputedStyle(t).fill];
          });
          result.push([dark, getComputedStyle(svg.querySelector("rect")).fill, boxes]);
        }
      }
      const report = document.createElement("pre");
      report.textContent = JSON.stringify(result);
      document.body.replaceChildren(report);
    });
    </script>"""
    page.write_text("<!doctype html><body>" + "".join(p.decode() for p in pictures) + script, encoding="utf-8")
    report = tmp_path / "measured.html"
    with report.open("wb") as out:
        hundred.draw.browse(chrome, "--virtual-time-budget=5000", "--dump-dom", page.as_uri(),
                            stdout=out, stderr=subprocess.DEVNULL, timeout=30)
    found = re.search(r"<pre>(.+)</pre>", report.read_text(encoding="utf-8"))
    assert found, "the browser did not return the measured boxes"
    return json.loads(html.unescape(found[1]))


def test_text_boxes_and_contrast_in_both_themes(samples, played, tmp_path):
    runs = [played, hundred.read_series(samples / "loss"),
            hundred.read_series(samples / "night", NIGHT), hundred.read_series(samples / "short", "practice"),
            hundred.read_series(samples / "outlier", "the host had < 1 GiB of memory & ran out of time")]
    pictures = [hundred.picture(s, narrow, strip) for s in runs for narrow in (False, True) for strip in (False, True)]
    reports = measure(pictures, tmp_path)
    assert len(reports) == 2 * len(pictures)
    for (dark, paper, boxes), data in zip(reports, pictures * 2, strict=True):
        root = svg(data)
        assert len(boxes) == len(list(root.iter("text"))) > 0
        assert (luminance(paper) < 0.5) == dark
        width, height = map(int, (root.get("width"), root.get("height")))
        for i, (words, left, top, right, bottom, color) in enumerate(boxes):
            assert 0 <= left < right <= width and 0 <= top < bottom <= height, (width, boxes[i])
            lo, hi = sorted((luminance(paper), luminance(color)))
            assert (hi + 0.05) / (lo + 0.05) >= 4.5, (dark, words, paper, color)
            for other, x, y, x2, y2, _ in boxes[:i]:
                assert right <= x or x2 <= left or bottom <= y or y2 <= top, (width, words, other, boxes[i])
