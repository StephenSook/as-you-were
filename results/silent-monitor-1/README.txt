What virtax's own worker, version 0.1.19 and unchanged, does with the disk of a running machine when it is started again
while the machine's monitor needs 3 s to say which machine it has.

The worker waits 2 s for that answer, asks once more, and then starts its work without it. It starts no second machine: it
says that it does nothing for the machine until the monitor is looked at again. In the same pass it takes the machine's
disk for one that no machine here uses, and orders the storage server to let it go (unchanged-2.txt, at 06:57:52.675,
"no machine here uses this warm volume; it is dropped"). The disk is let go under a running machine.

In this bench the guest joined the disk again each time, no write failed, and every block held what was written last:

                 tree of the test   requests answered   of them while the     longest wait for   links that the storage
                                    in all              monitor was late      an answer          server ended
unchanged-1.txt  0183e58a0af0      99100               62956                 151 ms             1
unchanged-2.txt  9752e4b536f4      96272               60188                 120 ms             1

After the second run the test also asked the cluster who holds the disk. It named no worker (`held_by: None`), while
the machine went on writing. What follows from that when another server wants the disk was read in the code and not tried.

What was real and what was not: the worker, the cluster and the storage server are virtax's own programs' code, joined in
one test process as in virtax's own tests of two workers. The guest is a test that speaks to the storage server through
its real socket and rings. The monitor is a stand-in that answers late and joins its disk again when the link ends, as
virtax's monitor does (worker/vmm/src/vm/virtio/vhost_user.rs). No real monitor and no crash was part of this.

The test: test.patch, for the tree of virtax 0.1.19 as it is in this repository (commit 34a012b4f). The first run had the
same test without the last question. Both runs FAILED, as they were meant to: the test asks that the link is never ended.
Run on a shared computer that other work kept busy (load 43 in the first run, 11 in the second), so the times are no
measure of anything. The two logs are whole; only the colours were taken out of them.

  cargo test -p virtax-worker a_plain_worker_beside_a_vmm_that_answers_late

With our repair the same bench is `no_disk_is_let_go_while_a_vmm_does_not_say_which_machine_it_has` in
virtax/worker/bin/src/work/tests/two_workers/late.rs, and it runs with every change.
