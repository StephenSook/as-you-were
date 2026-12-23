# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- An answer of a strict machine that the receiver cannot tell apart from another (UDP, ping) can arrive twice after a take-over. After two take-overs in a row it can also be dropped without having left. So far this is a rule of the model (`docs/MODELS.md`, `AtMostTwice`), no round has tried it.
- An answer of a strict machine leaves after its save was read back in two of three memories. The memories are counted when they are read. If two of them are lost after that, the save lies in one. Then no copy can take the machine, so nothing goes back behind that save, but the machine stands still.
- The models (`docs/MODELS.md`) search small bounds, and each rule sees only what it is written for. What a rule would not see:
  - `OneOwner`: a second copy that has put the disk to its state and has not started yet, and a copy that runs under a number below the floor. Neither counts as an owner, because the receiver refuses what they send.
  - `SafeAnswer`: an answer with other bytes under the same owner number. The model knows an answer by its place and by the number under which it was made.
  - `Once`: an answer that never leaves.
  - `AtMostTwice`: a third copy that the network makes.
  - `NoLateEffect`: an effect under the number of the floor that belongs to a take-over that fails later, such as a disk put to a state before the acceptance vote is refused.
  - `Whole`: a start whose memory, processors and disk are the same wrong instant. A keep machine is not checked for it.
  - `Kept`: two states of one owner number with the same length and other content.
