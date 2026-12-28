# Addendum to the plan, written before the first crash

27 December 2026, 22:37 UTC.

- **This commit is not public when this plan is published.** The build is commit `daaf1fff1e644e2eff229c471a316bc268c02798`, tree `f8ae97991c62a413857a9f3cfce69ce271cc195c`.
- **Its archives have these sums.** SHA-256 of `release.txt`: `867909221da0a2c3e78d1fee6597dbd0da26d8babbd6eb8221c4418c6759606b`. SHA-256 of the archive with the programs, `as-you-were-daaf1fff1e64-x86_64.tar.xz`: `6da9076d557c58d843e30c38bfbbe0fcb841e880b83eeff1e719ef4d6e69bd76`. If its archives are published, anyone can check them against these sums.
- **What is new in it since the build of `results/rented-6`.** A graphics unit that cannot be reset stays off through every later crash of a row, whatever is loaded in between.
- **How the build comes to the server.** As a git bundle and as the archive that has passed the gates of the release. Plain virtax was on the server before it, for the measurement in `results/rented-cost-2`. The server builds only the kernel module, as it does at every installation.
- **The sum of the plan.** `cat order.txt what.txt before.md | sha256sum` gives `c15c232c04df6aecadb552674e53527869d54d035e34c82fea3c8f4b74091b64`.

## One change before the first crash

27 December 2026, 22:49 UTC, after the trial and before any crash. The trial with this build showed that `real.py` would have ended the control by itself. With the word `off`, `raise grow` writes neither `left.json` nor `grow.json`, and the program waited for both. Now it writes down that they are not there. Nothing else is changed, and no condition of the plan is.

- SHA-256 of `real.py` in `what.txt`: now `ee877a816808f0b6c099c65c9c52fa446ff399a7820392bdb4c75556dd1456ee`, before `03e7f7ddf6c2f2e06ccafd2a889a3cf64f32f8cc77bf33f99cdb8f889c3644aa`.
- The sum of the plan: now `4937ceb485da75c8ad1ae58de3d98e048f6b4124c0a79044b7ff49b99ec68b18`, before `c15c232c04df6aecadb552674e53527869d54d035e34c82fea3c8f4b74091b64`.
