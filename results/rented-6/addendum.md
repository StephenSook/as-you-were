# Addendum to the plan, written before the first crash

27 December 2026, 20:59 UTC.

- **This commit is not public when this plan is published.** The build is commit `592c7376d606797c97b037ce492cca5baa9936fc`, tree `87fb048c9bd624fe97f98504debeb5bfc2280764`.
- **Its archives have these sums.** SHA-256 of `release.txt`: `2fa436dc8835794e6b999efa86b4006beee301f63d14cf0b56d42e2388d85a1c`. SHA-256 of the archive with the programs, `as-you-were-592c7376d606-x86_64.tar.xz`: `502b27bba22460175d2b0d31f83854af99ce7a75a33c8ffb75fe2e644ce4095b`. If its archives are published, anyone can check them against these sums.
- **How the build comes to the server.** As a git bundle and as the archive that has passed the gates of the release. The server builds only the kernel module, as it does at every installation.
- **The sum of the plan.** `cat order.txt what.txt before.md | sha256sum` gives `25ee1a43e88413b76a29a34b00d5f8f31a64e18c1b980d379986da10f5eb7e51`.

## Stopped after the first two crashes

27 December 2026, 21:22 UTC.

- **The first look came as the plan has it.** Two crashes, at 21:07 and 21:15 UTC, with no restart between them. Both are held by the rule of the plan, and both counters say so. `raise status` said yes 8.5 and 7.4 seconds after the panic. In the machine and in the 8 GiB no wrong byte was found. These two crashes stand as they came. <!-- not a result: two crashes of the first part, told before the page with their files -->
- **Then we stopped, because a fault in our code was found in what the second crash left.** When a second Linux makes ready for the next crash, it leaves a card that it had kept off the bus itself out of the list for the next one. So the Linux after the second crash took the graphics unit for a card that had never been active, and its driver was let onto it. That start of the driver failed. The yes of `raise status` after the second crash rests on this fault.
- **Not played:** the control and the row. No crash of either was ordered. Two of the ten crashes are used.
- **What comes next.** The row is played later with a repaired build, under a new public text that is written before it. This plan is not used again.

## The source for one sentence of the plan

27 December 2026, 22:22 UTC. The plan says that the security processor reaches its ring "past the bus and past the IOMMU". That is an inference and not a measurement. It comes from this comment in the kernel's source: "We need actual physical address instead of DMA address, since Trusted OS running on AMD Secure Processor will map this region" (`drivers/crypto/ccp/tee-dev.c` of Linux 7.0, lines 33 and 34).
