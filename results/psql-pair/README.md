# The same COMMIT on two servers that panic

Two sessions of `psql`, recorded on 2026-12-25. In both a transaction is open, the Linux of the server under Postgres panics, and then `COMMIT;` is typed.

- `plain/`: virtax v0.1.19 alone.
- `ours/`: As You Were, build `59704e324c85`.

Each server was a virtual one, and Postgres ran in a virtax machine on it. `psql` ran outside of the server. A program typed the words and pressed the key that crashes the server, F12, which [`tests/rounds/psql.sh`](../../tests/rounds/psql.sh) of `ba4d4e5d1e77`, a lab commit, sets up. "The host:" in front of the panic's line is that script's word.

`ba4d4e5d1e77` is the id that the commit had before it was published, and `about.json` has it too. In this repository it is `89f584af10aa`. The two differ only in the text of a page.

- `psql.cast` is the terminal as it was recorded (asciicast v2: each line has its second, `o` is what was shown and `i` what was typed). `asciinema play psql.cast` plays it.
- `console.cast` is the server's serial console on the same clock. It is kept to the end of the panic's own line. What came behind it, the registers of that Linux and the start of the next one, is left out.

Each session was played once, after one trial of the script with As You Were that is not kept. They show what somebody at `psql` sees, and are no measurement. [`docs/pictures/commit.svg`](../../docs/pictures/README.md#commit) is made from these files.
