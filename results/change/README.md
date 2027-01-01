# Another Linux under a running machine: a side build

**This is not in the build that I hand in.** That one is [`build-969a6ec05115`](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115). `raise patch` is a side build of 27 December 2026. Its code is [one commit, `1e70cd4f9733`](https://github.com/StephenSook/as-you-were/commit/1e70cd4f973304c25e3d9027a77208f792531929), on the branch [`side/patch-day`](https://github.com/StephenSook/as-you-were/tree/1e70cd4f973304c25e3d9027a77208f792531929). It is not in `main`, and no test of the build that I hand in says anything about it.

- **Virtual servers only,** all on one computer. I never tried it on a real server.
- **One small machine** of 512 MiB on the server, and in some rounds the machine of the register test beside it.
- **The parts below are never added together.**

I kept it out because the plans of my tests on real servers already named another build. With this one in it, they would have been tests of an older build.

## What it does

`raise patch --kernel <version>` was told to a virtual server on which a virtax machine ran, and the server went over from Ubuntu's `7.0.0-56-generic` to `7.0.0-44-generic`, or back. In each series of 14 changes, 13 went to the other version, and one (`fresh-1`) was a fresh start of `7.0.0-56-generic`. Nothing crashed. The machine ran on in the other Linux with the same memory, the same two open connections and the same disk. The side commit says [how it is done](https://github.com/StephenSook/as-you-were/blob/1e70cd4f973304c25e3d9027a77208f792531929/docs/DESIGN.md#another-linux-on-purpose), [how to use it](https://github.com/StephenSook/as-you-were/blob/1e70cd4f973304c25e3d9027a77208f792531929/docs/INSTALL.md#another-kernel-while-the-machines-run) and [what it cannot do](https://github.com/StephenSook/as-you-were/blob/1e70cd4f973304c25e3d9027a77208f792531929/docs/LIMITS.md#the-whole-list).

| Part | Kept region | Changes in which the machine went on | Silence that the caller heard: the middle one | the longest |
|---|---|---:|---:|---:|
| [`again`](again/summary.txt) | 2 GiB | 14 of 14 | 1,267 ms | 3,291 ms |
| [`one`](one/summary.txt), which did not come to its end | 2 GiB | 14 of 14 | 1,225 ms | 3,555 ms |
| [`eight`](eight/summary.txt) | 8 GiB | 2 of 2 | 1,580 and 3,712 ms | |

In `again` and `one` the silence was taken in thirteen of the fourteen: the machine under odd registers has no caller. These are times of virtual servers on one computer, and no promise for a real one.

## Which build this is

The rounds were played with a release of 0eca1af5444effce1a4f11d12a8657031a9d2650, a lab commit, not public under that id ([its id here](../../docs/COMMITS.md)). `tests/qemu/release.sh` made the release, and its own installer installed it. In the side commit `virtax/`, `raise/` and `tests/` are those of the lab commit, byte for byte. Its front page has a note on top, and two pages of documentation are older. Look yourself:

| `git rev-parse 1e70cd4f9733:<folder>` | says |
|---|---|
| `virtax` | `6226ff96e8fa4dfbe06563b6c9ca5d72b15f990b`, which `begun.txt` of each part has too |
| `raise` | `edd5e484d90e5e9dd2e04b6c368c6bdeda6792c0` |
| `tests` | `42b8dbe8740ad4d8935c9310d86eadadeb917b4a` |

`git diff 1e70cd4f9733~1 1e70cd4f9733` shows all that the side build adds to a commit of `main`'s own history. The tests were those of 1bd42116b4d2 for part `one` and of 9e711e748481 for the two others, lab commits as well. In both, the three folders are the same as here.

## The release is not published

It was made for these rounds and never left my test computer. `begun.txt` and `log.txt` of each part name an address on GitHub for it, because the program that makes a release writes down where it would be. **There is nothing at that address.** The two files stay as they were written. What was installed had these sums:

| File | Bytes | SHA-256 |
|---|---:|---|
| `as-you-were-0eca1af5444e-x86_64.tar.xz` | 46,614,972 | `0d4a756b966ce9715f9c240f28d48a9ab3ce134d214a7fc39e240562677c40d3` |
| `as-you-were-0eca1af5444e-source.tar.gz` | 114,669,007 | `bd13f2793745c2ef8be773191ea369ed1f05031a4e05678d81a13889901f3b54` |
| `as-you-were-0eca1af5444e-glibc-2.39-0ubuntu8.14-source.tar` | 19,066,880 | `278390fa557eca32a931dadf6aa7831444d96d36829c1c38989d6e768b2213c7` |

Whoever wants to play the rounds makes a release from the side commit. It gets other sums, because each release names its commit. I did not make one.

## The plan, and what came

[`PLAN.txt`](PLAN.txt) was written before the first round that counts and is as it was then. It was not public then. Its SHA-256 is `b5976b631ab9d8b32932746ef4bd9f7a4d2fea928322a0bf7339672b799e2c1c`, and it stands in each `log.txt`, written before the first server of that part started. Then it was called `PLAN.md`: [the same file in the side commit](https://github.com/StephenSook/as-you-were/blob/1e70cd4f973304c25e3d9027a77208f792531929/results/change/PLAN.md) is easier to read.

1. Part `one` played seventeen rounds and `odd-1` from 22:37 to 22:45 UTC on 27 December 2026, and each was as the plan says. Then the script stopped before the last control: it could not put the module for that round on the server. The fault was in the script, and [`AGAIN.txt`](AGAIN.txt) says which. That page was written before anything was played again.
2. Part `again` is the same from its beginning, on a new server, from 22:47 to 22:56. It came to its end, and all of its eighteen rounds and `odd-1` were as the plan says.
3. Part `eight` followed at 22:56, and both rounds were as the plan says.

## The rounds of `again`

| Round | Linux after it | Silence, ms | Whole and protected again after, ms | Memory that stays away, MiB |
|---|---|---:|---:|---:|
| `again-change-1` | 44 | 3,291 | 6,998 | 350 |
| `again-change-2` | 56 | 1,272 | 2,569 | 254 |
| `again-change-3` | 44 | 1,411 | 3,022 | 254 |
| `again-change-4` | 56 | 1,267 | 2,757 | 254 |
| `again-change-5` | 44 | 1,209 | 2,523 | 254 |
| `again-change-6` | 56 | 1,044 | 2,315 | 254 |
| `again-change-7` | 44 | 1,169 | 2,432 | 254 |
| `again-change-8` | 56 | 1,267 | 2,462 | 254 |
| `again-change-9` | 44 | 1,764 | 2,513 | 254 |
| `again-change-10` | 56 | 1,209 | 2,466 | 254 |
| `again-fresh-1` | 56, a fresh start of it | 1,135 | 2,303 | 254 |
| `odd-1` | 44 | no caller | 2,317 | 254 |
| `again-odd-2` | 56 | 1,156 | 2,641 | 254 |
| `again-second-1` | 44, with a module made from another source | 1,294 | 2,658 | 254 |

- The silence is what the caller of the machine heard. "Whole and protected again" is counted from the moment in which the next Linux began to count, so it leaves out the first part of its start. Both come from the raw files: `rounds.jsonl` and the last line of `steps.txt`.
- The memory that stays away does not grow from change to change. All four processors ran after each of them.
- In every change none of the server's processors ran one of a machine when they stopped. In the two crashes on purpose, `after-1` and `again-after-1`, it was one and two of four.
- The change right after the usual start of a server takes about two seconds longer than the ones after it, in all three parts. The same was seen with crashes ([`first-crash`](../first-crash/README.md)), and I do not know why.
- `odd-1`: a machine that holds an odd value in 80 registers went on, and each one that it compared was the same afterwards. In `one` it compared all 80. In `again` it compared 76: it leaves out the four in which the processor notes its last branches, while that goes on.

## The controls

- **A "no" changes nothing.** For 44 there was a module that reads kept memory of format 5, and the server has format 4. `raise patch` said so and named both, the same Linux ran on, the machine's connections went on, and the server was still protected (`refused-1`, `again-refused-1`).
- **The judges see it when a machine does not go on.** In `again-lying-1` the module says format 4 in its file and reads format 5, so no look before the change can see it. The other Linux did not take the kept memory, the server restarted, and both judges say FAIL `guest_restarted`. The caller waited 6,871 ms for a machine that had started again from its disk. The 206 numbers that it had confirmed were on that disk.
- **After fourteen changes a crash is still survived.** `again-after-1` is one planted panic on the server that had gone over fourteen times: PASS `crash_survived`, 1,083 ms.

## How to count again

The judges of `main` do not know a round of this kind. Those of the side commit do, and [`script/change_sum.py.txt`](script/change_sum.py.txt) asks both of them about each round again, from the raw files in the archives, and holds what they say against the plan. It needs Python and Go, on Linux:

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were
git worktree add ../patch-day 1e70cd4f9733
cp -r results/change/one results/change/again results/change/eight ../patch-day/results/change/
cp results/change/script/change_sum.py.txt ../patch-day/tests/rounds/change_sum.py
cd ../patch-day
python3 tests/rounds/change_sum.py --check results/change/one results/change/again results/change/eight
```

That program was written after the build and is not in the side commit. On `main`, [`test_change_page.py`](../../tests/rounds/test_change_page.py) holds this page to the rows that the judges wrote in the archives. It asks no judge.

[`script`](script) has what was played: `series.txt` is the script, `other-module.txt` puts another module on a server, and `other-module-of-the-first-run.txt` is that one with its fault. `variants.txt` made the three modules of the controls. The paths in them are those of my test computer.

Before a round's files are shown `run.py` searches them for the keys of its server. The short texts beside them (`before.txt`, `after.txt`, `change.txt`, `steps.txt`, `log.txt`) it does not know. They were read for long random words, and there were only checksums and names.

## Tried by hand, and in no number

- **A Linux that hangs.** The image for 44 had a program in the place of my first one that never does anything. The server went over at 23:05:16 UTC, and then nothing answered and its console said nothing more. That was so for more than three and a half minutes, until it was switched off and on. A later build than this one was used for that. The limits in the side commit are older and still say that I did not try this.
- **A machine that would end, and that is there only later.** A later lab commit, 857f46525182, which is not public, asks about each machine once more after the other Linux is loaded. A planted program said "this one would end" only the second time. Then the change was not made, the other Linux was taken away again, and the server was protected as before. **The side commit does not ask that second time.** A machine that somebody starts while the other Linux is being loaded can be lost there.

## What this does not show

- Real servers. These are virtual ones with four processors on one kind of processor, an AMD EPYC 4345P, and one machine or two on each.
- Any other pair of kernels. `raise patch` refuses each one that was not tried.
- Several servers of a cluster, one after the other.
- How often it goes wrong. Fourteen changes of one server are too few to say.
- A server under load, or a machine that is just being moved, made or hibernated.
