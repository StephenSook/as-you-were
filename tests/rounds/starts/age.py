"""age.py <caller.jsonl>: how many answers there are, how many seconds ago the last one and the first one came, how many seconds
lie between these two, and the longest time between two of them in milliseconds. By the clock that the caller writes too."""
import itertools
import json
import sys
import time

now, answers = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), []
with open(sys.argv[1]) as file:
    for line in file:
        if line.endswith("\n") and "answer" in (said := json.loads(line)):
            answers.append(said["ns"])
longest = max((after - before for before, after in itertools.pairwise(answers)), default=0)
if answers:
    print(len(answers), (now - answers[-1]) // 10**9, (now - answers[0]) // 10**9, (answers[-1] - answers[0]) // 10**9, longest // 10**6)
else:
    print("0 0 0 0 0")
