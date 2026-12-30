These programs crash a rented server at the moments of [the plan](../../results/live-1/before.md) and send what came of it to the live page. The round itself is played by the programs of `results/rented-13`, unchanged.

| Open | What it does |
| --- | --- |
| [plan.py](plan.py) | Makes `site/live-plan.json`: the 33 moments, and for each the round of the public beacon that draws the processor. |
| [slot.py](slot.py) | Plays one round with one crash at its moment, or all of them in turn. Its top names all that has to be so before a crash. |
| [one.py](one.py) | Stands between `slot.py` and `round.py` of `results/rented-13`: the crash comes at the moment of the plan. |
| [frozen.txt](frozen.txt) | The SHA-256 of each program of the round. With another sum nothing is crashed. |
| [console.py](console.py) | Which lines of the server's console the page may show. |
| [news.py](news.py) | Makes the entry of one round out of its raw files, and refuses all that may not leave. |
| [private.py](private.py) | Looks for the private words by their SHA-256 hashes. It also makes the file with the hashes, on my own computer. |
| [now.py](now.py) | Makes `now.json` out of the plan and the entries, and holds the rules that end the crashes. |
| [push.sh](push.sh) | Sends `now.json` alone to the repository from which the page reads it. With `--dry-run` it sends nothing. |

`made.py` makes rounds up for the tests, and `site/tests/live-example.json` and `live-stopped.json` are what `now.py` makes of some of them. The tests of the page read these files, so both sides are held to the same ones. The tests here need no server, no network and nothing beside Python 3.12, Git and Bash. From the root of the repository:

    python3 -B -m unittest discover -s tests/live

Every doubt ends the crashes. The reason is in `$LIVE/safety.txt` then, `now.json` says it, and only a person can take it back.

## The private words

No private word lies on a rented server, only the hashes of them. On my own computer, with a list that is in no repository:

    python3 tests/live/private.py make <list> <folder>/private-hashes.txt

It refuses a word that every clean `now.json` has in it, and names the line and not the word. Only the file with the hashes goes to the server, with mode 600, and `$PRIVATE_HASHES` names it there. `console.py` stays the first wall: a line that it does not know is never shown. A line with a colour or a control character in it is not shown either. Behind it, a private word anywhere in `now.json` is not sent, and it ends all later crashes. So does one on the console, but not the server's own name in its prompt for a login ([`changes.txt`](../../results/live-1/changes.txt)). For that `$OWN_NAME` has the hash of that name, which `private.py own <file with the name>` prints. Without the file, with an empty one, or with one that others can read, nothing is sent and nothing is crashed.

A word is found wherever it stands, also inside a longer one. For that the file says how long each word is.
A hash is no lock: who has the file can try words until one fits. So it is kept like the key: this repository takes no file of that name, and it goes with the server.

## On the server that asks

Two programs run beside each other, each with the variables that its top names. The first one plays, the second one sends the news every five minutes:

    python3 -B tests/live/slot.py all
    while sleep 300; do python3 -B tests/live/now.py build && bash tests/live/push.sh "$LIVE/now.json"; done

Two things come from outside and are not in this folder:

- **The signer.** The program on my own computer that signs the logins on the console touches `$LIVE/signer` every 30 seconds while it can sign. After two minutes without that nothing is crashed, and the page says "Paused".
- **`$READY`,** a script. It gives the server a usual start, takes the machines of the round before away, and ends with 0 when both are done. It has 15 minutes.
