"""A row of crashes: one server, one machine and one old connection, and crash after crash with no start in between.

run.py --row --rounds N --takeover ... plays it. Each crash is a round of its own, with the same files and the same two
judges as any other. This program says what the rounds are together:

    row.py <folder of the run>      PASS (0), FAIL (1) or INCOMPLETE (2), and a line for each crash

Before each crash the server is asked whether it is protected (`raise loaded`), and what it says is kept in looks.jsonl. If
it says no, it is not crashed and the row ends there: that is INCOMPLETE. If it says yes and the crash starts the server
anew, that is the worst answer that a row can have, and it has a name of its own: said_protected.

old-connection.jsonl is of a caller that asks one connection all the time, through all the crashes: a line
for each answer that took long, with when it was asked (`sent`, seconds since 1970) and how long it took (`took_ms`), and a
last line with the counts.
"""
import json
from pathlib import Path
import sys
import tempfile

if __package__:
    from . import record
    from .again import Crash, one_line, went_on
    from .faults import catalog, in_a_row
    from .ready import kept, protected
else:
    import record
    from again import Crash, one_line, went_on
    from faults import catalog, in_a_row
    from ready import kept, protected


def one(meta):
    """What has to be the same in all rounds of a row, by the name of what is wrong if it is not."""
    made = meta["provenance"]
    return dict(another_server=[meta[k] for k in ("rig", "server", "qemu_pid", "start_ticks", "server_id") if k in meta],
                another_machine=[meta["before"][k] for k in ("id", "made")],
                another_build=[meta["virtax"], *(made[k] for k in ("commit", "build", "release_sha256", "driver")),
                               (made.get("second") or {}).get("kernel")])


def judge(root, checker):
    """The verdict on the whole row, what is wrong or missing with the number of the crash, and a line for each crash."""
    asked = json.loads((root / "row.json").read_text())
    trials = json.loads((root / "cases.json").read_text())
    found = {row["round"]: row for row in record.rows(root / "looks.jsonl")} if (root / "looks.jsonl").exists() else {}
    played = {row["round"]: row for row in record.rows(root / "rounds.jsonl")} if (root / "rounds.jsonl").exists() else {}
    wrong, gaps, told, boots, first = [], [], [], [], None
    if trials != list(in_a_row(catalog(), asked["seed"], asked["crashes"])):
        gaps.append((0, "another_plan"))
    if any(kept(row) != row for row in found.values()):
        gaps.append((0, "uncut_words"))  # Such a file can hold an address of the server, so nobody else may get it.
    for trial in trials:
        number, folder = trial["round"], root / f"{trial['round']}-panic"
        ready = found.get(number)
        if ready is None or not protected(ready):
            gaps.append((number, "not_asked" if ready is None else
                         "crashed_all_the_same" if folder.exists() else "not_protected"))
            break
        try:
            python, other = record.ask(folder, checker)
            meta = json.loads((folder / "meta.json").read_text())
            opened = {e["step"]: e["data"] for e in record.rows(folder / "events.jsonl")}["open"]
            now = dict(one(meta), guest_restarted=[opened[k] for k in ("boot", "starts", "disk")])
        except (OSError, ValueError, KeyError, TypeError):
            # The server did not come back, or the caller broke off. Either way the machine did not go on for anybody.
            gaps.append((number, "no_result"))
            break
        verdict, reasons = python["verdict"], python["reasons"]
        if other["verdict"] != verdict:
            verdict, reasons = "INCOMPLETE", ["judges_disagree"]
        elif verdict == "PASS" and (against := went_on(Crash("", folder, trial, played.get(number), None, True), python)):
            verdict, reasons = "INCOMPLETE", against
        told.append(dict(round=number, verdict=verdict, reasons=reasons, silence_ms=python["silence_ms"], at=ready["at"]))
        if verdict == "FAIL" and meta["stage"] != "second_linux":
            wrong.append((number, "said_protected"))
        if verdict != "PASS":
            (wrong if verdict == "FAIL" else gaps).extend((number, reason) for reason in reasons)
            break
        first, before, after = first or now, meta["server_boot_before"], meta["server_boot_after"]
        # A start between two crashes, whoever ordered it, begins another row.
        if ready["boot"] != before or boots[-1:] not in ([], [before]) or after in [*boots, before]:
            gaps.append((number, "started_in_between"))
            break
        boots = [*(boots or [before]), after]
        if other := [name for name in first if first[name] != now[name]]:
            (wrong if other == ["guest_restarted"] else gaps).append((number, other[0]))
            break
    survived = [row for row in told if row["verdict"] == "PASS"]
    connection(root, survived, found, wrong, gaps)
    for row in survived:
        after = found.get(row["round"] + 1) or {}
        row.update({k: after.get(k) for k in ("cpus", "memory_kb")})
        # All that `raise grow` did, from its own start on. Before its end the server does not say that it is protected.
        row["grow_ms"] = after["grown"]["micros"] // 1000 if after.get("grown") else None
    ends = found.get(len(trials) + 1)
    if not wrong and not gaps and ends is None:
        gaps.append((len(trials), "not_asked_at_the_end"))
    return dict(verdict="FAIL" if wrong else "INCOMPLETE" if gaps else "PASS", crashes=len(trials), survived=len(survived),
                reasons=wrong + gaps, protected_at_the_end=bool(ends and protected(ends)), rounds=told)


def connection(root, survived, found, wrong, gaps):
    """The one old connection: open to the end, every answer in its place, from one Linux, and felt by each crash."""
    try:
        *long, counts = record.rows(root / "old-connection.jsonl")
        ended = (counts["broke"] or counts["wrong"] or len(counts["boots"]) != 1
                 or counts["answered"] != counts["asked"])
    except (OSError, ValueError, KeyError, TypeError):
        gaps.append((0, "missing_old_connection"))
        return
    if ended:
        wrong.append((0, "old_connection_ended"))
    for row in survived:
        end = found.get(row["round"] + 1, {}).get("at", float("inf"))
        row["longest_wait_ms"] = max((w["took_ms"] for w in long if row["at"] <= w["sent"] < end), default=0)
        # The server is away for seconds. A connection that did not feel it was not there, or not to this server.
        if row["longest_wait_ms"] < 500:
            gaps.append((row["round"], "old_connection_felt_nothing"))


def main():
    root = Path(sys.argv[1])
    try:
        with tempfile.TemporaryDirectory() as made:
            said = judge(root, record.build(Path(made) / "recheck"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"INCOMPLETE: the files of the row do not read ({type(error).__name__})")
        return 2
    print(f"{said['verdict']}: {said['survived']} of {said['crashes']} crashes in a row survived"
          + "".join(f"; {why}" + (f" at crash {number}" if number else "") for number, why in said["reasons"])
          + ("" if said["protected_at_the_end"] else "; not protected at the end"))
    names = "round", "verdict", "silence_ms", "longest_wait_ms", "cpus", "memory_kb", "grow_ms"
    for row in [dict(zip(names, names)), *said["rounds"]]:
        print(one_line((5, 10, 10, 15, 4, 11, 0), [row.get(name) for name in names]).rstrip())
    return ["PASS", "FAIL", "INCOMPLETE"].index(said["verdict"])


if __name__ == "__main__":
    raise SystemExit(main())
