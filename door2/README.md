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
   closes the old owner. If the writer stops here the rule stays.
4. After fencing, read the highest accepted copy seen in preparation.
   A complete crash copy or the refused owner's stopped copy can replace
   it only if at least as current. Restore its disk under the new number.
5. Write the chosen head and read it back with every promise in two
   memories. Even a single surviving head can be carried forward. Before
   both reads the writer has no permission to open. After both, the
   receiver still has to compare the number at disk open.
6. Attach the new owner and remove reset rules through its number only.
   Keep each held answer's original owner. A raw answer can follow its
   maker through one takeover. A later owner can drop it.

The pool serializes disk writes, segment changes and frame handoff.
It syncs prior writes and the higher floor, then waits for the host to
drain old connections before returning a receipt. Death before the sync
gives no receipt. Death after it keeps the floor even if the caller missed
the answer. The next owner restores the disk before seeking acceptance.
A torn decision log stops the pool. Keep it with its data file.

Bind `Pool::session` to the grant on an authenticated connection. Each
request repeats machine, writer, boot and owner. Disk rows also name
volume, segment and generation. Only a flush confirms stable disk bytes.
`SendFrame::send(owner, queue, place, frame)` uses the client's agreed
save. The pool syncs each machine, queue and place before sending. Death
in that gap can drop the frame. Neither a retry nor a later owner that
still holds the frame in a newer save can send it twice. A machine that
starts from its disks again counts its places anew, so it needs a new
machine number in the pool.
