# Addendum to the plan, written before the first crash

27 December 2026, 20:59 UTC.

- **This commit is not public when this plan is published.** The build is commit `592c7376d606797c97b037ce492cca5baa9936fc`, tree `87fb048c9bd624fe97f98504debeb5bfc2280764`.
- **Its archives have these sums.** SHA-256 of `release.txt`: `2fa436dc8835794e6b999efa86b4006beee301f63d14cf0b56d42e2388d85a1c`. SHA-256 of the archive with the programs, `as-you-were-592c7376d606-x86_64.tar.xz`: `502b27bba22460175d2b0d31f83854af99ce7a75a33c8ffb75fe2e644ce4095b`. If its archives are published, anyone can check them against these sums.
- **How the build comes to the server.** As a git bundle and as the archive that has passed the gates of the release. The server builds only the kernel module, as it does at every installation.
- **The sum of the plan.** `cat order.txt what.txt before.md | sha256sum` gives `25ee1a43e88413b76a29a34b00d5f8f31a64e18c1b980d379986da10f5eb7e51`.
