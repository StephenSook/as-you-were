# One of three servers crashes

Three virtual servers run one virtax cluster. Two of them have four machines each. One of these two crashes, and the other servers stay up.

- `ours`: three runs with our build
- `plain`: one run with virtax v0.1.19 alone, as the control
- `orders.txt`: how the runs were ordered, when each began, and how the server that crashes was chosen

In each folder `<n>.tar.xz` holds the files of run `<n>`: everything that the callers, the machines and the servers' consoles said. `<n>.log` is what the test printed. `summary.txt` is counted from the archives, for the machines of the crashed server and for those beside it by themselves.

The folder `1` is run 1 unpacked, so that you can read it here without loading an archive. It was not chosen for what it shows: it is the one with the lowest number. `python3 tests/rounds/cluster_sum.py --check results/one-of-three/ours results/one-of-three/plain` counts everything again, and ends with an error if a folder and its archive differ in one byte.

`<n>-panic` is a machine whose server crashed. The machines beside it have two rounds without a crash: `<n>-live` before the crash, and a second one with a number above 8, which goes on while the other server is down. During that time a caller also asks each of them on new connections, one after the other. Those answers are in the `.jsonl` file with the name of that second round: when, after how many milliseconds, and from which start of the machine.

## How to read the times

Every time after the crash counts from the order to crash, and not from the panic, which came 0.3 s later. The report that was given while the runs went on had named run 1's time until virtax's worker ran again as counted from the panic. That was wrong, and it was corrected in the next one.

## What this does not show

- Server 1 did not crash by itself. It has no machines, but all connections from outside come in through it. What a caller sees when only that server crashes was not tried.
- The servers are virtual, on one computer, and the network between them is inside that computer. No real server is in these runs.
- A crashed server was back within seconds. virtax calls a server dead that is silent for 30 seconds. No run here comes to that, so nothing here says what becomes of the machines then. This holds for plain virtax too: its 15 seconds until the machines were started again are those of a virtual server that starts in 8.
- Plain virtax has one run, and not three.
- "Answered all the time" means every question of one caller that asks each machine again as soon as it has its answer and has waited 0.2 seconds. What happens between two questions is not seen. The longest time between two answers is in `summary.txt`.
- The crash is a panic. A server that loses its power has nothing left in memory, and its machines start from their disks.
