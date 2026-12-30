# The pictures

`docs/pictures/` is made from the raw files of two crashes of a real server, one with As You Were and one with virtax alone. One picture, `silences`, has all counted crashes, those of virtual servers too. It is one command:

```
python3 tests/pictures/draw.py results/rented-2 --plain results/rented-controls-2
```

For a series that holds rounds of both kinds, `--plain` is not needed.

It needs Python 3.12 and, for the PNG files, Chrome, Chromium or Edge (`$BROWSER` names another one, `--no-png` leaves them out).
It writes the SVG and PNG files, their page `docs/pictures/README.md`, and the places between the marks of `draw.py`: one in the front page and three in `docs/EARLIER-BUILDS.md`.

- **Which crash.** The topmost round of the kind `ours` in the series' `order.txt`, and the topmost of the kind `plain`, virtax alone, there or in the series of `--plain`. That file was written before the crashes, so the best one is not picked by hand. `--round` takes another of ours, and then the page says so. The charts name the silence of the others of each kind too, one by one or, when they are many, from the shortest to the longest.
- **When it draws nothing.** When a file or a field is missing, when the longest gap between the raw answers is not the silence that the judges wrote down, when the caller had more than one connection, or when the machine did not go on. With virtax alone the machine has to have started again and the old connection has to have been reset, or the contrast must be told anew. Then it says why and ends with 1.
- **Two halves, two times.** The two rounds stand side by side on axes of one size, each with its own panic. No line lies over the time of the other round. Who speaks next is set by the seed of a round, and it changes how many answers come in a second. Where it differs, the picture says so.
- **All silences.** `silences` has one line for the open connection of each machine whose server crashed: the rounds of the series, those of the series before it on the same server (`EARLIER` in `draw.py`), and the folders and archives that `COUNTED` names. The length is counted from the raw files as the judges count it, around the request that waited longest, and held against `rounds.jsonl`. When one of ours did not go on, or one of virtax alone did, there is no picture. When the crashes of virtual servers are played again, change `COUNTED`, and for another series of the real server `EARLIER`.
- **What is not in it.** The crashes on public computers of GitHub are not drawn, and one of them was lost. The picture says so, with the numbers of `ELSEWHERE` in `draw.py` from `results/facts.json`, and `docs/EARLIER-BUILDS.md` says it right above.
- **Light and dark.** The charts have two looks, as those of `hundred.py` do: a rule inside the SVG takes the one that the reader's page or system is set to. The light one is as it was, and the PNG files for posts are always the light one. `LOOKS` in `draw.py` has the colours by name.
- **Narrow screens.** `contrast`, `commit`, `how` and `silences` are drawn a second time, with what stands side by side one below the other. The page names both in a `<picture>`, and the browser takes the one that fits.
- **The series has to be whole:** `order.txt`, `again.txt` with the word of both judges, and in the folder of the round `console.txt` (ours), `judged/rounds.jsonl` and `judged/<n>-panic/`.
- **`docs/EARLIER-BUILDS.md` names a fact** for the silence. So make `results/facts.json` before (`python3 tests/facts.py`), or `tests/claims.py` is red.
- **Two sessions of psql.** `commit` is made from `results/psql-pair`: `plain/` and `ours/`, each with `psql.cast` and `console.cast`, two terminals recorded on one clock. The seconds count from the last sign of "Kernel panic - not syncing" on the console to the first sign of the answer. When COMMIT was not answered with ours, when it was with virtax alone, or when the row, its transaction or its process is another one after the panic, there is no picture.
- **Kubernetes** has a program of its own, `kubernetes.py <series>`. It draws the topmost round of each kind in `orders.jsonl`, with what Kubernetes and the two sessions of psql and redis-cli said. When a round of that kind ended in another way than the picture tells, it says why and draws nothing.
- **The console** is word for word. Whole lines that are left out are counted, and `[...]` stands where a line is cut. The line of the second Linux' version has one unreadable sign of the serial port in front, which is not shown.
- **The 100 crashes of the rented server** have a program of their own too, `hundred_real.py`. It judges each round of `results/rented-4` again with the `count.py` of that folder and holds every number against `results/facts.json`. The scale of its charts is fixed, and the strip of the virtual servers has the same one, so no silence can stretch it and the two can be compared by eye. When a round is not whole, when a fact and the files disagree, or when a silence does not fit under the top line, it draws nothing. <!-- not a result: what the program does -->
- **The 145 crashes of the build that is handed in** have a program of their own as well, `squares.py`. It reads the silences of both callers and the words of the counters from each round of `results/rented-11`, `results/rented-12` and `results/rented-13`. The scale of its colours is fixed. When a round is missing, when a counter says something else than the picture can tell, or when a silence does not fit on the scale, it draws nothing. <!-- not a result: what the program does -->
- **Three pictures have programs of their own.** `moving.py` plays the two crashes of `contrast` on one clock, with CSS inside the SVG and no script. `two_seconds.py` draws the steps of a comeback from `results/rented-2/two-seconds.txt`, and `hundred.py` the hundred crashes from `results/hundred/hundred-1`. None of them makes a PNG. `hundred.py` refuses a recording with a broken line, with missing bytes, with a connection that was opened again, or with a crash that no silence belongs to. Other waits over 600 ms are counted in the picture. <!-- not a result: the limit in tests/hundred/count.py -->
- **The drawing of a comeback** has no number. The program looks for the code of each of its steps and ends with 1 when one is gone.

The check makes the SVG files again and compares each byte, spoils copies of the raw files to see it turn red, and looks for addresses and keys with `tests/metal/clean.py`:

```
python3 -m pytest -q tests/pictures
```

With `$PRIVATE` it looks for the private words of `tests/metal/clean.py` too, in the letters of the fonts as well: as text they are 100,000 characters by chance, and a short word can stand in them. Then cut the font anew, with one sign more or one less. A PNG is not compared by its pixels, because each browser draws a little differently. It holds the hash of its SVG, so an old one is seen.

The letters are those of the project's page: Anybody, Instrument Sans and Martian Mono, under the SIL Open Font License 1.1 (`fonts/`). They are inside each SVG, because GitHub loads nothing for a picture.
Instrument Sans is cut to the signs from the space to the tilde. So a drawing has no other sign in it. This made the file, from the one of the project's page:

```
uvx --from fonttools==4.60.1 --with brotli==1.1.0 pyftsubset <file> --unicodes=U+0020-007E --layout-features='*' --flavor=woff2 --no-recalc-timestamp --notdef-outline --name-IDs='*' --name-languages='*'
```
