# The makers' own proof of a release, with virtax alone and with my build: what is fixed before the first run

State: written on 31 December 2026, before any run of it. Nothing below has a result yet.

## Why

virtax's makers prove a release on real hosts with a script of their own, [`virtax/installer/try/hosts-proof`](../../virtax/installer/try/hosts-proof). It is in my tree as they published it in v0.1.19, byte for byte (SHA-256 `d638521c52782b43f73d7fdd1e45841c3961f925228afec0503fd154d9e3885e`). My build changes virtax's own programs. So the question is: does the virtax of my build still pass the test that its makers wrote for theirs?

## The two arms

Both are played by the same script, its stage `single` (one host is the whole cluster), with its own settings for everything that is not named here.

- **virtax alone:** the release v0.1.19 from its makers, with the sums of `tests/qemu/virtax.txt`.
- **My build:** the build that I hand in, `build-969a6ec05115`, as [the install page](../../docs/INSTALL.md#first-the-virtax-of-this-release) puts it in order: the files of v0.1.19 with my programs in the place of theirs (`tests/qemu/image.sh virtax ours`).

In both arms the script brings the release to the server itself, with that release's `virtax-install`, uses it, takes it off again and looks whether the server is as it was.

## The computer

- A public computer of GitHub (`ubuntu-24.04`). GitHub gives each job one by lot, and its processor is written down. No processor is left out.
- On it a virtual server with QEMU, as `./try` makes one (`tests/qemu/server.sh`): Ubuntu 24.04, Linux 7.0.0-56, 4 processors, 12 GiB of memory, a disk of 100 GB and no virtax. The script's cluster has a pool of 64 GiB, and that needs the larger disk.
- Each arm gets a new server from the same disk. Both arms run on the same computer, one after the other. On a computer with an odd number virtax alone comes first, on one with an even number my build.
- The server's way to the internet goes through the computer that it runs on, by the same network card on which it is called.

## The rule

The script decides, and nothing of mine does. An arm has passed when the script's last line is `PASS`, and has failed when it is `FAIL (n)`. Beside that I give three counts of what it printed: its lines with `ok:`, its lines with `FAILED:`, and its lines that say that something `is left out`. As I read the script, a whole run has 28 lines with `ok:`, and one thing is left out: the `blink` service, for which the script wants an image that I do not have.

**No result** is an arm whose script ended with neither of the two words, or never ended, or never began because the computer went away, fell silent or could not make the server. Computers with an AMD EPYC 7763 have fallen silent before. Such an arm is listed with the reason. It is not left out, and it is not played again.

## One thing that GitHub's network may take away

The script asks a machine to send two pings to 1.1.1.1. As far as I know GitHub's network lets no ping out. The trial below shows it: before the server starts, the computer under it sends the same two pings itself.

- When it gets an answer, nothing is changed.
- When it gets none, this check says nothing about virtax, and both arms have to fail it in the trial. In the count the computer under the server then answers a ping to 1.1.1.1 in the place of 1.1.1.1, by one rule of its firewall, in both arms. The line `it reaches the outside` then shows that the ping left the machine and the server and that its answer came back into the machine, and no more. The README will say so. All else, names and images too, still comes from the internet.

## What is played

1. **The trial:** one computer, both arms, without that rule. It is listed with its result and not counted. When the workflow has to be changed because of it, the change is written here with its reason, and there is one more trial. All trials are listed.
2. **The count:** ten computers, numbers 1 to 10, both arms on each, twenty runs of the script. Nothing is changed from its first run on. When fewer than five computers gave a result in both arms, ten more computers are played, once.

Every run is listed, with its number on GitHub, its processor and what the script printed.

## What I expect

`PASS` in both arms. When my build fails a check that virtax alone passes, the README of this folder and [the limits](../../docs/LIMITS.md) say so.

## What it does not show

- **Not my build's own part.** The script crashes nothing. My build's installer is not called, so no memory is kept, no second Linux waits, and nothing of what my build does after a crash is tested.
- One host. No machine moves to another one.
- A virtual server on a virtual computer. No time that the script prints is a measurement.
- A small system in the machines (`busybox`), for some minutes.
- A check that passes in ten runs can still fail in one of a hundred.

## Added on 31 December 2026, 18:07 UTC, after two trials and before the count

Everything above stands as it was before the first run. This is what the two trials showed, what is changed because of them, and what is listed beside the verdicts from here on.

**The trials.** Both had an Intel processor.

- [Run 53010444292](https://github.com/StephenSook/as-you-were/actions/runs/53010444292), pings as they are, virtax alone first: `FAIL (1)` in both arms, 27 lines with `ok:` in each. The one line that failed is `it does not reach the outside`, in both. The computer's own two pings had no answer either.
- [Run 53012429916](https://github.com/StephenSook/as-you-were/actions/runs/53012429916), pings answered by the computer under the server, my build first: `PASS` in both arms, 28 lines with `ok:` in each.

**My guess about GitHub's network was too wide.** The second computer let its own two pings out, and the first one did not. So the rule of the firewall is not for all computers of the count: each one sends its two pings first, and the rule is set only where none gets an answer. The list says for each computer which it was.

**Which programs ran** is now read from the server while the script uses it: the SHA-256 of each running program of virtax is held against the file of the release that the arm is about. When one differs, the arm played the wrong build and is no result. The trials did not look at that.

**One thing that the script does not judge, and that differs.** At its end the script stops virtax's control plane first and its storage server after it. What the storage server has not yet brought to the pool then finds no room there, because the control plane gives it out, and virtax's own limit for this wait is 100 s (`push_before_stop_seconds`). In both trials the storage server of my build waited for about 100 s, and that of virtax alone ended in about a second. The script says `ok` to both. From here on the list says for each arm how long that took and whether something was left. It decides nothing about `PASS` or `FAIL`, and I tell it whatever it shows. Why it is so is not known.

**What comes now:** one more trial, because the workflow was changed. When it needs no change, the ten computers of the count follow, on the same commit.
