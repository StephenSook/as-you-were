Crashes of a whole virtual server with virtax on it, and what became of its machines. Each machine was made with
`vx machine create` on virtax installed by its own installer from a release with our build in it. The server is a QEMU
server of tests/qemu, the crash is `echo c > /proc/sysrq-trigger` on it.

judged/      the raw files of tests/rounds/run.py and what its two judges said, for a machine with two processors. To ask
             them again: python3 tests/rounds/record.py results/vx/<round>/judged/*-panic
steps.txt    what raise-next did in the second Linux, with the time since the crash
net.json     what raise-net did
monitor.txt  the machine's new monitor
heard.jsonl  from c-1 on: a second machine beside it, asked every 50 ms by tests/rounds/next/hear.py
exec.txt     from c-1 on: `vx machine exec` in that second machine after the crash
programs.txt from d-1 on: the SHA-256 of every program of ours and of virtax's on that server, before the crash
wire.txt     from f-1 on: what tests/rounds/next/wire.py read out of a capture of all packets at the caller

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
f-1     PASS crash_survived                    71                71                    2490 ms
f-2     PASS crash_survived                    261               261                   2347 ms
g-1     PASS crash_survived                    119               119                   1362 ms
g-2     PASS crash_survived                    1710              1710                  1811 ms

first   The machine's disk did not go on.
a-2     Everything of the machine went on. The second Linux had not named itself on the server's console, and without that
        the judges do not know that it was one.
b-1     The caller had stopped asking just before the server was dead, so no request was on its way in the crash. The
        judge of that day let it pass. The one that judged d-1 and e-1 to e-3 says INCOMPLETE no_request_met_the_crash.
        Its silence is not the pause: the machine went on after 4124 ms.
c-1, d-1  raise-next was an older build, which takes the empty folder of a removed machine for a machine. There was none.
e-1 to e-3 are one server, one after another, with an ordinary restart between them, and all programs of the three are the
        same (programs.txt). In each a request was on its way when the server crashed.
f-1, f-2  As e-1 to e-3, and the second Linux wakes its other processors. The machines went on after 1457 and 1387 ms, the
        caller had its answer a second later: the server's first question for the caller's address (ARP) did not reach the
        wire, and Linux asks again only after a second. Why it was lost is not known.
g-1, g-2  And the monitors open the machines' taps while the network is still coming back. Here the first question arrived.
        In a try round that is not in this folder it was lost with these programs too: 1362 and 1811 ms are the good case.
b-1 to b-3 are one server, one after another, with an ordinary restart between them and nothing changed.
In b-2 and b-3 steps.txt names machines that do NOT go on. Those were removed before: their empty folders were still there.
Before `first` two crashes failed: no machine could be reached afterwards, because the network's namespace was lost.
Their raw files were written over and are not here.

A second pause: four to six seconds after the crash the server's own system starts the storage server anew, and the
machine's requests to its disk wait meanwhile. The caller of e-1 waited 495 ms there, e-2 952 ms, e-3 915 ms, g-1 881 ms
and g-2 857 ms. In f-1 and f-2 the caller stopped asking at about that time, so they do not show it.

What these rounds do not show
  chance     e-1 to e-3 have one and the same seed (cases.json), so the crash comes at nearly the same moment of the work.
             So have all before them. f-1 and g-1 have another one, f-2 and g-2 a third.
  hardware   The server is a virtual one with 4 processors. Neither a real server nor its cards are in this folder, and no
             processor with AVIC switched on.
  machines   At most two at a time, 512 MiB and one disk each, with 2 processors (`first`: 1). None that sleeps.
  storage    The pool is a file on the server itself. None that lies on other servers.
  the next   One crash for each start of the server. What a second crash does before the server was restarted is not here:
  crash      the machines are not protected then.
