# One write across a host panic

No record ties the recovered machine to one instant. The local log says which bytes survived. The used index in guest memory (`used.idx`) says whether the server published the answer. The monitor uses saved registers, the last exit and device records to resume each virtual processor. **The drive can finish before the server answers.** In that gap the server can repeat the same write and publish one answer.

## One write

Follow write A on a local disk protected by `/keep` at `56b716047`. After a host panic, a second Linux inherits guest memory. This excludes power loss. <!-- not a result: source commit identifier -->

1. The test guest links separate header, data and status buffers. [`hand`](../virtax/worker/storage/tests/server/durability.rs) puts the chain's first descriptor number (the head) on the request ring. <!-- not a result: write step number -->
2. [`offer`](../virtax/worker/storage/tests/server/durability.rs) advances the available index (`avail.idx`), then signals the storage server. This signal is called a kick. <!-- not a result: write step number -->
3. [`take_mapped`](../virtax/worker/storage/src/vhost/queue.rs) takes the chain and advances the server's private cursor. This can happen before the kick. <!-- not a result: write step number -->
4. All queues on the disk share one turn counter. [`taken`](../virtax/worker/storage/src/vhost/inflight.rs) records A's turn beside its head in a shared table, then flags A as open. <!-- not a result: write step number -->
5. [`write`](../virtax/worker/storage/src/vhost/request.rs) copies A from guest memory into a private buffer. <!-- not a result: write step number -->
6. The server logs A as a numbered batch with checksums. [`write_through`](../virtax/worker/storage/src/engine/store.rs) waits for the drive to confirm all its bytes. <!-- not a result: write step number -->
7. [`append_batch`](../virtax/worker/storage/src/engine/layer.rs) updates the block map and saves the new batch count in shared memory. Recovery requires at least that many batches. <!-- not a result: write step number -->
8. [`handle`](../virtax/worker/storage/src/vhost/request.rs) writes success into the status byte. This does not publish the answer. <!-- not a result: write step number -->
9. [`answer`](../virtax/worker/storage/src/vhost/queue.rs) saves A's head in the table. It calls `add_used` to put the answer on the used ring and advance `used.idx`. <!-- not a result: write step number -->
10. [`answered`](../virtax/worker/storage/src/vhost/inflight.rs) clears A's flag, then copies the index into the table. The server signals the guest if needed. <!-- not a result: write step number -->

## Where the panic falls

```mermaid
sequenceDiagram
    participant First as First Linux
    participant Memory as Kept memory
    participant Drive
    participant Second as Second Linux
    First->>Memory: Mark A open.
    First->>Drive: Append A.
    Drive-->>First: A is durable.
    Note over First,Drive: Linux panics before the count changes.
    Second->>Drive: Check the log. A is intact.
    Second->>Memory: Read A again. Its answer is missing.
    Second->>Drive: Append A again.
    Second->>Memory: Publish one answer and clear A.
```

The server checks [each batch's layer, sequence, size and checksums](../virtax/worker/storage/src/engine/layer.rs). A missing or damaged count blocks recovery. A read error can delay it.

If `used.idx` differs from the table's index, [`recover`](../virtax/worker/storage/src/vhost/inflight.rs) clears the saved head's flag and updates the table. The server retries the remaining flagged requests and skips their slots when scanning for new work. It logs and [skips unreadable chains](../virtax/worker/storage/src/vhost/queue.rs).

"No test" means no test at that exact point. Process tests kill only the storage server.

| The panic comes here | What is left | What the second Linux does | What the machine sees | What shows it |
|---|---|---|---|---|
| The guest is building A. | `avail.idx` has not moved. | It ignores the slot. | The guest must still offer A. | read in the code, no test |
| A is available. | The flag is clear. A turn alone does not count. | It scans from `used.idx` without the old kick. | A gets a fresh turn. | read in the code, no test |
| A is flagged. | The table keeps the turn but no data. | It rereads A from guest memory. | A keeps its turn. | `what_is_marked_in_flight_is_recovered_in_the_order_it_was_taken` checks turns. For the private copy, read in the code, no test. |
| The drive is writing. | A may be missing, torn or whole. | It keeps whole batches and retries A. | A awaits an answer. | read in the code, no test |
| The drive confirms A. | The count still lags. | It accepts the longer log and retries A. | One answer covers both writes. | read in the code, no test |
| The count includes A. | Status is unset. | It retries A if the log reaches the count. | A short log stops the machine. | `a_disk_whose_log_ends_before_what_was_answered_is_refused` cuts the log after shutdown. For this gap, read in the code, no test. |
| Status says success. | `used.idx` is unchanged. | It retries A even with the head saved. | The answer is still due. | `a_server_killed_under_writes_loses_none_of_them` stops here and just after publication. `an_answer_cut_before_the_used_ring_is_taken_again` checks the saved head. |
| `add_used` is running. | The entry may be partial. | It trusts `used.idx`. | A repeats only if the index is unchanged. | read in the code, no test |
| `used.idx` advances. | The table lags. | It clears A and updates the table. | The original answer remains visible. | `an_answer_whose_clearing_was_cut_is_not_taken_again` checks a set flag. After clearing, read in the code, no test. |
| The indices agree again. | An interrupt may be pending. | It signals again. | Another interrupt can announce the same answer. | `a_ring_that_is_there_again_calls_its_machine` checks the signal. For receipt, read in the code, no test. |

## A second write to the same place

Suppose B follows A on another queue. Normally the server waits for all queues with open requests and [replays overlapping writes in turn order](../virtax/worker/storage/src/vhost/room.rs). Even a new B waits until the server answers A and releases the block, so B replaces A. If B reuses A's head on the same queue after publication, recovery clears A's stale flag first.

## The virtual processor

Linux's Kernel-based Virtual Machine (KVM) can deliver a kick directly. If the monitor handles it instead, it [numbers the write](../virtax/worker/vmm/src/keep/access.rs), marks the exit and records when it finishes.
During the panic, [`virtax_crash_all`](../virtax/worker/kernel/c/crash.c) copies registers, exits and pending events. [`answer_again`](../virtax/worker/vmm/src/keep/access.rs) compares the exit and instruction pointer with the numbered device record. Execution can resume before the disk reconnects.

| The panic comes here | How execution resumes | What shows it |
|---|---|---|
| KVM is preparing an exit. | KVM can ask again for an unnamed open access. The monitor refuses ambiguous or split writes. | `what_is_unclear_is_refused` |
| The instruction pointer has passed the write. | The monitor performs a missing write or skips a matching completed one. An unrecorded kick may repeat. | `a_write_the_processor_is_past_is_made_once` checks the decision. For the kick, read in the code, no test. |
| A read still needs an answer. | The monitor steps the instruction with the saved answer. | `a_processor_inside_kvm_is_told_by_where_it_stands` |
| A host processor stops late. | A missing reply blocks all machines. If the linked host began saving after copying started, only its machine stops, or none when that machine's thread was outside of `KVM_RUN`. | `deaf` checks silence. [Round `l-2b`](../results/late-stop/installed/l-2b.txt) caught a linked save. <!-- not a result: round file name --> |

## What this does not prove

- **Receipt.** No number joins a batch, a queue turn and a processor exit. A test must track A through all three and observe the guest reading the answer. An interrupt alone cannot show that.
- **External ordering.** The drive must honor synchronous writes. The guest must publish buffers before the request, and the queue library must publish the answer before the index. KVM must identify a memory-mapped write before advancing the instruction pointer. Its progress during completion remains untested.
- **Stable bytes.** A must stay intact until publication. One [ordering test](../virtax/worker/storage/src/vhost/ordering.rs) puts status over the last data byte and skips that byte when comparing. A panic after success but before publication could replay a zero there. I did not verify the Linux driver's layout.
- **Partial restart.** Both writes must already be flagged. If B's queue retrieves B and is disabled before A's queue returns, [`halt`](../virtax/worker/storage/src/vhost/mod.rs) in my build can force B through. A can then overwrite B. Both were open at the crash, so the machine has to expect either order. By reading, it takes two failed starts in a row, the second with its link still open, or a queue that needs longer to take its requests again than `halt` waits. In a [test](../results/disk-server-killed/README.md) that stops one queue early, 3,120 stops sent such requests ahead. In 6,000 runs no machine saw an order that it may not see. <!-- fact: killed-server-ring-forced, killed-server-ring-runs-failed -->
- **A stop after the scan.** After copying the virtual processors, the panicking processor scans once for matching host records. A host processor could save after the scan yet reply before the second Linux checks. The stop check can pass without a link, so [the time comparison](../raise/state/src/state.rs) is skipped. If `LOADED` marks live vector registers, [`area`](../raise/state/src/xsave.rs) refuses the machine without that host copy. Otherwise it uses saved registers from memory. This order was played [once](../results/late-stop/README.md#a-processor-that-stops-later-still), with the mark set: the machine was refused and its neighbour went on. Without the mark it is read in the code.
- **Clock skew.** If the guest runs past the copy, a slow host counter can hide a later save. Equal readings pass. A fast counter can reject a timely save. Neither case was played.
