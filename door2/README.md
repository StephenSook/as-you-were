# Who can start a strict machine

Both the second Linux and the neighbour call `vote::claim`. Only `Ok(Won)`
permits a start. `Lost(number)` reports a competing number. `CannotSay`
leaves the machine stopped. A loser keeps serving memory.

1. The cluster records a reservation against the last owner number. Before
   agreement a retry can lose. After it, a new claim must use a higher
   number, even if the last writer stopped here.
2. Each writer uses a fresh slot. After 340 attempts, stop and agree
   a new generation. The directory cannot roll over on its own.
   It writes its promise and reads all
   slots back in each memory. It needs two good reads. A stopped program
   can leave a readable memory. A hard reset loses that vote. An empty
   writer reads both peers before voting. Its own lost memory stays out.
3. The callers' node must confirm it drops resets before the receiver
   closes the old owner. If the writer stops here the rule stays until a
   later owner starts. A writer that a later owner has overtaken already
   is refused before a rule is made.
4. After fencing, read the highest accepted copy seen in preparation.
   A complete crash copy or the refused owner's stopped copy can replace
   it only if at least as current. Refuse a copy that does not go on from
   the disk in the pool. Then put the copy whole into two memories,
   together with the batches of its disk that the pool can lack.
5. Write the chosen head and read it back with every promise in two
   memories. Even a single surviving head can be carried forward. Before
   both reads the writer has no permission to change the disk or to open.
   After both, the receiver still has to compare the number at each step.
6. Give the pool the batches of the chosen copy that it lacks, one after
   the other. The cluster's record must name this server as the one that
   has the disk open. A writer that stops here leaves a beginning of the
   chosen disk. The next one takes the same copy from the memories, never
   its own, and goes on with the rest.
7. Attach the new owner and remove reset rules through its number only.
   Keep each held answer's original owner. A raw answer can follow its
   maker through one takeover. A later owner can drop it.

The pool serializes disk writes, segment changes and frame handoff.
It syncs the higher floor, then waits for the host to drain old
connections before returning a receipt. Death before the sync gives no
receipt. Death after it keeps the floor even if the caller missed the
answer. A torn decision log stops the pool. Keep it with its data file.

A machine's disk reaches the pool in batches, and the pool only adds them.
Each batch has a number and a check value over all batches up to it. One
that is there already is there once. One that does not go on from the last
one is refused. A batch is on the drive before the pool records it. The
running owner can hand over only batches that its agreed save holds, so
the pool never has what a rescue would not find.

Bind `Pool::session` to the grant on an authenticated connection. Each
request repeats machine, writer, boot and owner. Disk rows also name
volume, segment and generation. The answer to a batch says that it is on
the drive.
`SendFrame::send(owner, queue, place, frame)` uses the client's agreed
save. The pool syncs each machine, queue and place before sending. Death
in that gap can drop the frame. Neither a retry nor a later owner that
still holds the frame in a newer save can send it twice. A machine that
starts from its disks again counts its places anew, so it needs a new
machine number in the pool.
