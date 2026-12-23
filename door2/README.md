# Who can start a strict machine

Both the second Linux and the neighbour call `vote::claim`. Only `Ok(Won)`
permits a start. `Lost(number)` reports a competing number. `CannotSay`
leaves the machine stopped. A loser keeps serving memory.

1. The cluster records a reservation against the last owner number. Before
   agreement a retry can lose. After it, a new claim must use a higher
   number, even if the last writer stopped here.
2. Each writer uses a fresh slot. It writes its promise and reads all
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
