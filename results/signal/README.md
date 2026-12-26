# A packet whose word was lost in the crash

25 December 2026, ten crashes of a virtual test server with one kind of processor, one at each place and side. The server's Linux tells a machine of a packet in five steps. Here it crashed between two of them, with its network thread held at that place (`tests/rounds/signal.sh`). The machine was silent before, and for 30 s after the comeback nothing else was sent to it.

| Place | What had been done | Our build | The control |
|---|---|---|---|
| `ring` | The packet is in the machine's ring. No word of it has gone out. | saw it by itself | saw it only when the next packet came |
| `word` | The word is written, and KVM has not read it. | saw it by itself | saw it only when the next packet came |
| `read` | KVM has read the word. No interrupt waits anywhere. | saw it by itself | never saw it |
| `apic` | The interrupt is on its way to one processor of the machine. | saw it by itself | saw it only when the next packet came |
| `waits` | The interrupt waits in that processor's controller. The processor was not woken. | saw it by itself | saw it by itself |

The control is our build with a monitor that does not raise the interrupt of each queue once at the comeback (`control.diff`). It loses the word at the first four places. At the fifth it does not, because the waiting interrupt is in what our module keeps of a processor.

With our build the machine had the packet 0.005 to 0.009 s after it went on, by its own clock, which it reads every 0.05 s. The next packet came more than 32 s after that one.

Our build is commit ee9d613b0. `verdicts.txt` has the line of `tests/rounds/signal/judge.py` for each round, and `tests/rounds/test_signal.py` judges them all again. `console.txt` is what the server said on its console, without the lines of its `audit`.

## What this does not show

One crash at each place and side is no rate. Not on a real server, and not with another kind of processor. Not what becomes of a packet that the machine itself was sending. The control did not run with virtax as its makers publish it: that one keeps no machine through a crash.

## The rounds that are not here

The numbers begin with s5, because the four series before it are no result:

- s1-1 did not start. The installer refused the control, whose list of programs still named the monitor of our build.
- s2-1, s3-1 and s4-1 met faults of the test itself. The machine's answer names all questions that had come. From about 65 of them on it was longer than one packet, and the test is not made for that. So the machine looked silent to it, and it did so on that server without a crash too. The judge also called a round none when the question of the crash was answered after the comeback. And in s4-1 the server was started again while its last questions still ran.
- s5-4 (our build, `word`) had run to its end and saw the packet by itself, but another test of ours had covered the test computer's `/proc` just then. What ran through that counts for nothing, good or bad. It was played again as s6-1, and s5-5 and s5-6 had not begun.

What the raw files of s2-1 and s3-1 say is the same as here: the control saw the packet only with a later one, and our build at the comeback.
