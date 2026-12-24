# Three crashes of three servers, with our build

`<n>.tar.xz` holds the files of run `<n>`: everything that the callers, the machines and the servers' consoles said. `<n>.log` is what the test printed, and `orders.txt` is the order for the three runs with its times, and `summary.txt` is counted from the three archives.

The folder `1` is run 1 unpacked, so that you can read it here without loading an archive. Only one run lies here like this, because the archives already hold all three. It was not chosen for what it shows: it is the one with the lowest number. `python3 tests/rounds/cluster_sum.py --check results/cluster-ours` counts everything again, and ends with an error if the folder and its archive differ in one byte.

In the folder, `1-live` to `8-live` are the eight machines just before the crash, and `1-panic` to `8-panic` the same machines during it. `crash.jsonl` has the moment of each server's panic. `rounds.jsonl` has what the two judges say of each machine. The `verdict.json` in a machine's own folder is older than that: the caller wrote it before anybody judged, so after a crash it says `INCOMPLETE`. What the other files are is in [tests/rounds/README.md](../../tests/rounds/README.md).
