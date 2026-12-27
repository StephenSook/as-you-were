# make-facts.py <results/strict-two-joins-1> <the commit of the stand-in's plays>: writes facts.txt there from the raw
# lines beside it, and prints the counts. It is how facts.txt of this folder was made.
import json, re, statistics, sys
from pathlib import Path
root = Path(sys.argv[1])
OURS = "9f17fa828d56ffde1507b49eb21747a73aec7462"
THEIRS = "bf8e61e60e770c839b10fc7e5bd153cf838e2e04"

def run_of(d):
    forced = hung = ended = controls = well = 0
    for line in (d / "plays.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"(?:turn \S+, )?pause and resume: (yes|no); (?:writes|lines) confirmed again: (yes|no) \(([\w-]+)\)", line)
        if not m:
            continue
        if m.group(1) == "yes":
            forced += 1
            if m.group(3) != "by-itself" or m.group(2) == "no":
                hung += 1; ended += m.group(2) == "yes"
        else:
            controls += 1; well += m.group(2) == "yes" and m.group(3) == "by-itself"
    disk = (d / "disk.txt").read_text() if (d / "disk.txt").is_file() else ""
    told = re.search(r"before its stop: (\d+)", disk); runs = re.search(r"runs of following numbers \[\((\d+), (\d+)\)", disk)
    whole = bool(told and runs and runs.group(1) == "1" and int(runs.group(2)) >= int(told.group(1)) and "not a number 0" in disk)
    return dict(forced=forced, hung=hung, ended=ended, controls=controls, well=well, whole=whole, has_disk=bool(disk))

def total(names):
    rows = [run_of(root / n) for n in names]
    return {k: sum(r[k] for r in rows) for k in rows[0]}, len(rows)

facts = []
def fact(name, value, unit, n, worst, commit, run):
    facts.append(dict(id=name, value=value, unit=unit, n=n, worst=worst, commit=commit, run=run))

JOINS = "bash tests/strict/joins.sh run <n> <out> <the unpacked release of this commit> 5"
EARLIER = "an earlier form of tests/strict/joins.sh, see results/strict-two-joins-1/notes.txt"
ASKER = "an earlier form of tests/strict/joins.sh with a helper at the monitor's socket, see results/strict-two-joins-1/notes.txt"
joins = sorted(p.name for p in root.iterdir() if p.name.startswith("ours-joins-"))
earlier = sorted(p.name for p in root.iterdir() if p.name.startswith("ours-vx-"))
t, machines = total(joins)
print("ours, the script of the tree", joins, t)
fact("two-joins-ours-hung", t["hung"], "of the turns with vx machine pause and resume: a machine on our build that is not kept confirmed no line for two minutes", t["forced"], t["hung"], OURS, JOINS)
fact("two-joins-ours-ended", t["ended"], "of those hangs: lines were confirmed again after systemctl restart virtax-storage", t["hung"], t["ended"], OURS, JOINS)
fact("two-joins-ours-controls", t["well"], "of the turns without the pause and the resume: lines were confirmed again by themselves", t["controls"], t["well"], OURS, JOINS)
e, more = total(earlier)
print("ours, the earlier form", earlier, e)
fact("two-joins-ours-earlier-hung", e["hung"], "of the turns with vx machine pause and resume, earlier form of the script: a machine on our build that is not kept confirmed no line for two minutes", e["forced"], e["hung"], OURS, EARLIER)
a, _ = total(["ours-own-asker"])
print("ours asker", a)
fact("two-joins-ours-asker-hung", a["hung"], "of the turns with a helper at the monitor's socket: a machine on our build that is not kept confirmed no line for two minutes", a["forced"], a["hung"], OURS, ASKER)
assert e["ended"] == e["hung"] and a["ended"] == a["hung"] and e["well"] == e["controls"] and a["well"] == a["controls"]
whole = sum(run_of(root / n)["whole"] for n in joins + earlier + ["ours-own-asker"])
fact("two-joins-ours-lines", whole, "of the machines on our build, with every form of the script: every line confirmed before the stop was on the disk after a stop and a start", machines + more + 1, whole, OURS, JOINS)

v, _ = total(["virtax-alone-vx"])
print("virtax vx", v)
fact("two-joins-virtax-hung", v["hung"], "of the turns with vx machine pause and resume: a machine on virtax v0.1.19 alone confirmed no line for two minutes", v["forced"], v["hung"], THEIRS, EARLIER)
fact("two-joins-virtax-controls", v["well"], "of the turns without the pause and the resume on virtax v0.1.19 alone: lines were confirmed again by themselves", v["controls"], v["well"], THEIRS, EARLIER)
# The first run with the helper has its fifth turn in by-hand.txt: 3 turns, 1 hung and ended by a new storage server, 2 controls.
b = run_of(root / "virtax-alone-own-asker-2"); c = run_of(root / "virtax-alone-own-asker-1")
assert (c["forced"], c["hung"], c["controls"], c["well"]) == (0, 0, 0, 0), c  # its lines have the earlier wording
first = dict(forced=3, hung=1, ended=1, controls=2, well=2)
print("virtax asker", b, first)
fact("two-joins-virtax-asker-hung", b["hung"] + first["hung"], "of the turns with a helper at the monitor's socket: a machine on virtax v0.1.19 alone confirmed no line for two minutes", b["forced"] + first["forced"], b["hung"] + first["hung"], THEIRS, ASKER)
ended = v["ended"] + b["ended"] + first["ended"]; hung = v["hung"] + b["hung"] + first["hung"]
fact("two-joins-virtax-ended", ended, "of the hangs on virtax v0.1.19 alone: lines were confirmed again after systemctl restart virtax-storage", hung, ended, THEIRS, EARLIER)
fact("two-joins-virtax-lines", 3, "of the machines on virtax v0.1.19 alone: every line confirmed before the stop was on the disk after a stop and a start", 3, 3, THEIRS, EARLIER)
assert run_of(root / "virtax-alone-vx")["whole"] and b["whole"]

# The stand-in: the plays on the build that is in a branch.
text = (root / "stand-in" / "forced.txt").read_text()
part = text[text.index("next-forced (pause"):]
back = [(m.group(1), int(m.group(2))) for m in re.finditer(r"machine \d: disk back (\w+) after (\d+) ms", part)]
assert len(back) == 10, back
away = sum(ms > 10_000 for _, ms in back); by_itself = sum(word == "true" for word, _ in back)
print("stand-in", back)
STAND = "results/strict-two-joins-1/stand-in/forced_test.rs.txt at the end of virtax/worker/vmm/tests/kept_rounds.rs, by tests/rounds/monitor.sh 1 5 1 with ONLY=a_machine_resumed_while_the_join"
fact("two-joins-kept-away", away, "of the forced plays with a stand-in for a kept machine: the disk was away for about a minute", len(back), away, sys.argv[2], STAND)
fact("two-joins-kept-back", by_itself, "of the forced plays with a stand-in for a kept machine: the disk answered again by itself", len(back), by_itself, sys.argv[2], STAND)

# The capture trial.
TRIAL = "results/strict-two-joins-1/capture-trial/program/capture-trial.sh as the program of tests/rounds/three.sh ours: a trial, see notes.txt"
on = met = ready = lines = point = trials = 0; captured = []; control = []
for d in sorted((root / "capture-trial").glob("trial-*")):
    t = (d / "trial.txt").read_text(); trials += 1
    assert "NOT PLAYED" not in t
    on += len(re.findall(r"machine went on: yes, \d+ ms", t)); assert "way: by-itself" in t
    met += not re.search(r'"attaches again": 0 in the journal, 0 in the monitors files', t)
    ready += "became ready: yes" in t
    for told, upto in re.findall(r"last count told before the stop (\d+); on its disk after stop and start: lines \d+ not-a-number 0 runs 1-(\d+)", t):
        lines += int(upto) >= int(told)
    m = re.search(r"count told before the crash (\d+),", t); p = re.search(r"in the capture \(counted apart\): lines \d+ not-a-number 0 runs 1-(\d+);", t)
    point += bool(p and int(p.group(1)) >= int(m.group(1)) and not re.search(r"counted apart\): lines \d+ not-a-number 0 runs 1-\d+ \d", t))
    m = re.search(r"captured machine went on: yes, \d+ ms after worker-2 answered a ping again; it says \(count, longest ms, ago ms, slow count:ms\): \d+ ([\d.]+) ", t)
    if m: captured.append(float(m.group(1)))
    control.append(float(re.search(r"control machine went on: yes, \d+ ms after worker-2 answered a ping again; it says: \d+ ([\d.]+) ", t).group(1)))
print("trial", trials, on, met, ready, lines, point, captured, control)
fact("capture-while-away-went-on", on, "of the machines of the trial, a captured one and one beside it in each start: lines were confirmed again by themselves after the comeback", 2 * trials, on, OURS, TRIAL)
fact("capture-while-away-met", met, "of the starts of the trial: the storage server said that the vmm attaches again", trials, met, OURS, TRIAL)
fact("capture-while-away-ready", ready, "of the starts of the trial: the point became ready", trials, ready, OURS, TRIAL)
fact("capture-while-away-lines", lines, "of the machines of the trial: every line confirmed before the stop was on the disk after a stop and a start", 2 * trials, lines, OURS, TRIAL)
fact("capture-while-away-point-lines", point, "of the points of the trial: a machine made from it had every line that was confirmed before the crash", trials, point, OURS, TRIAL)
fact("capture-while-away-wait-captured", round(statistics.median(captured) / 1000, 1), "seconds", len(captured), round(max(captured) / 1000, 1), OURS, TRIAL)
fact("capture-while-away-wait-control", round(statistics.median(control) / 1000, 1), "seconds", len(control), round(max(control) / 1000, 1), OURS, TRIAL)
(root / "facts.txt").write_text("".join("FACT " + json.dumps(f) + "\n" for f in facts), encoding="utf-8", newline="\n")
for f in facts: print(f["id"], f["value"], "of" if f["unit"].startswith("of") else f["unit"], f["n"], "worst", f["worst"])
