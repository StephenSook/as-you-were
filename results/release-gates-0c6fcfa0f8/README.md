# What was played on the release of commit 0c6fcfa0f832 before it was used

27 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04. `tests/qemu/release.sh` made the release from the commit, a lab commit, not public under this id ([its id here](../../docs/COMMITS.md)). All servers are virtual ones, on one computer that did other work as well. The same page for the release before is [`release-gates`](../release-gates/README.md), of de53afe1b. <!-- not a result: where and with what it was played -->

| What | Which programs ran | Outcome | Raw file |
|---|---|---|---|
| The release made twice, the second time from empty folders and in a folder with a longer name | the two archives | 83 of 83 files the same, and the archives too | `two-builds.txt`, `release.txt` |
| `tests/qemu/install.sh`: the installer, its refusals and the way back | the archive, installed | 360 ok, 0 failed | `install.txt` |
| `tests/qemu/quiet.sh`: does the look of each minute still see what it has to see | the archive, installed | 103 ok, 0 failed, 190 looks | `quiet.txt` |
| `tests/qemu/refused.sh`: the kept disk is refused at a start | the archive, installed | 27 right, 0 failed | `refused.txt` |
| `tests/raid/run.sh`: a server on two drives with the same content | `raise-next` of the archive | 84 right, 0 wrong | `raid.txt` |
| `tests/rounds/still.sh loads`: when does my loader say that a server is protected, and when not | made new from the same commit | 114 ok, 0 failed | `loads.txt`, and `loads` for how it was made |
| `tests/rounds/still.sh`: does anything go on beside a processor or a card that can still write | made new from the same commit | 12 of 12 rounds as they have to be | `still.txt`, and `still` with a folder for each round |

<!-- not a result: the table repeats the last lines of the files that it names -->

`still.sh` makes my module and my first program itself, because its rounds need a program in the place of the machines. So its two lines say what the source of this commit does, and not what the bytes of the archive do. Beside them ran virtax as its makers publish it.

**The installer's test.** It plants what a crash leaves between the two halves of two steps of the installer. Before the two repairs of those steps, two more of its older checks failed than I had expected, and they show that the old installer did real harm after its own removal ([`installer-halves`](../installer-halves/README.md)). With this release all of its checks passed, the new ones among them, and so did the check that a look of `raise-watch` that never comes to its end counts as one. <!-- not a result: what install.txt says -->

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
The two pages that the control found changed in each of its rounds, of 1,302,234, are what the check is there for: with it in place nothing goes on in that case. `bash tests/rounds/still.sh check results/release-gates-0c6fcfa0f8/still` counts these rounds again from their files. <!-- not a result: the number is in still/CONTROL-deaf-1/console.txt and still/CONTROL-deaf-2/console.txt -->

In these rounds a small program stands where the machines would go on.

## About the files

- The numbers in the first table are the tests' own counts, near the end of each file. Whoever counts the lines that begin with `ok` finds more in `install.txt` and `refused.txt`: the installer prints such lines too, and they stand between those of the test.
- `quiet.txt` holds measured values of this release. Its lines that begin with FACT are set in by two spaces here, so that the numbers on my pages stay the ones of `results/watching-cost`, which were measured before. <!-- not a result: how the file was kept -->
- Each line in which a test server said its address is kept without the address. `refused.txt` is two files: first the one of the restart that made its server, then the one of the test.
- `journal.txt` says what the journal of the computer under the servers holds in the window of each gate: no program was killed for want of memory, no drive was full, neither ssh nor the journal stopped, and Ubuntu upgraded nothing. Its last line shows that the same patterns do find such lines at other times on that computer. <!-- not a result: what journal.txt counts -->
- One word was taken out of the consoles in `still`, the name of an application in Ubuntu's own list of AppArmor profiles, because my check of what goes into this repository refuses it. The hash of a key that Ubuntu's kernel makes for itself is replaced by `still.sh` as in every round. Both files `SHA256SUMS` are of the files as they are here.

## The release after this one

The next release, of commit 592c7376d606, changed one file in `virtax/`, and that file is a test: `virtax/worker/storage/tests/engine/kept.rs`. Still, five of virtax's six programs in that release are not byte for byte the ones of this release. `next-release/bindiff.py` shows where they differ. <!-- not a result: what the folder holds -->

`release.sh` puts the tree of `virtax/` into a git repository of its own and commits it there with a fixed name and time, because virtax's scripts ask git for their files. virtax builds the id of that commit into its programs, and Go writes it into the worker as `vcs.revision`. A new tree gives a new id. `bindiff.py` computes the id from the id of the tree, finds it in the programs, and puts each byte that differs into one of seven places: the 40 letters of that id, its first 12, the 40 letters of my own commit (`VIRTAX_COMMIT` of `release.sh`), their first 12 (`VIRTAX_RELEASE`), the 8 bytes of a `movabs` instruction that the compiler made of a piece of one of these ids, and the two build ids that the linkers write. A byte in no such place makes the check fail. <!-- not a result: how the check works -->

| Program | Bytes that differ | Where they are |
|---|---|---|
| `virtax-worker` | 168 | the build id 20, Go's build id 58, the commit of `virtax/` 78 in two places and 12 in a third |
| `virtax-vmm` | 32 | the build id 20, the commit of `virtax/` 12 |
| `virtax-control` | 99 | the build id 20, the commit of `virtax/` 12, my commit 39 and 12, two `movabs` 16 |
| `virtax-ingress` | 32 | the build id 20, the commit of `virtax/` 12 |
| `virtax-install` | 0 | |
| `vx` | 87 | the build id 20, my commit 39 and 12, two `movabs` 16 |

<!-- not a result: counted in next-release/bindiff.txt -->
Where 40 letters stand, 39 differ, because both pairs of ids have the same letter in the 16th place. Each pair of programs has the same length, and the ids stand in the same places in both. `next-release/selftest.txt` is the same check with one byte flipped in the middle of the second `virtax-vmm`: it finds that byte in no place and fails, so the check can fail. To check it again, with the programs of the two archives in `old` and `new`: <!-- not a result: what the files say -->

```
python3 -I results/release-gates-0c6fcfa0f8/next-release/bindiff.py \
  0c6fcfa0f832384c4eae844b706a80969fa05be1 592c7376d606797c97b037ce492cca5baa9936fc \
  602ee0bd33a17d0123b0cee9e635ac06d9eef5e5 de90dd701891ac41cfb1fd255b9afea95cfa77c6 \
  old/virtax-worker new/virtax-worker old/virtax-vmm new/virtax-vmm
```

## What this does not show

- Whether somebody else gets the same bytes. Both builds were made by root on one computer.
- Machines of virtax that go on after a crash of their server. No test in this folder has one, and those rounds are in other folders.
- A real server. The cards, the IOMMU and the firmware are QEMU's.
- That the two build ids follow from the rest of each file. The linkers make them so, but this check did not compute them again.
