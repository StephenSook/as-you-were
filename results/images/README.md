# Six stock images through one crash

Postgres and Redis went through [three crashes](../stock/) with their open sessions. Here six other well-known images run on one server: nginx, MySQL, memcached, Vault, Node.js and Java. Each has a machine of its own and one client with one TCP connection. Then Linux on the server panics, and my second Linux brings the machines back.

**All six went on.** <!-- fact: images-1-went-on --> Each client kept its connection, and what the programs had in memory was still there. The longest wait of a client was 3,939 ms. <!-- fact: images-1-longest-pause-ms --> With virtax alone all six connections were gone. <!-- fact: images-plain-1-went-on -->

This is the release `0c6fcfa0f832`, as it is handed out, on a virtual server with 4 processors. It is a lab commit, not public under this id ([its id here](../../docs/COMMITS.md)). Each image went through one crash, so there is no rate. The images are those of their makers, unchanged and named by their digest in [the plan](PLAN-IMAGES.md) and in `images.json` of each round. Node.js and Java are no services by themselves. They run a few lines of mine, which count in their memory ([`images.py`](../../tests/rounds/images.py)).

| Image | What was in the program's memory alone | With my release | Longest wait of its client | virtax alone |
|---|---|---|---:|---|
| nginx 1.29 | nothing of its own | went on | 3,844 ms | its connection was gone |
| MySQL 8.4 | a variable of the session, and an open transaction | went on | 3,907 ms | its connection was gone |
| memcached 1.6 | a random word and a number that grows | went on | 3,764 ms | its connection was gone |
| Vault 1.21, dev mode | a secret | went on | 3,899 ms | its connection was gone |
| Node.js 24 | a random word of its start and a number that grows | went on | 3,884 ms | its connection was gone |
| Java 21 (Eclipse Temurin) | the same | went on | 3,939 ms | its connection was gone |

<!-- not a result: read out of count.txt, which test_images.py makes again -->

[`count.txt`](count.txt) has these lines as the judge gives them.

## What counts

Each image has a verdict of its own. It needs all of this:

- A question of its client waited 500 ms or longer through the crash. <!-- not a result: a rule of the test -->
- Each question was answered, on the same TCP connection.
- The client asked at least ten more afterwards. <!-- not a result: a rule of the test -->
- The value in the program's memory is the same in every answer, and the number that it counts misses no question.
- The machine's Linux and the program's processes are those from before the crash.

MySQL also had a transaction open. The row in it was there for its session after the crash and hidden from another one. After COMMIT the other session saw it too.

nginx keeps no value of its own in memory. For it only the connection, the answers and the processes were asked about.

The outside witness of my other rounds ran beside the six in a machine of its own. It says whether the crash was one.

## The rounds

- [`images-1`](images-1.tar.xz): my release, one crash under all seven machines.
- [`images-plain-1`](images-plain-1.tar.xz): the control, the same on virtax v0.1.19 alone.

Both were played with the programs of `a0309e053`, a lab commit too.

[`PLAN-IMAGES.md`](PLAN-IMAGES.md), SHA-256 `573315fc9caacd25ddc2ef3abac266caa00e272615656a2c34792dc55f6a14ae`, was written before the first crash. "The coordinator" in it is the AI agent that coordinated the other agents under my direction ([how I built it](../../README.md#how-i-built-it)). Before it the six were tried without a crash, on virtax alone. <!-- not a result: a trial without a crash -->

## What this does not show

- One virtual server and one crash for each image. No real server is in this result.
- One client with at most ten questions a second is no load. <!-- not a result: a rule of the test -->
- Vault ran in its dev mode, which keeps everything in memory and is not meant for real use.

## Count it again

```
python3 tests/rounds/images_judge.py --count results/images
```
