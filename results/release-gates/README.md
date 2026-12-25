# What was played on the release of commit 59704e324c85 before it was used

25 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04. `tests/qemu/release.sh` made the release from the commit. The tests of the installer, of the look and of the refused disk ran on servers that were installed from that archive. `still.sh` makes our module and our first program itself, so it had them from the source of the same commit, beside virtax as its makers publish it. `tests/raid/run.sh` had `raise-next` from the archive. All servers are virtual ones, on one computer that did other work as well.

| What | Outcome | Raw file |
|---|---|---|
| The release made twice, the second time from empty folders and in a folder with a longer name | 82 of 82 files the same, and the archives too | `two-builds.txt`, `release.txt` |
| `tests/qemu/install.sh`: the installer, its refusals and the way back | 340 ok, 0 failed | `install-1.txt` |
| The same once more, on another server | 340 ok, 0 failed | `install-2.txt` |
| `tests/qemu/quiet.sh`: does the look of each minute still see what it has to see | 100 ok, 0 failed, 186 looks | `quiet.txt` |
| `tests/qemu/refused.sh`: the kept disk is refused at a start | 27 right, 0 failed | `refused.txt` |
| `tests/rounds/still.sh`: does anything go on beside a processor or a card that can still write | 12 of 12 rounds as they have to be | `still.txt`, and `still` with a folder for each round |
| `tests/raid/run.sh`: a server on two drives with the same content | 84 right, 0 wrong | `raid.txt` |

<!-- not a result: the table repeats the last lines of the files that it names -->

## The rounds of still.sh

Each round is a real panic of a virtual server. Two rounds of each kind: <!-- not a result: what was played -->

| Kind | What was planted beside the panic | Machines went on | Wanted |
|---|---|---|---|
| `whole` | nothing | 2 of 2 | yes |
| `less` | one processor was switched off before | 2 of 2 | yes |
| `late` | one processor hears the stop signal only after 1.5 s | 1 of 2 | only if that one has stopped too |
| `deaf` | one processor never hears it | 0 of 2, the processor is named, the kept disk was not opened | no |
| `stranger` | a card that is not on the list may write | 0 of 2, the card is named | no |
| `CONTROL-deaf` | as `deaf`, with the check taken out of our program | 2 of 2, beside a processor that wrote | the control has to go wrong |

<!-- not a result: counted in still.txt -->
The two pages that the control found changed, of 1,302,234, are what the check is there for: with it in place nothing goes on in that case. `bash tests/rounds/still.sh check results/release-gates/still` counts these rounds again from their files. <!-- not a result: the number is in still/CONTROL-deaf-1/console.txt and still/CONTROL-deaf-2/console.txt -->

In these rounds a small program stands where the machines would go on. In the round of `late` that did not go on, the processor had not answered in time and was named. <!-- not a result: what stands in still.txt -->

## One call that did not count

`refused.sh` was called twice. The call before the one above ended with code 2 after three minutes: "no second Linux waits on server 3" (`refused-asked-wrong.txt`). The script that started all these tests one after the other had left the installer's server running, and the test was sent to that one, from which our programs had been removed. So it asked a server without them and judged nothing. It was played again on a new server from the same archive, and that is the line in the table. <!-- not a result: what happened, and the code is in the file -->

## About the files

- The numbers in the first table are the tests' own counts, near the end of each file. Whoever counts the lines that begin with `ok` finds more in `install-1.txt`, `install-2.txt` and `refused.txt`: the installer prints such lines too, and they stand between those of the test.
- `quiet.txt` holds measured values of this release. Its lines that begin with FACT are set in by two spaces here, so that the numbers on our pages stay the ones of `results/watching-cost`, which were measured before. <!-- not a result: how the file was kept -->
- `two-builds.txt` leaves out the name of the folder in which the two archives were unpacked. The others are as the tests wrote them.
- The logs of the installer, of the look, of the refused disk and of the two drives end with what the computer under the servers had to report meanwhile: no program was ended for want of memory, and none because the drive filled up.
- `still.sh` did not end cleanly. After its last round it asks git for the name of the tree, and the tests lay there as an unpacked tree and not as a clone. So it stopped with code 128, before it wrote `where.txt` and the checksums and before it counted all rounds together. Both were done afterwards, the count with the command above. It came to the same 12 lines that the rounds had written one by one, and ended with 0. <!-- not a result: what happened, and the lines are in still.txt -->
- One word was taken out of the consoles in `still`, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it. The hash of a key that Ubuntu's kernel makes for itself is replaced by `still.sh` as in every round. Both files `SHA256SUMS` are of the files as they are here.

## What this does not show

- Whether somebody else gets the same bytes. Both builds were made by root on one computer. An earlier build by another user differed in some files.
- Machines of virtax that go on after a crash of their server. No test in this folder has one, and those rounds are in other folders.
- A real server. The cards, the IOMMU and the firmware are QEMU's.
