#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What pgbench says of a Postgres in one machine, on the server that has the machine. pgbench runs inside the machine, so no network is in it.

  bench.py run <folder> <machine>    fills the database, and plays one client and 8 clients in turn, three times each, 60 s each time
  bench.py table <arm's folder> ...  the table, every single run, and mine against the makers'. The arms are c-ours-1, c-makers and c-ours-2

For the tests, INSIDE in the environment stands for other words in front of each command than `vx machine exec <machine> --no-terminal --`,
and AT for another folder in the machine than /tmp."""
import json
from math import log
import os
from pathlib import Path
import re
import shlex
from statistics import median
import subprocess
import sys

SECONDS, RUNS, SCALE, LEVELS, AT = int(os.environ.get("SECONDS_EACH", 60)), 3, 20, {1: 1, 8: 2}, os.environ.get("AT", "/tmp")  # clients: threads of pgbench
FILL = f"pgbench -U postgres -i -q -s {SCALE} postgres"
PLAY = "pgbench -U postgres -n -M simple -c {clients} -j {threads} -T {seconds} -l --log-prefix={at}/bench-{clients}-{number}. postgres"
# The third word of each line of pgbench's log is how long that transaction took, in millionths of a second.
LONG = "cat {at}/bench-{clients}-{number}.* | awk '{{print $3}}' | sort -n > {at}/long; n=$(wc -l < {at}/long); echo $n $(sed -n \"$(( (n * 99 + 99) / 100 ))p\" {at}/long) $(tail -n 1 {at}/long)"


def inside(machine, command):
    front = shlex.split(os.environ["INSIDE"]) if "INSIDE" in os.environ else ["vx", "machine", "exec", machine, "--no-terminal", "--"]
    done = subprocess.run([*front, "sh", "-c", command], capture_output=True, text=True, timeout=SECONDS + 600)
    if done.returncode:
        raise SystemExit(f"{command}\nended with {done.returncode}: {done.stdout[-500:]}{done.stderr[-500:]}")
    return done.stdout


def read(said, longest):
    """One run's numbers, out of pgbench's own words and its log. Refuses a run in which a transaction failed or was not logged."""
    word = lambda pattern: re.search(pattern, said, re.M)[1]
    done, failed = int(word(r"^number of transactions actually processed: (\d+)")), int(word(r"^number of failed transactions: (\d+)"))
    logged, p99, most = (int(one) for one in longest.split())
    if failed or logged != done:
        raise SystemExit(f"{failed} transactions failed, {done} were done and {logged} are in the log")
    return dict(transactions=done, tps=float(word(r"^tps = ([\d.]+) \(without initial connection time\)")), average_ms=float(word(r"^latency average = ([\d.]+) ms")), p99_ms=p99 / 1000, longest_ms=most / 1000)


def run(folder, machine):
    if inside(machine, f"ls {AT}").count("bench-"):
        raise SystemExit("this machine was measured before")
    folder.mkdir()
    (folder / "version.txt").write_text(inside(machine, "postgres --version; pgbench --version; psql -XAtU postgres -c \"SELECT name, setting FROM pg_settings "
                                               "WHERE name IN ('fsync', 'synchronous_commit', 'full_page_writes', 'shared_buffers', 'data_checksums', 'max_wal_size', 'wal_sync_method') ORDER BY name\""))
    inside(machine, FILL)
    for number in range(1, RUNS + 1):
        for clients, threads in LEVELS.items():
            inside(machine, "psql -XqU postgres -c CHECKPOINT")
            command = PLAY.format(clients=clients, threads=threads, seconds=SECONDS, number=number, at=AT)
            said = inside(machine, command)
            (folder / f"{clients}-clients-{number}.txt").write_text(f"$ {command}\n{said}")
            row = dict(clients=clients, run=number) | read(said, inside(machine, LONG.format(clients=clients, number=number, at=AT)))
            with (folder / "runs.jsonl").open("a") as file:
                file.write(json.dumps(row) + "\n")
            print(row, flush=True)


def table(folders):
    arms = {f.name: [json.loads(line) for line in ((f / "runs.jsonl").read_text() if (f / "runs.jsonl").exists() else "").splitlines()] for f in folders}
    wanted = [(clients, number) for number in range(1, RUNS + 1) for clients in LEVELS]
    short = [name for name, rows in arms.items() if [(r["clients"], r["run"]) for r in rows] != wanted]
    print("| Clients | virtax on the server | Transactions a second: each run | Median | Worst | Average time, median and worst | 99 of 100 within, median and worst | The longest one |\n|---|---|---|---|---|---|---|---|")
    middle = {}
    for clients in LEVELS:
        for name, rows in arms.items():
            mine = [r for r in rows if r["clients"] == clients]
            if not mine:
                continue
            of = lambda key: [r[key] for r in mine]
            middle[clients, name] = median(of("tps"))
            print(f"| {clients} | {name} | {', '.join(f'{t:.0f}' for t in of('tps'))} | {median(of('tps')):.0f} | {min(of('tps')):.0f} | {median(of('average_ms')):.2f} and {max(of('average_ms')):.2f} ms | "
                  f"{median(of('p99_ms')):.2f} and {max(of('p99_ms')):.2f} ms | {max(of('longest_ms')):.0f} ms |")
    if short or set(arms) != {"c-ours-1", "c-makers", "c-ours-2"}:
        print(f"\nNO NUMBER: {', '.join(short) or 'an arm'} is not whole")
        return 1
    for clients in LEVELS:
        mine = [r["tps"] for name in ("c-ours-1", "c-ours-2") for r in arms[name] if r["clients"] == clients]
        theirs = [r["tps"] for r in arms["c-makers"] if r["clients"] == clients]
        number, control = median(theirs) / median(mine), middle[clients, "c-ours-1"] / middle[clients, "c-ours-2"]
        apart = "more" if min(theirs) > max(mine) else "fewer" if max(theirs) < min(mine) else ""
        seen = apart and abs(log(number)) > abs(log(control)) and abs(number - 1) >= 0.03
        word = f"{apart} in each of their three runs than in any of my six" if seen else "NOT SEEN: the runs overlap, the control is as far from 1, or the number is less than 3 of 100 away from it"
        print(f"\n{clients} client{'s' * (clients > 1)}: the makers' virtax does {number:.3f} times the transactions of mine. The control, mine before divided by mine after: {control:.3f}. {word}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"] and len(sys.argv) == 4:
        run(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(table([Path(word) for word in sys.argv[2:]]) if sys.argv[1:2] == ["table"] else __doc__)
