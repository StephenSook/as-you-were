Crashes of a whole virtual server with virtax on it, and what became of its machines. Each machine was made with
`vx machine create` on virtax installed by its own installer from a release with our build in it. The server is a QEMU
server of tests/qemu, the crash is `echo c > /proc/sysrq-trigger` on it.

judged/      the raw files of tests/rounds/run.py and what its two judges said, for a machine with two processors
steps.txt    what raise-next did in the second Linux, with the time since the crash
net.json     what raise-net did
monitor.txt  the machine's new monitor
heard.jsonl  from c-1 on: a second machine beside it, asked every 50 ms by tests/rounds/next/hear.py
exec.txt     from c-1 on: `vx machine exec` in that second machine after the crash
programs.txt from d-1 on: the SHA-256 of every program of ours and of virtax's on that server, before the crash

        judges' word for the crash             confirmed writes  on the disk after it  longest silence
first   not judged, see its README.txt         -                 -                     3264 ms
a-2     INCOMPLETE missing_crash_record        23                23                    4289 ms
b-1     PASS crash_survived                    20                20                    402 ms, see below
b-2     PASS crash_survived                    36                36                    4680 ms
b-3     PASS crash_survived                    20                20                    4502 ms
c-1     PASS crash_survived                    22                22                    3847 ms
d-1     PASS crash_survived                    86                86                    3537 ms
e-1     PASS crash_survived                    757               757                   2006 ms
e-2     PASS crash_survived                    114               114                   2486 ms
e-3     PASS crash_survived                    137               137                   1928 ms

first   The machine's disk did not go on.
a-2     Everything of the machine went on. The second Linux had not named itself on the server's console, and without that
        the judges do not know that it was one.
b-1     The caller had stopped asking just before the server was dead, so no request was on its way in the crash. The
        judge of that day let it pass. The one that judged d-1 and e-1 to e-3 says INCOMPLETE no_request_met_the_crash.
        Its silence is not the pause: the machine went on after 4124 ms.
c-1, d-1  raise-next was an older build, which takes the empty folder of a removed machine for a machine. There was none.
e-1 to e-3 are one server, one after another, with an ordinary restart between them, and all programs of the three are the
        same (programs.txt). In each a request was on its way when the server crashed.
b-1 to b-3 are one server, one after another, with an ordinary restart between them and nothing changed.
In b-2 and b-3 steps.txt names machines that do NOT go on. Those were removed before: their empty folders were still there.
Before `first` two crashes failed: no machine could be reached afterwards, because the network's namespace was lost.
Their raw files were written over and are not here.
