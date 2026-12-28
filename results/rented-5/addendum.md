# Addendum to the plan, written before the first crash

27 December 2026, 18:48 UTC.

- **This commit is not public when this plan is published.** The build is commit `0c6fcfa0f832384c4eae844b706a80969fa05be1`, tree `7f3690a517cd5b832f4511a8859702c486644da6`.
- **Its archives have these sums.** SHA-256 of `release.txt`: `51b690172b039c68a2e70d94c053f49c5ae3d11e620b2f5af283a8d9bda14ebf`. SHA-256 of the archive with the programs, `as-you-were-0c6fcfa0f832-x86_64.tar.xz`: `c6dbaccbf08846888a78625afa9ab2b021b18bdbc78525a2bb7c0002076ec894`. If its archives are published, anyone can check them against these sums.
- **How the build came to the server.** As a git bundle and as the archive that had passed the gates of the release. The server built only the kernel module, as it does at every installation.
- **What is new in this build and touches these rounds.** After a crash its second Linux takes the memory of the first one and makes ready for the next crash by itself. These rounds do not use that: after each of them the server is restarted, as in the 100 rounds.
  - *Added 27 December 2026, 19:14 UTC, after two rounds:* After `n-01` and `n-02` it did not do so on this server. `raise status` said no and named two cards of the processor as the reason. These rounds do not depend on it.
- **The sum of the plan.** `cat order.txt what.txt before.md | sha256sum` gives `40ad98b901bc37e68d9139536c57313b96a42be19026d3c2ac787440d2fc21af`. The script that gives the orders compares these three files with the public ones before each round.
