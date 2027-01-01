# The makers' own proof of a release: neither virtax alone nor my build passes it on every computer

virtax's makers prove a release on real hosts with a script of their own, [`hosts-proof`](../../virtax/installer/try/hosts-proof). My build changes virtax's own programs. So I ran that script on GitHub's public computers with their release v0.1.19 alone and with the virtax of the build that I hand in, `969a6ec05115`, both on the same computer, one after the other. [The plan](PLAN.md) was public before the first run, and what I added to it later has its date there.

**It crashes nothing.** It asks whether virtax still works with my changes in it, and says nothing about what my build does after a crash.

| Series | Processor | virtax alone, `PASS` | My build, `PASS` |
|---|---|---:|---:|
| The count, 10 computers | Intel, two kinds | 6 of 7 <!-- fact: hosts-proof-plain-passed-intel --> | 6 of 7 <!-- fact: hosts-proof-ours-passed-intel --> |
| | AMD EPYC 7763 | 0 of 1, and 2 without a result <!-- not a result: in counted.txt, by processor --> | 0 of 2, and 1 without a result <!-- not a result: in counted.txt, by processor --> |
| A second one, 14 computers | AMD EPYC 9V45 | 3 of 4 <!-- fact: hosts-proof-amd-plain-passed-9v45 --> | 4 of 4 <!-- fact: hosts-proof-amd-ours-passed-9v45 --> |
| | AMD EPYC 9V74 | 3 of 9, and 1 without a result <!-- fact: hosts-proof-amd-plain-passed-9v74, hosts-proof-amd-no-result --> | **1 of 10** <!-- fact: hosts-proof-amd-ours-passed-9v74 --> |

`PASS` is the script's own word. It has 28 checks for one host, and a run that passed met all of them.

- **On the EPYC 9V74 my build passed less often than virtax alone.** On three of these computers virtax alone passed and my build did not, on one it was the other way round. So few computers do not show whether that is chance. It would fit what [the limits](../../docs/LIMITS.md) say: on such computers a machine of my build starts and answers more slowly. <!-- not a result: read off counted.txt, computer by computer -->
- **Why there is a second series:** in the count everything that passed was on Intel, and there my build keeps no machine. What it is for works on processors by AMD alone.

## What failed

The same kinds of checks failed with both builds. This is the second series, where most of it happened:

| What the script did not see | virtax alone, of 13 runs | My build, of 14 runs |
|---|---:|---:|
| A machine's new size, inside of it after 15 s | 6 | 7 |
| The machine's count, after a wake or in a machine made from a saved point | 3 | 4 |
| A public port, at the first and only try | 1 | 3 |
| A machine at all, and there the script ends | 1 | 1 |
| Something else | 2 | 3 |

<!-- not a result: the lines "Which checks failed" of counted.txt -->

- **The port:** the script asks once. On computer 3 of the count, with virtax alone, the port did not answer at that one try ([`printed.txt`](3/plain/printed.txt)). I did not find in the server's log when the port was in place.
- **The count:** a little loop in the machine empties its file before each number that it writes, so a look in between finds nothing. That can be the reason where the next look has a number. I have not shown it.
- **The size and the rest:** a machine there is one inside of two virtual computers, and on these processors that is slow with virtax alone too. The script was made for real hosts and gives 15 or 30 s.
- **On an EPYC 7763 it went both ways.** On computer 1 virtax alone got no machine, and my build met 20 checks and missed 8. On computer 2 and in the third trial my build did not get a machine that virtax alone got.

**Four arms have no result.** I end the script after 45 minutes. In three of them, all with virtax alone, it was still waiting for a machine then. In the fourth, computer 9 of the count, my build never began, because the web server of the script that I had just ended still held the port. That was a fault of my wrapper. It was repaired before the second series.

[`counted.txt`](counted.txt) has every check that failed, and [`runs.txt`](runs.txt) every computer with its run and its job on GitHub, those that did not play too. The folder of each computer has what the script printed, and for a run that did not pass the server's log.

## The four trials

They are listed and not counted. In the first one both arms failed one check, `it does not reach the outside`: the script sends two pings to 1.1.1.1, and the network of some of GitHub's computers lets none out. The computer's own two pings had no answer there either. **On such computers the computer under the server has answered these two pings itself since then,** in both arms. The second trial is the exception that [the plan](PLAN.md) names: pings got out there, and the computer under the server answered them all the same. There this check shows that a ping left the machine and the server and that its answer came back, and not that it reached the internet. Names and images did come from there. In the second and the fourth trial both arms passed, in the third, on an EPYC 7763, both failed.

## One thing beside the verdict

At its end the script stops virtax's control plane before its storage server. When that one still has something to bring to the pool, it gets no room there any more, because the control plane gives it out, and it waits for virtax's own limit of 100 s. After two trials I took this for a fault of my build. The count shows no difference, though six waits cannot rule out that my build adds to it: it came in 3 of 9 and 0 of 14 runs with my build, and in 2 of 8 and 1 of 13 with virtax alone. <!-- fact: hosts-proof-ours-left-at-stop, hosts-proof-amd-ours-left-at-stop, hosts-proof-plain-left-at-stop, hosts-proof-amd-plain-left-at-stop --> What is left stays on the server's own drive, and by virtax's log it goes to the pool when the disk is used there again.

## What ran

- **The script** is the makers' own, `virtax/installer/try/hosts-proof` with its stage `single`: one host is the whole cluster. Each run held it against the file of their release v0.1.19 on GitHub before it began, and it was the same byte for byte. It brings a release to a host, starts machines there, and asks: do they find names and the outside, does a public port answer, do they take more and less memory and processors while they run, do they sleep and wake with their memory, does a machine made from a saved point go on, can a disk and a network be plugged into a running machine and pulled out again? Then it takes everything off the host and looks whether the host is as it was.
- **virtax alone** is the release v0.1.19 from its makers. Its `manifest.json` has the SHA-256 `177936fe58057e40...`.
- **My build** is the virtax of [`build-969a6ec05115`](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115), put in order as [the install page](../../docs/INSTALL.md#first-the-virtax-of-this-release) says. Its `manifest.json` has `8da1898ca974a50d...`, and its virtax names itself `0.1.19+ayw.0d54466d345b`, as in the other runs of that build ([`github-both-halves`](../github-both-halves/ours.log), [`github-long`](../github-long/README.md)). Four of the five programs that it puts on a server are not the makers' (`virtax-control`, `virtax-ingress`, `virtax-worker`, `virtax-vmm`), nor are the module in the kernel, `virtax-install` and `vx`. `virtax-console`, the units and what a machine starts from are theirs.
- **The host** was a virtual server on a public computer of GitHub: Ubuntu 24.04 with Linux 7.0.0-56, 4 processors, 12 GiB of memory. Each arm had a new one from the same disk, and both arms of a pair ran on the same computer. On odd computers virtax alone came first, on even ones my build.

While the script ran, the SHA-256 of the programs on the server was held against the release of the arm. That covers four of the five: the reading came before the program of the ingress node was there. In the first two trials it was not done. <!-- not a result: programs.txt in each folder -->

[`counted.py`](counted.py) counts all of it from what the script printed (`python3 results/hosts-proof/counted.py`), and `counted.txt` is what it says.

## What it does not show

- **It does not test what my build is for.** The script crashes nothing. My build's own installer was not called, so no memory was kept and no second Linux waited. The rounds with crashes are in [the other folders](../README.md). As I read the script, its machines may grow to 4 GiB each and are all there at the end, so a server that keeps them would need far more memory than these computers have. I have not tried it.
- One host: no machine moved to another one.
- A virtual server inside a virtual computer. No time here is a measurement of virtax or of my build.
- One thing is left out in every run, in both arms: the service `blink`, for which the script wants an image that I do not have.
