Crashes of a whole virtual server with virtax on it, and what became of its machines. Each machine was made with
`vx machine create` on virtax installed by its own installer from a release with our build in it. The server is a QEMU
server of tests/qemu, the crash is `echo c > /proc/sysrq-trigger` on it.

h-1 to h-5 are the counted rounds: the five that were announced before the first of them, all shown, none made again.
What both judges say of each stands in again.txt. orders.txt has every order to crash a server with virtax on it that was
given to run.py here, also those of trials, those that failed and those that broke off.

judged/      the raw files of tests/rounds/run.py and what its two judges said, for a machine with two processors. To ask
             them again: python3 tests/rounds/record.py results/vx/<round>/judged/*-panic
steps.txt    what raise-next did in the second Linux, with the time since the crash
net.json     what raise-net did
monitor.txt  the machine's new monitor
heard.jsonl  from c-1 on: a second machine beside it, asked every 50 ms by tests/rounds/next/hear.py. In h-1 to h-5 there are
             eleven beside it, and one file for each
exec.txt     from c-1 on: `vx machine exec` in that second machine after the crash. In h-1 to h-5 one file for each
programs.txt from d-1 on: the SHA-256 of every program of ours and of virtax's on that server, before the crash
wire.txt     from f-1 on: what tests/rounds/next/wire.py read out of a capture of all packets at the caller
For h-1 to h-5 also:
check.json   what was read by hand after the round, and the memory of the computer that the test server ran on
made.txt     the eleven machines beside it and what each was made from: an image or a point (vx point). hibernated.txt names
             the one that was hibernated and woken before the crash
starts.txt   how often this server started without room for the second Linux before the round. Then it starts again
status.txt   `raise status` right before the round
memory.txt   the server's memory after the crash. kernel.txt, storage.txt: what its kernel and its storage server wrote then,
             the kernel's without the lines about AppArmor's profiles and about certificates
round.txt    all that the script of the round said, with the names of the folders shortened
wire.pcap    the first 96 bytes of every packet between the caller and the server, but SSH. It was not recorded by run.py,
             and the two judges did not look at it: no verdict of these rounds speaks of the packets

How h-1 to h-5 were made
  Five times from the installation to the crash, and not five crashes of one server. Each time virtax was installed with
  its own installer and our half with raise/install/install.sh, on a new disk, with the size for the second Linux that our
  installer asks for itself. Then the server started again, the machines were made, and there was one crash.
  Beside the judged machine ran eleven others: four from an image, one of them hibernated and woken before, six from
  points, and one with 2 of 4 possible processors running. All programs are those of one release (programs.txt), and the
  judges and run.py are those of the same commit. Nothing in them was changed between h-1 and h-5.
  Each round drew its seed new. In h-1, h-3 and h-5 the caller speaks first, in h-2 and h-4 the machine.
  After h-2 the loop that calls the rounds stopped, at 05:12:10 UTC, by a false alarm of its own. It compares the hashes of
  all installed files with those of h-1, and one was another: /usr/lib/raise/units/keep.mount.
      h-1  128048a43e68a593626055c357656553dc1e0c6b2fe196bb00e71e15edae01c7
      h-2  b3355cecda9446e92f495059106d2cf2db19180b8c8d478682adbe8708fdcbcd
  That unit names the drive of /keep by its id, and each installation makes that drive anew. raise/install/keep.mount with
  the id ca172845-000e-4735-8756-b6cd524721cd has the first hash, with 9d3d21ac-ab6a-49fc-8345-c0ca4393fd3e the second.
  From h-3 on the loop compares everything but this one file, and h-3 to h-5 ran as planned.

      speaks   confirmed  on the disk  longest   its next  that long   the twelve machines  starts without room
      first    writes     after it     silence   wait      after       run again after      for the second Linux
                                                           the crash
h-1   caller   208        208          1927 ms   139 ms    2249 ms     1551 to 1626 ms      0
h-2   machine  109        109          2190 ms   705 ms    2372 ms     2023 to 2104 ms      0
h-3   caller   174        174          2640 ms   198 ms    4088 ms     1596 to 1651 ms      0
h-4   machine  119        119          2513 ms   453 ms    2679 ms     2365 to 2409 ms      0
h-5   caller   183        183          2485 ms   195 ms    3324 ms     1733 to 1779 ms      0
  The times are from the order to crash on. A line of steps.txt says of each machine when it runs again. The next wait
  is the longest one after the machine was back (next_wait in tests/rounds/judge.py). The caller of h-1, h-3 and h-5
  stopped asking for work after 5291, 5626 and 5567 ms, so these three show no wait that came later. Why the machine
  of h-2 was slow once more in the moment it was back is not known.
  In guest.jsonl each machine is silent once more near the end, for 1.2 to 1.9 seconds. That is the caller's own pause: it
  has stopped the work and asks for the end of it only then.
  steps.txt ends with "3 processors run", and the server has 4. The crash came on another processor than the one that the
  server started with, and then Linux leaves that one out until the next ordinary start (docs/LIMITS.md).

The rounds b-2 to g-2 of this table lie in results/superseded now, as vx-b-2 to vx-g-2. They were recorded before form 5 of
a round, so the judges of today say INCOMPLETE recorded_before_form_5 for each, and no number of ours stands on them. What
follows is what the judges of that day said.

        judges' word for the crash             confirmed writes  on the disk after it  longest silence
first   not judged, see its README.txt         -                 -                     3264 ms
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
a-2, b-1  Set aside in results/superseded, with the reason: the judges say INCOMPLETE.
c-1, d-1  raise-next was an older build, which takes the empty folder of a removed machine for a machine. There was none.
e-1 to e-3 are one server, one after another, with an ordinary restart between them, and all programs of the three are the
        same (programs.txt). In each a request was on its way when the server crashed.
f-1, f-2  As e-1 to e-3, and the second Linux wakes its other processors. The machines went on after 1457 and 1387 ms, the
        caller had its answer a second later. Why the first data came a second late is not known.
g-1, g-2  And the monitors open the machines' taps while the network is still coming back. Here the data did not come
        late. In a try round that is not in this folder it did with these programs too: 1362 and 1811 ms are the good case.
b-1 to b-3 are one server, one after another, with an ordinary restart between them and nothing changed.
In b-2 and b-3 steps.txt names machines that do NOT go on. Those were removed before: their empty folders were still there.
Before `first` two crashes failed: no machine could be reached afterwards, because the network's namespace was lost.
Their raw files were written over and are not here.

A second pause: four to six seconds after the crash the server's own system starts the storage server anew, and the
machine's requests to its disk wait meanwhile. The caller of e-1 waited 495 ms there, e-2 952 ms, e-3 915 ms, g-1 881 ms
and g-2 857 ms. The caller of d-1 waited 1803 ms there, 5443 ms after the crash. In f-1 and f-2 the caller stopped asking
at about that time, so they do not show it. In h-1 to h-5 the storage server of the second Linux gives the disks back 4650, 5154,
4828, 6072 and 4722 ms after the crash (storage.txt), and no request that was on its way then waited longer than the next
wait of the table above.

What these rounds do not show
  who loads  In h-1 to h-5 the image of the second Linux is made and loaded by tests/rounds/next/server.sh, out of the same
  it         parts as the installer's own service (raise/install/arm.sh) and with the same `raise arm`, but not by that
             service. So they do not show a server that was left alone after the installation. The service's own image
             was made afterwards on the server of h-5, restarted: it is the same one, byte for byte (images.txt).
  a server   Each of h-1 to h-5 is the first crash of a new installation. A crash of a server that had one before is not
  with a     among them. e-1 to e-3 and b-1 to b-3 are such ones, of older programs.
  crash
  before it
  chance     e-1 to e-3 have one and the same seed (cases.json), so the crash comes at nearly the same moment of the work.
             So have all before them. f-1 and g-1 have another one, f-2 and g-2 a third.
  hardware   The server is a virtual one with 4 processors. Neither a real server nor its cards are in this folder, and no
             processor with AVIC switched on.
  machines   At most two at a time before h-1, 512 MiB and one disk each, with 2 processors (`first`: 1). In h-1 to h-5
             twelve, of 256 to 512 MiB. None that sleeps in the moment of the crash.
  storage    The pool is a file on the server itself. None that lies on other servers.
  the next   One crash for each start of the server. What a second crash does before the server was restarted is not here:
  crash      the machines are not protected then.
