# The usual restart after two crashes, on a server with UEFI

A server that has come through two crashes in a row has to come back when somebody restarts it with `systemctl reboot`. On a virtual
server with UEFI it did not come back as usual in any of three tries. Once it hung. Once it reset a second time and then started. Once
QEMU stopped it. I looked for the cause and put one word on the line of my second Linux. With that word a virtual server with UEFI
came back as usual in 6 of 6.

All of this was played on one computer, on virtual servers with 4 processors: on 26 December 2026 between 20:27 and 21:10 UTC, and the
round m on 27 December at 00:27. **On a real server none of it is measured.** These are trials and no counted series.

## What I saw

A crash stops the other processors by an interrupt that cannot be held off (an NMI). Linux sends it to all of them at once, by one
broadcast. After a crash that was not on processor 0, that processor sleeps in my second Linux until the next restart. The broadcast of
a second crash is sent to it all the same. KVM's own trace says each time that it accepted such an interrupt for a processor. It does
not say what the processor did with it. Each restart that was traced, with UEFI:

| NMIs sent to processor 0 since the restart before | Restarts | As usual |
|---|---|---|
| 0 or 1 | 18 | 18 |
| 2, both by a crash | 3 | 0 |
| 2, the second one sent by hand | 2 | 0 |
| 2, the second one sent by the emergency restart itself, 1 ms before its reset | 2 | 0 |

The rounds b and f were not traced. So the three failures of b, which made me look, have no count of their own. Round c is the same two
crashes in a row, played by another script, with the trace.

To see whether the second one is enough, I took the release, de53afe1b, let it come through one crash, and sent processor 0 one
more by hand. The virtual server with UEFI failed at both restarts. Without that interrupt it came back in 3 of 3.

**The repair** is `no_ipi_broadcast=1` on the line of a Linux that is loaded for a crash. Linux then sends the interrupt to each
processor that runs, and these are the ones that it waits for. The server's own Linux does not get the word.

## The rounds

Each folder is one server that was made anew. A small machine ran in it, but for the two of `still.sh`, which has a stand-in.

- **As usual** means as at the restart before any crash: as many resets as there, and then Linux at once. With UEFI that is one reset.
- **It hung** means that nothing came on its console for 25 s after its reset. Then my script reset it from outside.
- Of the 10 restarts that were not as usual, 7 hung or were stopped, and Linux came after my reset. 2 reset a second time by themselves,
  and Linux came without me. In the last one, the third of b, my script reset the server and did not start it again.

**Without the word, one crash and nothing more.** On a virtual server with UEFI, with three builds and two ways to restart.

| Letter | Folder | Build | Before the restart | As usual | What else came | NMIs sent to processor 0 before a restart |
|---|---|---|---|---|---|---|
| f | [`grow-off`](grow-off) | the joined build | one crash, `raise grow` switched off | 6 of 6 |  | not traced |
| d | [`release`](release) | the release | one crash | 3 of 3 |  | 1 |
| e | [`still-once`](still-once) | `still.sh`, `ONCE=1` | one crash, `systemctl reboot --force` | 4 of 4 |  | 0 or 1 |

**Without the word, one crash and then something else.** On a virtual server with UEFI.

| Letter | Folder | Build | Before the restart | As usual | What else came | NMIs sent to processor 0 before a restart |
|---|---|---|---|---|---|---|
| g | [`release-interrupt`](release-interrupt) | the release | one crash, then one such interrupt by hand | 0 of 2 | it hung, QEMU stopped the server | 2 |
| j | [`release-emergency`](release-emergency) | the release | one crash, then `echo b > /proc/sysrq-trigger` | 0 of 2 | it hung, it hung | 2 |
| i | [`release-second-crash`](release-second-crash) | the release | one crash, then one that nothing rescues; it restarted by itself | 2 of 2 |  | 1 |

**Without the word, two crashes in a row.** On a virtual server with UEFI. b was planned for six rounds and ended after three, because
the server did not come back.

| Letter | Folder | Build | Before the restart | As usual | What else came | NMIs sent to processor 0 before a restart |
|---|---|---|---|---|---|---|
| b | [`two-crashes`](two-crashes) | the joined build | two crashes | 0 of 3 | it hung, 2 resets, QEMU stopped the server | not traced |
| c | [`still-twice`](still-twice) | `still.sh`, twice | two crashes, `systemctl reboot --force` | 0 of 3 | it hung, 2 resets, it hung | 2 |

**With the word, two crashes in a row.** h and k are on a virtual server with UEFI, l on one with SeaBIOS.

| Letter | Folder | Build | Before the restart | As usual | What else came | NMIs sent to processor 0 before a restart |
|---|---|---|---|---|---|---|
| h | [`one-by-one`](one-by-one) | the joined build, with the word | two crashes | 6 of 6 |  | 1 |
| k | [`processor-down`](processor-down) | the joined build, with the word | one crash, one processor taken down by hand, then the second crash | 1 of 1 |  | 1 |
| l | [`bios`](bios) | the joined build, with the word, and SeaBIOS | two crashes | 2 of 2 |  | 1 |

**With the word, one crash and then the restart of an emergency.** On a virtual server with UEFI. It is played like j, with
the word, but more than the word is different: it is the joined build and not the release, with 9472 MiB and not 8448, 2 GiB kept and not
1, and `raise grow` had run. The joined build without the word was not restarted in this way.

| Letter | Folder | Build | Before the restart | As usual | What else came | NMIs sent to processor 0 before a restart |
|---|---|---|---|---|---|---|
| m | [`emergency-with-word`](emergency-with-word) | the joined build, with the word | one crash, then `echo b > /proc/sysrq-trigger` | 2 of 2 |  | 1 |

- What the word does is in the traces of j and m. In j the restart sent its interrupt to three processors, and one of
  them was processor 0. In m it sent it to two others and not to processor 0, and the reset was asked for 1 ms later.
- The word matters only where processor 0 sleeps, so where the first crash was on another one. In round 4 of h it was on processor 0. So
  h has 5 rounds that try the word, and k one more. In the same way round 4 of f and round 4 of e crashed on processor 0 at once. In m
  neither crash was on processor 0, so both restarts try the word.
- l shows only that the word does no harm with SeaBIOS. Two crashes without it were not played there.
- The release is de53afe1b208c09a2c00ff13f55d13dd59431939. It has no `raise grow`.
- The joined build is 6db2bdf1b09a8c44240aaa62e945622cdd5c8f91, a lab commit, not public under this id ([its id here](../../../docs/COMMITS.md)), and is no release. "With the word" is the same build with only the
  program `raise` exchanged. Made once more without the word, that program was byte for byte the one of the joined build ([`made.txt`](one-by-one/made.txt)).
- Which programs of `raise` a server had was read off it before its first crash, in all rounds but c, e and m. The hashes are in `programs.txt` of
  each folder, and rounds of the same build have the same ones. m was given the program with the word, but its server was not asked: only
  its console shows that it had the word. c and e were played by another test, which kept only the hash of the second Linux' image (`image.txt`), and
  not the ones of its programs. These had been compiled
  about an hour before, from the tree 0cfe5f60545be9838227b515645befe64ef7b708 with a change in that test alone. That is my word, and
  [no hash shows it](../iommu/README.md#which-programs-were-played).
- I looked for the machine once in each round, after its last crash, and it was the same start as before. c and e have no machine. In b, h, k
  and l the server called itself protected again after both crashes, and in m after its one. In d, f, g, i and j that was not asked.
- The servers of the joined build had a kept region of 2 GiB. With 1 GiB that build took no machine of 512 MiB on a new server: a
  fault of mine in it, found on the same day, which has nothing to do with the restart.
- In k no interrupt was sent to the processor that was taken down at the second crash. It did not run from the moment when it was taken down
  until the next Linux started it, 3.9 s later.
- With SeaBIOS each restart has two resets, also the one before any crash. The firmware makes the second one itself.

## What I expected, and when I wrote it down

The times are from my own notes, which are not public. So they are my word and nothing that can be looked up here.

| Written at, UTC | Round | Expected | Came |
|---|---|---|---|
| 18:38:33 | b | three guesses for the cause, and what each would show. One was: something left over in processor 0, which had slept since the first crash, is delivered after the reset | not as usual |
| 20:35:26, after b | f, d, e | one reset each, no hang | yes, all of them |
| 20:35:26 | c | a hang or a second reset, in most rounds | yes, in each of three |
| 20:35:26 | g | as in b. If both restart as usual, the guess is wrong | as in b |
| 20:35:26 | h | as f | yes, 6 of 6 |
| 20:44:17, after f and before i | i | it restarts by itself, one reset each | yes |
| 20:44:17 | j | a hang or a second reset | yes, both hung |
| 20:56:21, in the first round of h, before a restart after a crash | h | one interrupt to processor 0 in each round, and none at the second crash | wrong in round 4: there the first crash was on processor 0, and the one interrupt came at the second crash |
| 20:56:21, before k | k | same machine, protected, no interrupt to the processor that is down, usual restart | yes |
| 20:56:21, before l | l | usual, one reset each | usual, but two resets each: I did not know that of SeaBIOS |
| 21:14:22, before m | m | usual, one reset each, and one interrupt to processor 0 before each restart | yes |

At 20:36:16, before g, I added to its line that the guess could also be not whole. The hang that made me look, at 13:03 on the same
day, is on [another page](../uefi). It was not traced.

## What went wrong in the test

- In b my own script reset the server by hand after QEMU had stopped it, and did not start it again. So the hangs from 20:31:20 on
  in its `look.txt` are the script's and not the server's. The round had been over before that and is counted as "QEMU stopped the server".
- Before b, at 19:44:43, I changed the build for the size of the kept region (see above). No crash of these rounds had been made then.
- The log of f says "the switch did NOT work". It did: `raise grow` said each time that it is switched off. The line in my script was wrong.
- The logs of g and j say "back from 2 of 2 usual restarts", and "back" after a number of seconds. That is after my own reset from outside.
- `look.txt` has the line "a usual start" for each Linux that begins soon after the reset before it, also after a second reset. And it says
  "NOT USUAL" at each second reset, also in `bios`, where that is usual. `count.py` compares each restart with the one before any crash.
- From 20:45:28 to 20:46:07 another test compiled on the same computer. That was during the end of d and the installation of g. `note.txt`
  in both folders says so, in words that I made plainer later.

## What this does not show

- What a real server does. There each processor and each card is reset by the board, and I did not try it.
- Where the second interrupt waits, or whether KVM or QEMU should take it away at a reset. I count what was sent and what came.
- That a virtual server never fails with the word after two crashes: 6 rounds that all hold leave room for up to 40 failures in 100 (at 95 %).
- What the word does after one crash and the usual restart. Without it that was no problem here.
- That the restart of an emergency never fails with the word: 2 of 2 leave room for up to 78 failures in 100. And that it was the word alone
  that helped in m, because the same build was not played without it.

## Count it again

    python3 tests/rounds/uefi/count.py results/again/restart/*/

It reads `look.txt`, which `look.py` wrote through QEMU's monitor, and `trace.txt`, which KVM told, and gives the last columns of the
tables. `tests/rounds/test_uefi_restarts.py` holds the tables against it. `tests/rounds/uefi/rounds.sh` plays such a round. It was made
out of the scripts of that evening, which were not in this repository yet, and it has played m. Before that it played rounds without a
crash. After the first two of them it did not end by itself, because it waited for its own log. That is repaired, and a test holds it.

| File | What is in it |
|---|---|
| `log.txt` | what the round said, with the installation. In m the last line named two folders of my computer, and I took them out |
| `programs.txt` | the hashes of my five programs, read off the server before its first crash. Not there in c, e and m |
| `image.txt` | in c and e: the hash of the image of the second Linux |
| `look.txt` | each reset, and at a hang what each processor did |
| `trace.txt` | each NMI that KVM accepted for a processor, and what was written to the ports that reset the server or switch it off. In some folders also the calls that start a processor (INIT, SIPI). perf says that it lost none. In `processor-down` also when the processor that was taken down ran: of that only the last time before each pause of more than 0.3 s, and the first one after it |
| `console.txt.xz` | what the server wrote on its console in these rounds. Taken out: one word, the name of an application in Ubuntu's own list of AppArmor profiles, because my check of what goes into this repository refuses it. `(name)` stands there now |
