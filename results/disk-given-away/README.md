# A disk that is given to another server while it is written

A test of the storage crate, on one computer. A storage server has a disk open and writes it all the time. At a moment between 20 and 60 ms after that, another in each play, the record of the cluster says that the disk is another server's, and in the same moment the storage server is told so. The other one opens the disk, writes 6 MiB and ends. Then a storage server that has just started opens the disk, and what it reads is compared with what the other one wrote.

240 plays: 120 with a cluster that answers at once, and 120 with one that takes 5 ms to give a place in the pool. <!-- not a result: how the test is made -->

| | `now.txt` | `before.txt` |
| --- | --- | --- |
| the storage server of commit | 830e0294c | 3b88506bc, before it asks ahead of each write whether the disk is still its own |
| the disk opened, with the right bytes | 240 of 240 <!-- fact: disk-given-away-right --> | the rest |
| the disk did not open | none | 40 of 240 <!-- fact: disk-given-away-before --> |
| the disk opened with other bytes | none | none |
| a new part of the disk's log was begun after the word | in none | 33 and 57 of 120 <!-- not a result: counted in before.txt --> |
| any other write was begun after the word | 3 of 240 <!-- fact: disk-given-away-late --> | 44 and 62 of 120 <!-- not a result: counted in before.txt --> |

The three late writes began 9, 97 and 121 microseconds after the word. <!-- fact: disk-given-away-late-us -->

## What this does not show

- The time between the cluster's record and the word to the storage server. Here both are one moment. On real servers the cluster tells the worker first, and the worker its storage server, so a server can write on for longer after the disk is another's.
- A pool on another computer, or in a bucket. Here it is a file.
- How often it goes wrong before the change. That moved with the load of the computer.

## Run it again

`plays.rs.txt` belongs at the end of `virtax/worker/storage/tests/engine/elsewhere.rs` of 830e0294c, and `hook.patch.txt` into its `tests/engine.rs`. For `before.txt` the folder `virtax/worker/storage/src` was the one of 3b88506bc, and the tests were the same. Then, in `virtax/`:

```
cargo test --locked -p virtax-storage --test engine -- try_how_often --nocapture
```
