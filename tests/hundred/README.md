# One machine, one start, one connection, and its servers crash in turn

Two virtual servers and one virtax machine. The Linux of the server under the machine panics. Our second Linux wakes in the same
server and runs the machine on. virtax moves the machine to the other server, the crashed one is restarted, and then the other one
panics. A caller outside the servers holds one TCP connection to the machine through all of it.

| File | What it is |
|---|---|
| `machine.py` | the machine's program: it numbers its lines, and a line is on the machine's disk before it is sent |
| `loop.py` | plays the rounds, holds the connection, counts each line as it comes, and stops at the first fault |
| `count.py` | the second counter: it uses no line of the loop and reads only what was written down |
| `hundred.sh` | starts the four virtual servers, plays the control, a trial and the series, and lets both count |
| `test_hundred.py` | both counters with planted faults, without a server |

    AYW_STATE=<folder> AYW_NET=<free number> hundred.sh prepare <our release>
    AYW_STATE=<folder> AYW_NET=<same number> hundred.sh play <our release> <new folder> --seed 1 --rounds 100

**What counts as held.** One start of the machine's Linux, one start of its program and one connection, from the first line to the
last. The caller asks numbers in their order, and each gets one line, with none missing, none twice and none for another number.
Each line that came is in the machine's own file as it came. No page of 80 MiB of its memory was ever wrong. After each round the
crashed server is protected again and the machine runs on the other server alone.

**What stops the series.** The first fault, or a step that does not come to its end in its time. Then nothing begins again by
itself, and the machine and the servers stay as they are. The series also ends when more than 79 of 100 parts of a second Linux's
memory are in use, or when its time is over. It is shown as it is, however far it came.

**The control.** Before the series one round is played with a part left out: our second Linux is taken out of the server before it
crashes, so the server restarts as it would with virtax alone. Then the connection has to be lost, and both counters have to see it.
A smaller part does not do. When only the list of the network's state was taken away, once on 25 December 2026, the machine went on
without its network, virtax made that anew, and the same connection had its next line after 6.6 s instead of about one.

**What the times say.** `silent_ms` is the longest time without a line that touches the crash, at the caller. The caller asks 50 ms
after each line, so up to that much of it is no silence of the machine. Of the time from the panic to the end of the move, most is
the loop's own looking: it waits 3 s, waits until the machine has looked at all of its memory once more, which happens every 5 s,
and asks the crashed server what it says of itself. `after_panic_ms` in `rounds.jsonl` has each step alone.

**What this does not show.** These are virtual servers, on one computer that may do other work at the same time. The machine is
small, and it has one connection. The crashes are planted: `sysrq` on one of two processors.
