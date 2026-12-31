# One machine, one start, two connections, and its servers crash in turn

Two virtual servers and one virtax machine. The Linux of the server under the machine panics. Our second Linux wakes in the same
server and runs the machine on. virtax moves the machine to the other server, the crashed one is restarted, and then the other one
panics. A caller outside the servers holds two TCP connections to the machine through all of it. On one it asks and the machine
answers. On the other it only listens, and the machine sends a line every 100 ms, as to an open page.

Why two: after a crash the packets of a connection need a way back to the caller. When the caller speaks first, virtax learns that
way anew from its packet, as soon as the server has a network again. When the machine has to speak first, only the state that our
second Linux put back has it. The caller that asks is nearly always of the first kind, and the one that listens is of the second.

| File | What it is |
|---|---|
| `machine.py` | the machine's program: it numbers its lines, and a line is on the machine's disk before it is sent |
| `loop.py` | plays the rounds, holds the connections, counts each line as it comes, and stops at the first fault |
| `count.py` | the second counter: it uses no line of the loop and reads only what was written down. Of a round without a panic it says `HELD` too, and `The servers panicked 0 times` |
| `rounds.py` | asks `count.py` about each round of a folder, and holds a round only when it has the panics that the plan says, when its files are its own and no other round's (its machines, starts, ports, silences and times, and when its series says that it was played), and when the record of the loaded machine says that all is there |
| `against_packets.py` | holds the time of each line against the packet that brought it, also in rounds of `tests/rounds`. It was written after the series of 26 December 2026 and changes no count of it |
| `panics.py` | looks at the servers' consoles for it, and writes down when each panic was |
| `hundred.sh` | starts the four virtual servers, plays the two controls, a trial and the series, and lets both count |
| `test_hundred.py` | both counters with planted faults, without a server |
| `page.py` | the tables of a played series, from its rounds |
| `test_played.py` | counts the raw files in `results/hundred` again, and holds the played rounds against the plan |

    AYW_STATE=<folder> AYW_NET=<free number> hundred.sh prepare <our release>
    AYW_STATE=<folder> AYW_NET=<same number> hundred.sh play <our release> <new folder> --seed 1 --rounds 100

**What counts as held.** One start of the machine's Linux, one start of its program and the same two connections, from the first
line to the last. The lines of each connection are numbered: none is missing, none came twice, and none answers another number. Each
line that came is in the machine's own file as it came. No page of 80 MiB of its memory was ever wrong. Each panic has a silence of
more than 600 ms of its own at its time, on both connections: a crash that a caller did not notice is a finding and not a pass.
After each round the crashed server is protected again and the machine runs on the other server alone. A round holds only when both
connections do.

**What stops the series.** The first fault, or a step that does not come to its end in its time: after a crash 180 s until the
caller that asks has an answer, and 60 s more until the one that listens has a line. Then nothing begins again by itself, and the
machine and the servers stay as they are. The series also ends when more than 79 of 100 parts of a second Linux's memory are in use,
or when its time is over. It is shown as it is, however far it came.

**Two controls.** Before the series two rounds are played with a part left out. The series begins only when both came as they had to
and both counters saw it.

| Left out | What has to come of it |
|---|---|
| our second Linux is taken out of the server before it crashes, so the server restarts as it would with virtax alone | the machine starts anew, and both connections are lost |
| only the list of the network's state is taken away | the machine goes on. The connection that asks goes on later, once virtax has made the network anew. The one that listens is lost |

**What the times say.** `silent_ms` is the longest time without a line that touches the crash at the caller that asks, and
`listener_silent_ms` the same at the one that listens. The one asks 50 ms after each line and the other gets a line every 100 ms, so
up to that much of it is no silence of the machine. Of the time from the panic to the end of the move, about half is the loop's own
looking: it waits 3 s, waits until the machine has looked at all of its memory once more, which happens every 5 s, and asks the
crashed server what it says of itself. `after_panic_ms` in `rounds.jsonl` has each step alone.

**What this does not show.** These are virtual servers, on one computer that may do other work at the same time. The machine is
small, and it has two connections. The crashes are planted: `sysrq` on one of two processors.
