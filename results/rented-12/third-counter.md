# The third counter is not in the word that a round gets

Written on 29 December 2026 at 07:38 UTC, after round 13 of 25, because an outside reading of the public files found it. No program was changed for it, and none will be while the rounds run.

**The plan says that three counters decide.** When they do not agree, the round was not held ([`before.md`](before.md)). But `programs/way.sh` writes the word of a round, "HELD, THIS WAY", without the third one. It asks the loop, the second counter, the server's own looks, the draws and the load. The plan does not say so, and I had not seen it.

**The third counter does run after each round,** started by another script of mine that was not public. Now it is here: [`round.sh.txt`](round.sh.txt).

- It plays one round: a usual start, the checks before the crash, `way.sh`, then the third counter over the round's raw files (line 28), and what has to be cleared away. Only then the next round begins.
- It writes down what the third counter says. It does not compare it with the word, and it does not stop for it.
- `third.py` in it is the third counter whose sum is the last line of [`what.txt`](what.txt).
- The file that runs has the SHA-256 `e8efe617556aea9180d8c81169c298d949858dd5b10cea1db1b85fcb1fa9bf5e`. By its time on my computer it was last changed on 29 December at 04:25:57 UTC, two hours before round 1. Only that file time says it, and no other file shows it.
- The copy here differs from it in 10 places: my names for the two servers are "server 1", which asks, and "server 2", which crashes, and one folder is `/film`. Two files that it reads first are not here, because they name the servers.

**So for these 25 rounds a round is held only when both say it:** the word of `way.sh`, and the third counter with "HELD through 1". The page with the results will give both for each round.

**It made a difference in round 13, `lockup-2`.** `way.sh` wrote "HELD, THIS WAY". The third counter said "NOT KNOWN listens unexplained uptime jump". By the plan that round was not held. Both machines went on and no line is missing, by the other two counters. Why the third one does not know is not looked at yet, and the results will tell it. In the other 12 rounds until now both said that the round was held.

## The last moment for an order

`programs/five.py` takes any last moment up to 31 December, 20:00 UTC. The plan says 29 December, 20:00 UTC. `way.sh` gives `five.py` the moment that my script hands to it, and that is 1798574400, which is 29 December 2026, 20:00:00 UTC. The script itself orders no round in the last 15 minutes before it (line 20).
