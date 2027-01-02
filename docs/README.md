# What is in `docs/`

Begin with [DESIGN.md](DESIGN.md), which says how it works and where the code of each step is. Then read [LIMITS.md](LIMITS.md), what it does not do. [INSTALL.md](INSTALL.md) is for a server of your own.

| If you have | Look at |
| --- | --- |
| a minute | The lines at the top of [the front page](../README.md), and [its limits](../README.md#limits) <!-- not a result: a reading time --> |
| five minutes | [How it works](../README.md#how-it-works), with its drawing, and [the hard parts](DESIGN.md#the-hard-parts) <!-- not a result: a reading time --> |
| a quarter of an hour | [How I tested](MORE-TESTS.md#how-it-was-tested) and [the limits to know first](LIMITS.md#what-to-know-first) <!-- not a result: a reading time --> |
| no server | [Count the crashes again](NUMBERS.md#count-the-crashes-again) from their saved files, on any computer with Python |

- **What was shown:** [MORE-TESTS.md](MORE-TESTS.md) tells the tests beside those of the front page, [EARLIER-BUILDS.md](EARLIER-BUILDS.md) the crashes of the builds before it, [FAULTS.md](FAULTS.md) the faults that I found in virtax. [TESTS.md](TESTS.md) has the tables of all tests with their controls, [NUMBERS.md](NUMBERS.md) has the build and the raw files behind their numbers, [CLUSTER-TEST.md](CLUSTER-TEST.md) the crash of a whole cluster. [`CLAIMS.md`](../CLAIMS.md) holds my main claims, each with its code, its test and its result file, and [`results/README.md`](../results/README.md) names each folder of raw files.
- **The film:** [FILM.md](FILM.md) says what each scene shows, with which build and on which server, and what it does not show. [FILM-ORDER.md](FILM-ORDER.md) holds each "before" and "after" of film 18, the film before it, against the times in the files.
- **The code:** [RAISE-PARTS.md](RAISE-PARTS.md) says what each folder in `raise/` is for, in the order in which they work.
- **Commits:** [COMMITS.md](COMMITS.md) gives the id in this repository of each commit that a page or a program names by an earlier id. [SMALL-REPAIRS.md](SMALL-REPAIRS.md) says which small repairs are in this build.
- **How it sits in virtax:** [VIRTAX-IMPORT.md](VIRTAX-IMPORT.md) says where `virtax/` comes from, [VIRTAX-CALLS.md](VIRTAX-CALLS.md) what I call and change in it. [HOOKS.md](HOOKS.md) proposes what could leave the tree again, and [`hooks/`](hooks/) holds two of its hooks as patches for virtax v0.1.19.
- **What it rests on:** [ASSUMPTIONS.md](ASSUMPTIONS.md) has each belief with the test that could show it false, [MODELS.md](MODELS.md) what the models check, and [SECURITY.md](SECURITY.md) who can read or change what As You Were keeps.
- **What lies on a server:** [KEPT.md](KEPT.md) and [RAISED.md](RAISED.md) describe the files, [NETWORK-OBJECTS.md](NETWORK-OBJECTS.md) the parts of a server's network.
- **Not finished:** [HOLD.md](HOLD.md) is in work, [TAIL.md](TAIL.md) is planned, and the test in [METAL-CLUSTER.md](METAL-CLUSTER.md) was not played: [a smaller one](../results/rented-cluster/README.md) was, and it did not pass.
- **The checks:** [CI-SEEN-RED.md](CI-SEEN-RED.md) lists checks that were seen to fail, and [PLANTED.md](PLANTED.md) the faults that I planted to see whether a check notices them: first nine in short, then all of them, beginning with those that a check missed. The [pictures](pictures/README.md) are made from raw files.
- [Virtual servers](../tests/qemu/) and [rented servers](../tests/metal/) run the crash tests. See also [mirrored drives](../tests/raid/), [delayed replies](../tests/strict/), [virtax patches](../tests/hooks/), [models](../models/), [Git hooks](../tools/) and [GitHub checks](../tests/ci/).

## A clone without the results

`results/` holds the raw files of the rounds: 27,353 of the 31,255 files of this repository on 1 January 2027, and 496 of its 546 MB. <!-- not a result: counted with git ls-tree -r -l --> This clone leaves it out, and is for reading the code:

```sh
git clone --filter=blob:none --no-checkout --depth 1 https://github.com/StephenSook/as-you-were.git
cd as-you-were
git sparse-checkout set --no-cone '/*' '!/results/'
git checkout main
```

In one try on 1 January 2027 it took 16 seconds and brought 3,902 files with 50 MB. <!-- not a result: one try on one PC, and a count with git ls-tree -r -l --> In Git Bash on Windows, `MSYS_NO_PATHCONV=1` has to stand before the third line. [Count its crashes again](../README.md#count-its-crashes-again) needs `results/`, so it needs the whole clone. I did not run `./try` in this one.
