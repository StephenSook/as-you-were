# SPDX-License-Identifier: Apache-2.0
"""The page of the machine whose monitor alone was killed, against its files."""
from datetime import datetime
from pathlib import Path
import re

HERE = Path(__file__).resolve().parents[2] / "results/monitor-killed"
PAGE = " ".join((HERE / "README.md").read_text().split())
YES = "protected against a crash of this server's Linux: yes"


def text(name):
    return (HERE / name).read_text()


def clock(said):
    """Seconds of the day of a time such as 03:28:35.848 or 03:28:40."""
    hours, minutes, seconds = said.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def looks():
    """Each look of the 60 s: its time, the phase and what was wanted, and which monitor held the machine's folder."""
    found = re.findall(r"^at (\d\d:\d\d:\d\d) holder: ?(.*)\n\{\"phase\":\"(\w+)\",\"wanted\":\"(\w+)\"", text("sixty.txt"), re.M)
    return [(clock(at), phase, wanted, holder) for at, holder, phase, wanted in found]


def worker(words):
    """The time of the worker's first line about the machine that holds these words."""
    line, = [line for line in text("after-sixty.txt").splitlines() if words in line][:1]
    return re.search(r"T(\d\d:\d\d:\d\d\.\d+)Z", line)[1]


def test_it_was_written_down_before_it_was_played():
    written = re.match(r"written (\S+ \S+) UTC, before the play\n", text("expected.txt"))[1]
    began = re.match(r"(\d\d:\d\d:\d\d) a new server of 6144 MiB\n", text("ready.txt"))[1]
    assert datetime.fromisoformat(written) < datetime.fromisoformat(f"2026-12-27 {began}")
    assert "192.168." not in text("ready.txt")


def test_it_ended_and_stayed_stopped():
    killed = clock(text("killed.txt").strip())
    seen = looks()
    assert len(seen) == 27 and not any(holder for *_, holder in seen)
    stopped = [at for at, phase, wanted, _ in seen if phase == wanted == "stopped"]
    running = [at for at, phase, wanted, _ in seen if phase == wanted == "running"]
    assert len(stopped) == 25 and len(running) == 2 and max(running) < min(stopped)
    assert min(stopped) - killed < 10 and "stopped, and wanted stopped, at each of 25 looks" in PAGE
    assert "| 03:28:40 to 03:29:34 |" in PAGE and min(stopped) == clock("03:28:40") and max(stopped) == clock("03:29:34")


def test_what_the_worker_said_and_when():
    killed = text("killed.txt").strip()
    assert f"| {killed[:12]} | `kill -9` of the monitor that held the machine" in PAGE
    for words in ("the machine runs", "the machine's vmm is gone: nothing listens on its socket", "a region is given up",
                  "the machine is no longer on this worker", "what was kept of the machine, which is over, was taken away"):
        at = worker(words)
        assert f"| {at[:12]} | the worker: \"{words}\" |" in PAGE, words
    gone, away = (clock(worker(words)) - clock(killed) for words in ("the machine's vmm is gone", "was taken away"))
    assert f"was gone {gone:.1f} s after the kill" in PAGE and f"took it away {away:.1f} s after the kill" in PAGE


def test_the_folder_was_gone_and_the_server_protected_after_the_60_s():
    after = text("after-sixty.txt")
    assert "mch_" not in after.split("total ", 1)[1].split(YES)[0]
    assert YES in after and "this server keeps machines: 0 now" in after


def test_it_started_anew_from_its_disk_with_the_word():
    before, after = (text(name).split() for name in ("inside-before.txt", "inside-after.txt"))
    assert before[0] != after[0] and before[2] == after[2] and float(after[1]) < 60
    assert f"{float(after[1]):.2f} s of uptime" in PAGE and text("start.txt").rstrip().endswith("is running.")
    for name in ("status-before.txt", "status-after.txt"):
        assert text(name).startswith(YES) and "this server keeps machines: 1 now" in text(name)


def test_one_of_three_monitors_was_killed():
    said = text("vmms-before.txt")
    assert len(re.findall(r"/usr/local/bin/virtax-vmm --orders", said)) == 3
    holder = re.search(r"^holder: (\d+)$", said, re.M)[1]
    assert re.search(rf"^ +{holder} +\d+ /usr/local/bin/virtax-vmm ", said, re.M) and "Three monitors (`virtax-vmm`) ran" in PAGE
