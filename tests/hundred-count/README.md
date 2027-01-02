# A third count of the hundred

The plan of the hundred crashes is in [`results/hundred/orders.txt`](../../results/hundred/orders.txt). Two programs count there.
This is a third one. It was written without sight of the other two, of their words, or of what the four recordings below were.
It was finished before the first of the hundred, and it is not changed once they have begun. Its word is shown as it comes out.

The SHA-256 of `count.py` is `d75b104be66be58419581383e87a80e4a01f5f0f6537e083c756aba420b23854`.

The four recordings are from the practice of 25 December 2026, with letters in place of their names:
`s1` is the control without our second Linux, `s2` three rounds, `s3` the control without the kept network, `s4` five rounds.
In both controls a connection had to be lost, and in the rounds both had to hold. That is what this program says of them too.

The fields 6 and 7, which it found without names, are how often the machine had looked at its memory and how many pages were wrong
(`tests/hundred/loop.py`). So its reading of them is right.

Run `python count.py runs/s1` with Python 3.12. Change the folder for another run.
The reader uses only the standard library. It reads each packet once.
With pytest installed, run `python -m pytest -q -s test_count.py`.
The long test repeats s4 twenty times. It moves both clocks, numbers and TCP byte
positions. It times the reader alone and reports its peak memory.

I committed the decision rules in `78d531e` before opening any recording.
I used only the six named files per run. I did not seek or read other verdicts.
`RULES.md` records the later changes and their reasons. `counted.txt` contains
the four outputs in folder order. The run folders stay outside Git.

## What the records show

The reader checks both identities, numbers, counts and all seven reply fields
against disk in both directions. It checks TCP openings, ports, byte ranges,
resets and closes. Each order gets separate line and packet gaps and an uptime
comparison. The last line judges continuity. Guest clock drift is reported separately.

* Some caller rows are errors or `stopped`. The listener sends seven bytes at
  the start and five more on a clean stop. The captures omit payload contents.
  The order times bracket commands. They cannot prove a physical crash or its cause.
* Field 6 rises about once per five guest seconds. Field 7 stays zero.
  I treated field 6 as progress. Both fields lack labels. If both count bad pages,
  all four runs report some. These logs cannot establish memory integrity.
* In s1 both caller logs retain one identity. Disk line 480 records a new Linux
  and program start after the last replies. Its exact time is unknown.
* In s2 a repeated 77-byte segment ends packet silence at 1101.598 ms.
  New data reaches the listener at 1322.605 ms, close to the line gap of 1322.594 ms.
* In s3 disk has 29 extra says. The next sequence arrives from port 8080
  instead of 17360. The caller resets port 8080. The original listener stays silent.
* In s4 panic 2, uptime advances 55 ms over 2636.840 ms, then 2657 ms over
  92.518 ms. A delayed reply could explain this. The files cannot locate the delay.
  From first to last reply, guest time falls behind by 227.863 ms in s2 and
  739.370 ms in s4. Both runs keep their identities and ordered data.
