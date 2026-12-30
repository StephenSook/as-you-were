# What was played on the release of commit daaf1fff1e64 before it was used

27 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04. `tests/qemu/release.sh` made the release from the commit. It and the others on this page are lab commits, not public under these ids ([their ids here](../../docs/COMMITS.md)). All servers are virtual ones, on one computer that did other work as well. The same page for an earlier release is [`release-gates-0c6fcfa0f8`](../release-gates-0c6fcfa0f8/README.md), of 0c6fcfa0f832. <!-- not a result: where and with what it was played -->

This release has a repair that is meant to keep a graphics unit that offers no reset off the bus through every later crash, also when the second Linux loads the next one again in between. [My limits](../../docs/LIMITS.md) say what was played of it. Its other programs are those of the release of 592c7376d606, made earlier the same evening, but for the commit id in two of them: see [the programs](#the-programs). <!-- not a result: what is new in this release -->

| What | Which programs ran | Outcome | Raw file |
|---|---|---|---|
| The checks before the release: shellcheck, the tests that need no server, fmt and clippy, and the tests of my programs | made new from the same commit | all of them passed | `release-checks.txt` |
| The tests of `raise-first` and `raise-next`, as root in a test server of their own | made new from the same commit | 117 of 117 and 71 of 71 passed | `init.txt` |
| The release made twice, the second time from empty folders and in a folder with a longer name: the first try | the two archives | not a result: the computer ran out of memory and its kernel stopped the build | `two-builds-killed.txt` |
| The same, the second try | the two archives | 83 of 83 files the same, and the archives too | `two-builds.txt`, `release.txt` |
| `tests/qemu/install.sh`: the installer, its refusals and the way back | the archive, installed | 360 ok, 0 failed | `install.txt` |
| `tests/qemu/quiet.sh`: does the look of each minute still see what it has to see | the archive, installed | 103 ok, 0 failed, 190 looks | `quiet.txt` |
| `tests/qemu/refused.sh`: the kept disk is refused at a start | the archive, installed | 27 right, 0 failed | `refused.txt` |
| `tests/raid/run.sh`: a server on two drives with the same content | `raise-next` of the archive | 84 right, 0 wrong | `raid.txt` |
| `tests/rounds/still.sh loads`: when does my loader say that a server is protected, and when not | made new from the same commit | 114 ok, 0 failed | `loads.txt`, and `loads` for how it was made |
| `tests/rounds/still.sh`: does anything go on beside a processor or a card that can still write | made new from the same commit | 12 of 12 rounds as they have to be | `still.txt`, and `still` with a folder for each round |

<!-- not a result: the table repeats the last lines of the files that it names -->

`still.sh` makes my module and my first program itself, because its rounds need a program in the place of the machines. So its two lines say what the source of this commit does, and not what the bytes of the archive do. Beside them ran virtax as its makers publish it.

**The tests of the programs of the second Linux.** `raise-first` and `raise-next` are programs of an init, so their tests do not run on the computer that builds. Each test program ran as root in a fresh test server without virtax, with the ignored tests too. The test of the list of devices reads the sources of `virtax/worker`, so they were there at the same place. Every program ended well, and as many tests passed as the source has. <!-- not a result: how init.txt was made -->

## The first try of the two builds

At 22:02:29 UTC the computer had no more free memory, and its kernel stopped one process: the compiler of `virtax-worker` in the second build, the one that its rules stop first. The build ended there, and nothing was compared. No other process was stopped then or later in these windows. The second try ran from 22:12:03 to 22:24:57 UTC in a folder with another name, because the one of the first try was still there. <!-- not a result: what journal.txt and two-builds-killed.txt say -->

## The programs

[`programs.txt`](programs.txt) holds each of virtax's programs of this release against those of the release of 592c7376d606. That release had the same tree of `virtax/`, so the commit that `release.sh` makes of it is the same, and `virtax-worker`, `virtax-vmm`, `virtax-ingress` and `virtax-install` are the same byte for byte. `virtax-control` and `vx` differ only where my own commit id stands in them, and in their build ids. The check is [`bindiff.py`](../release-gates-0c6fcfa0f8/next-release/bindiff.py) of the page before. <!-- not a result: what programs.txt says -->

[`files.txt`](files.txt) holds the SHA-256 of each file of the two releases that differs. Of the 83 files five differ: `raise`, the list of sums beside it, `manifest.json`, `virtax-control` and `vx`. So of my own programs only `raise` changed. <!-- not a result: what files.txt says -->

## The rounds of still.sh

Each round is a real panic of a virtual server. Two rounds of each kind: <!-- not a result: what was played -->

| Kind | What was planted beside the panic | Machines went on | Wanted |
|---|---|---|---|
| `whole` | nothing | 2 of 2 | yes |
| `less` | one processor was switched off before | 2 of 2 | yes |
| `late` | one processor hears the stop signal only after 1.5 s | 2 of 2, it had stopped before the check | only if that one has stopped too |
| `deaf` | one processor never hears it | 0 of 2, the processor is named | no |
| `stranger` | a card that is not on the list may write | 0 of 2, the card is named | no |
| `CONTROL-deaf` | as `deaf`, with the check taken out of my program | 2 of 2, beside a processor that wrote | the control has to go wrong |

<!-- not a result: counted in still.txt -->
The two pages that the control found changed in each of its rounds, of 1,302,234, are what the check is there for: with it in place nothing goes on in that case. `bash tests/rounds/still.sh check results/release-gates-daaf1fff1e/still` counts these rounds again from their files. <!-- not a result: the number is in still/CONTROL-deaf-1/console.txt and still/CONTROL-deaf-2/console.txt -->

In these rounds a small program stands where the machines would go on.

## About the files

- The numbers in the first table are the tests' own counts, near the end of each file. Whoever counts the lines that begin with `ok` finds more in `install.txt` and `refused.txt`: the installer prints such lines too, and they stand between those of the test.
- `quiet.txt` holds measured values of this release. Its lines that begin with FACT are set in by two spaces here, so that the numbers on my pages stay the ones of `results/watching-cost`, which were measured before. <!-- not a result: how the file was kept -->
- Each line in which a test server said its address is kept without the address. `refused.txt` is two files: first the one of the restart that made its server, then the one of the test. `two-builds.txt` is the log of the second try without three lines of the job around it: how much room the drive had before and after, and how the job ended.
- `journal.txt` says what the journal of the computer under the servers holds in the window of each gate. Its one stop for want of memory is counted twice in each window that holds it, in the two lines that the kernel writes for it, and in the window of `install.sh` too, which ran at that time beside the build. Its list under the table names the one process. No drive was full, neither ssh nor the journal stopped, and Ubuntu upgraded nothing. Its last line shows that the same patterns do find such lines at other times on that computer. <!-- not a result: what journal.txt counts -->
- One word was taken out of the consoles in `still`, the name of an application in Ubuntu's own list of AppArmor profiles, because my check of what goes into this repository refuses it. The hash of a key that Ubuntu's kernel makes for itself is replaced by `still.sh` as in every round. Both files `SHA256SUMS` are of the files as they are here.

## What this does not show

- Whether somebody else gets the same bytes. Both builds were made by root on one computer.
- Machines of virtax that go on after a crash of their server. No test in this folder has one, and those rounds are in other folders.
- A real server. The cards, the IOMMU and the firmware are QEMU's.
- That the build ids follow from the rest of each file. The linkers make them so, but this check did not compute them again.
