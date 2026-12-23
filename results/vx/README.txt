Crashes of a whole virtual server with virtax on it, and what became of its machines. Each machine was made with
`vx machine create` on virtax installed by its own installer from a release with our build in it. The server is a QEMU
server of tests/qemu, the crash is `echo c > /proc/sysrq-trigger` on it.

judged/      the raw files of tests/rounds/run.py and what its two judges said, for a machine with two processors
steps.txt    what raise-next did in the second Linux, with the time since the crash
net.json     what raise-net did
monitor.txt  the machine's new monitor
heard.jsonl  c-1: a second machine beside it, asked every 50 ms by tests/rounds/next/hear.py
exec.txt     c-1: `vx machine exec` in that second machine after the crash

        judges' word for the crash             confirmed writes  on the disk after it  longest silence
first   not judged, see its README.txt         -                 -                     3264 ms
a-2     INCOMPLETE missing_crash_record        23                23                    4289 ms
b-1     PASS crash_survived                    20                20                    402 ms, see below
b-2     PASS crash_survived                    36                36                    4680 ms
b-3     PASS crash_survived                    20                20                    4502 ms
c-1     PASS crash_survived                    22                22                    3847 ms

first   The machine's disk did not go on.
a-2     Everything of the machine went on. The second Linux had not named itself on the server's console, and without that
        the judges do not know that it was one.
b-1     The caller had stopped asking just before the server was dead, so no request was on its way in the crash. The
        judge lets that pass, and it should not. Its silence is not the pause: the machine went on after 4124 ms.
b-1 to b-3 are one server, one after another, with an ordinary restart between them and nothing changed.
In b-2 and b-3 steps.txt names machines that do NOT go on. Those were removed before: their empty folders were still there.
Before `first` two crashes failed: no machine could be reached afterwards, because the network's namespace was lost.
Their raw files were written over and are not here.
