# SPDX-License-Identifier: Apache-2.0
"""How many of dozens of machines on one server went on after its crash, and how long was each of them silent? Read from what
dozens.py wrote down.

  dozens_judge.py <folder>...        the folder of a run

Each machine is judged by itself, by the judge of every other round. PASS: every one of them went on after the same crash, and
each is another machine. FAIL: at least one did not, and `not_on` names the rounds of those. INCOMPLETE: of at least one the
files do not say it, and `unclear` names those. Whoever counts has to count them as machines that did not go on.

A machine that came back can stop later. So a run that has plan.json asks each one again, a minute after the last round, and one that
is not there then as the same machine is in `not_on` and in `stopped_later`. The first run, dozens-1, did not ask that."""
import json
from pathlib import Path
import sys

if __package__:
    from . import judge
    from .disks_judge import searched
    from .run import observed
    from .witness import Missing
else:
    import judge
    from disks_judge import searched
    from run import observed
    from witness import Missing

UNREADABLE = OSError, ValueError, KeyError, TypeError, IndexError, AttributeError


def rounds(root):
    """Those before the crash, those about it, and whether there was one."""
    trials = json.loads((Path(root) / "cases.json").read_text())
    half = len(trials) // 2
    crash = trials[-1]["case"] == "panic"
    want = [(n, "live") for n in range(1, half + 1)]
    want += [(n, "panic") for n in range(1, half + 1)] if crash else [(n, "live") for n in range(half + 1, 2 * half + 1)]
    if half < 2 or [(t["round"], t["case"]) for t in trials] != want or len({t["takeover"] for t in trials}) != 1:
        raise Missing("another_plan")
    return trials[:half], trials[half:], crash


def path(root, trial):
    return Path(root) / f"{trial['round']}-{trial['case']}"


def one_crash(found):
    """All rounds tell of the same crash of the same server, and each of another machine with another disk."""
    panics = {(r.steps["panic"]["asked_ns"], r.steps["panic"]["console_from"], r.steps["panic"]["line"]) for r in found}
    boots = {(r.meta["server"], r.meta["server_boot_before"], r.meta["server_boot_after"]) for r in found}
    if len(panics) != 1 or len(boots) != 1:
        raise Missing("not_one_crash")
    for what in ({r.meta["before"]["id"] for r in found}, {r.open["boot"] for r in found}, {r.open["disk"] for r in found}):
        if len(what) != len(found):
            raise Missing("a_machine_is_there_twice")


def there_later(root, about):
    """The rounds of the machines that were there a minute later too: the same start, and it knows the word that it was told before."""
    if not (Path(root) / "plan.json").exists():
        return {t["round"] for t in about}
    rows = [json.loads(line) for line in (Path(root) / "later.jsonl").read_text().splitlines()]
    if sorted(row["round"] for row in rows) != [t["round"] for t in about]:
        raise Missing("not_asked_later")
    boots = {t["round"]: judge.Round(path(root, t)).open["boot"] for t in about}
    return {row["round"] for row in rows if row.get("boot") == boots[row["round"]] and row.get("word_ok") is True}


def report(root):
    said = dict(verdict="INCOMPLETE", reasons=[], machines=0, went_on=0, not_on=[], unclear=[], stopped_later=[], silent_ms={})
    try:
        before, about, crash = rounds(root)
        said["machines"] = len(about)
        if searched(root) != "checked":
            raise Missing("not_searched_for_keys")
        if any(judge.report(path(root, t))["verdict"] != "PASS" or not observed(path(root, t), t) for t in before):
            raise Missing("not_well_before")
        if not crash:
            raise Missing("no_crash")
        one_crash([judge.Round(path(root, t)) for t in about])
        later = there_later(root, about)
        for trial in about:
            found = judge.report(path(root, trial))
            if found["verdict"] == "FAIL":
                said["not_on"].append(trial["round"])
            elif found["verdict"] != "PASS" or not observed(path(root, trial), trial):
                said["unclear"].append(trial["round"])
            elif trial["round"] not in later:
                said["not_on"].append(trial["round"])
                said["stopped_later"].append(trial["round"])
            else:
                said["went_on"] += 1
                said["silent_ms"][str(trial["round"])] = found["silence_ms"]
    except Missing as e:
        return dict(said, reasons=list(e.args))
    except UNREADABLE as e:
        return dict(said, reasons=["unreadable", type(e).__name__])
    if said["not_on"]:
        return dict(said, verdict="FAIL", reasons=["not_every_machine_went_on"])
    return dict(said, reasons=["witness_incomplete"]) if said["unclear"] else dict(said, verdict="PASS", reasons=["every_machine_went_on"])


def expected(root, said):
    """With virtax alone no machine goes on. One that did would mean that this test sees nothing."""
    try:
        _, about, crash = rounds(root)
    except (Missing, *UNREADABLE):
        return False
    if not crash:
        return said["reasons"] == ["no_crash"]
    if about[0]["takeover"]:
        return said["verdict"] == "PASS"
    return said["verdict"] == "FAIL" and said["went_on"] == 0 and not said["unclear"]


def middle(numbers):
    """The middle one, or of two in the middle the longer one: never a number that no machine had."""
    return sorted(numbers)[len(numbers) // 2]


def lines(said):
    silent = list(said["silent_ms"].values())
    if silent:
        yield f"  silent for {min(silent):,} ms at the shortest, {middle(silent):,} in the middle, {max(silent):,} at the longest"
    if said["not_on"]:
        yield "  not on: the machines of the rounds " + ", ".join(map(str, said["not_on"]))
    if said["stopped_later"]:
        yield "  among these came back and stopped later: " + ", ".join(map(str, said["stopped_later"]))
    if said["unclear"]:
        yield "  unclear: the machines of the rounds " + ", ".join(map(str, said["unclear"]))


def main():
    good = True
    for root in sys.argv[1:]:
        said = report(root)
        good &= expected(root, said)
        print(Path(root).name, said["verdict"], *said["reasons"], f"{said['went_on']} of {said['machines']} machines went on")
        print(*lines(said), sep="\n")
    return 0 if good and len(sys.argv) > 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
