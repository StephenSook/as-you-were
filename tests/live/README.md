These programs crash a rented server at the moments of [the plan](../../results/live-1/before.md) and send what came of it to the live page. The round itself is played by the programs of `results/rented-13`, unchanged.

| Open | What it does |
| --- | --- |
| [plan.py](plan.py) | Makes `site/live-plan.json`: the 33 moments, and for each the round of the public beacon that draws the processor. |
| [slot.py](slot.py) | Plays one round with one crash at its moment, or all of them in turn. Its top names all that has to be so before a crash. |
| [one.py](one.py) | Stands between `slot.py` and `round.py` of `results/rented-13`: the crash comes at the moment of the plan. |
| [frozen.txt](frozen.txt) | The SHA-256 of each program of the round. With another sum nothing is crashed. |
| [console.py](console.py) | Which lines of the server's console the page may show. |
| [news.py](news.py) | Makes the entry of one round out of its raw files, and refuses all that may not leave. |
| [now.py](now.py) | Makes `now.json` out of the plan and the entries, and holds the rules that end the crashes. |
| [push.sh](push.sh) | Sends `now.json` alone to the repository from which the page reads it. With `--dry-run` it sends nothing. |

`made.py` makes rounds up for the tests, and `site/tests/live-example.json` is what `now.py` makes of some of them. The tests of the page read that file, so both sides are held to the same one. The tests here need no server, no network and nothing beside Python 3.12, Git and Bash. From the root of the repository:

    python3 -B -m unittest discover -s tests/live

Every doubt ends the crashes. The reason is in `$LIVE/safety.txt` then, `now.json` says it, and only a person can take it back.

## On the server that asks

Two programs run beside each other, each with the variables that its top names. The first one plays, the second one sends the news every five minutes:

    python3 -B tests/live/slot.py all
    while sleep 300; do python3 -B tests/live/now.py build && bash tests/live/push.sh "$LIVE/now.json"; done

Two things come from outside and are not in this folder:

- **The signer.** The program on my own computer that signs the logins on the console touches `$LIVE/signer` every 30 seconds while it can sign. After two minutes without that nothing is crashed, and the page says "Paused".
- **`$READY`,** a script. It gives the server a usual start, takes the machines of the round before away, and ends with 0 when both are done. It has 15 minutes.
