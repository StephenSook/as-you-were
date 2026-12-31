# The page

A static page that shows recorded crashes: the servers fall at the times of the round, their memory stays lit, the caller's count goes on.
Beside it stands the same crash on virtax as its makers publish it. Every number comes from a file under `results/`. No number is typed in.
At `count/` the visitor's own browser counts the hundred crashes again. `live/` shows crashes that come on a public schedule.

## Commands

Node 22.18 or newer, and Python 3 as `python3`.

| Command | What it does |
|---|---|
| `npm ci` | installs the pinned tools |
| `npm run build` | reads the rounds that `rounds.json` names, writes `public/data/` and `public/hundred/`, builds `dist/`. Stops when one of them is missing or cannot be trusted |
| `npm run publish-check` | stops when `dist/` holds sample data, the address of a computer, or another recording than the one that `count/` counts. Run it before every publish, after `npm run build`: the tests leave the sample in `dist/` |
| `npm run build:sample` | the same build from the made-up rounds in `tests/rounds/sample/`. The page then says "Sample data. Not a run." in large letters |
| `npm test` | all tests, the pages in Chromium. The page tests build three pages first: `dist/` from the sample, on which most tests run, `dist-recorded/` from the recorded rounds, which `recorded.spec.ts`, `corner.spec.ts`, `moving.spec.ts` and `kubernetes.spec.ts` look at, and `dist-folder/`, the same for a folder of the host, which `folder.spec.ts` and `ways.spec.ts` look at. `npm test -- tokens` runs one group |
| `BROWSERS=all npm test` | the pages in Firefox and WebKit too. Install them with `npx playwright install firefox webkit`. On Windows WebKit has to run on a Linux, `playwright.config.ts` says how |
| `npm run share` | draws `public/share.png` and `public/share-count.png` again, the pictures that a chat shows beside a link to a page. It needs a build from the recorded rounds in `dist/`, or the name of another folder with one |
| `npm run tokens` | writes `src/styles/tokens.css` again after a change in `tokens/tokens.json` |

## Publishing

`.github/workflows/pages.yml` puts the site on GitHub Pages. It starts by hand and from `main` alone.
It builds the site from the rounds of that commit and stops for sample data or the address of a computer.
Then `tests/ci/served.py` asks the public address for each file that was built and compares the bytes.

Each page names its title, its sentence and one picture for a link in a chat, at the address in `homepage` of `package.json`. The picture is the first page at the end of its run (`scripts/share.ts`). On the beam stands the count of the long series and not the caller's one. `count/` has a picture of its own, because it is about two virtual servers and not about a real one. `tests/share.spec.ts` compares its words with the page and its numbers with `results/facts.json`.

## Which rounds the page shows

`rounds.json` is the only place that names them:

| Id | Address | What crashed |
|---|---|---|
| `real-hundred` | the first page, and `/evidence/` has it after the build that is handed in | one real server a hundred times, under four loads, with an earlier build. The film is its first round |
| `three` | `?run=three` | three virtual servers together |
| `real` | `?run=real` | one real server, with an earlier build |
| `one` | `?run=one` | one virtual server |
| `one-of-three` | none, it is only in the table on `/evidence/` | one of three servers |
| `public` | none, it is only in the table on `/evidence/` | one virtual server in each job on GitHub's public computers |
| `real-later`, `one-of-three-later` | none, they are only in the table on `/evidence/` | one real server, and one of three, each with a later build |
| `three-earlier` | none, it is only in the table on `/evidence/` | three virtual servers, with the build before that of `three` |
| `session` | none, it is on `/evidence/`, after the hundred | one virtual server, under an open transaction of `psql` |
| `kubernetes` | none, it is on `/evidence/` with the picture of `docs/pictures/` | one virtual server, under a small Kubernetes |

Each entry has the folder of a round with my change (`ours`) and the folder of one with virtax alone (`plain`), as paths in `results/`.
The rule is fixed: the first round of a series, and in it the first machine. The page says so.
An entry with `"table": true` has no film. One with `"text": true` is the text of an open session.
One with `"jobs": true` was played on public computers. Its `plain` may be missing: then the page says that nothing stands beside it.
One with `"like": "<id>"` is the crash of that entry once more, with another build. It has only `ours`, and only a row in the table.
One with `"loads": true` was played under several loads. It has a part of its own on `/evidence/`, with a bar for each crash.
The first page plays the topmost entry that has a film.
One with `"watched": true` was watched by a Kubernetes. The page has only its count and its picture, which has to name both rounds.

The rounds need not be of one build. The table on `/evidence/` has the name of the build over its rows, and each chart names its own. The name comes from the version that the server gave (`vx 0.1.19+ayw.<commit>`).
For another series, change the path here and nothing else. Its numbers must be in `results/facts.json` first.
The sample has a list of its own, `tests/rounds/rounds.json`, with the same ids. So a change here does not touch the tests on the sample.

The second button of the first screen leads from a real server to the first run of virtual ones, and from those to the first run of a real one. It has no count: that one comes at the end of the run. Which run is one of a real server is in its files (`"rig": "metal"`).
Without scripts the button leads to that run on `/evidence/`.
The list of the sample begins with three virtual servers, so that both ways are tested.

Across from the name stands the count of the entry with `"loads": true`, and it leads to its part of `/evidence/`, which begins with it. A screen without that room has it in two lines under the stage.

The page also says that no custom kernel is needed: beside the first button on a wide screen, and in one line under the stage on the others. On which builds of the kernel machines are protected is no text of the page. The build reads them in `raise/state/src/kernels.rs`, and `/evidence/#limits` leads to the line of each one, beside the memory that is set aside, Secure Boot and AVIC.

There the moving picture of `docs/pictures/` stands over the charts of the real server. The build takes its two files as they are and makes a still one of each, for the button that stops it and for who asked for reduced motion.
It stops when the picture does not show the round that `rounds.json` names as `real`. Then draw it again first (`docs/pictures/README.md`).

## What the build reads from a round

`scripts/rounds.ts` reads three forms of a round for a page with a film.

| Form | Known by | What is read |
|---|---|---|
| Three servers | `crash.jsonl` | `verdict.json` (which machines, and on which server), `times.json` (when virtax was seen on a server that has no machine), `rounds.jsonl` (what the judges said), and for each machine `<n>-panic/` with `meta.json`, `caller.jsonl`, `guest.jsonl`, `events.jsonl`, `console-*.log` |
| One server | `judged/` | `rounds.jsonl` and the one folder `<n>-panic/` in it. With my change also `steps.txt`, or else `kept.txt` (how many machines were on the server) |
| One server, virtax alone | `start.jsonl` | `meta.json`, `caller.jsonl` (questions and answers), `after.jsonl`, `console-1.txt` |

For the recorded crash of a real server, `scripts/recovery.ts` reads `two-seconds.txt` from the series folder.
The round folder names the column. Each row must agree with its `FACT` line from the same build.
A series with `"loads": true` has no such table. There the build reads the steps that the server wrote into `kept.txt` of the round. It does not know then how the rest of the silence is shared between the time before the stop and the time after the machine went on, so it gives each of the two as a range from 0 on.
When the answers of the round are packed, `open/<round>/` of the series has to have them as they are in the archive, because each of them is a link to its line. The build compares the two.
The caller timed the silence between answers. The server timed the steps from the order to stop the other processors.
The caller cannot see that order. An earlier stop leaves more time for the answer, a later stop less.
Both pairs of limits must give the caller's exact wait. The replay places the stop halfway between its limits.
During the silence the beam says how long it has been. After the answer, press the strip or use the left and right arrow
keys to read each step and the time that it took. For the first and the last step that is a range.

For a series that is only in the table, the build reads `crash.jsonl` and `servers.jsonl` (how many servers crashed, among how many), `verdict.json`, `rounds.jsonl` and one `meta.json` of its first round.

For the jobs it reads `all-rounds.txt` (a line for each round of all runs, with its verdict). Of the first run, which `summary.txt` names, it also reads `job-<n>/meta.json` and `job-<n>/caller.jsonl`, and the same two files of each lost round in `lost-<run>-<job>`. They have to say what the line says. A machine went on when one start of it answered before and after the crash, on a connection that did not end before its time.
A lost round is in the count, and the page quotes what the judge says of it. A round without a verdict is not in the count. The page says how many there are, and why.
With `plain` it also reads `counted.txt` of a series of jobs with virtax alone.

For the same crash with another build (`"like"`) it reads only `summary.txt`: the name of the build, a line for each machine, and how many servers crashed in each run.

`tests/build-run.test.ts` compares the page with the `README.md` of the repository and with `docs/EARLIER-BUILDS.md`, `docs/MORE-TESTS.md` and `docs/TESTS.md`. A count of machines that went on in one of these has to be on the page, with the same number, or in the list of the test with the reason why not.

For a long series under several loads it reads each of its rounds. Their large files are packed, so its own program [`raw.py`](../results/rented-4/raw.py) unpacks the series into a new folder first, and holds each file against `raw.txt`. The folder goes when the build ends.
From `counted.txt` the build takes the load and the wait of each round. The wait has to be the one that the judges wrote into `judged/rounds.jsonl`, the load the one of the plan (`order.txt`), and the word of the round itself `WHOLE` (`word.txt`). The words for each load, and how sure the count is, are those of the `README.md` of the series.
The drawing has a bar for each crash on a scale from 0 to 4 s. The scale is a rule from before the data. A longer wait stops the build.

For the open transaction it reads `1-panic-clients/psql.txt`, `1-panic/meta.json` and `rounds.jsonl` of each side. It takes these lines from `psql.txt`, word for word: the first two, the last question and
answer before the panic, the panic, the next question and what came of it, and the last lines. The page has dots where the file has other lines between them, and each time is a link to its line.
It refuses a session in which another process, transaction or start of Postgres answers after the crash, one that does not end with `COMMIT`, and one of virtax alone that does not end with the end of `psql`.

- `caller.jsonl` has one line for each question of the caller, `guest.jsonl` one for each answer. The first question is time 0 of the page.
- A silence is a question that waits longer than 500 ms. A caller that rests before it asks is not one.
- A machine runs again at the first answer after the longest silence.
- A server without a machine has no such answer. There the last thing that is shown is virtax itself, at the time at which it was seen running from outside. It began to run before that.
- The result of a machine is what both judges wrote into `rounds.jsonl`. The `verdict.json` in the folder of a machine was written before they judged, and the page does not use it.
- The third form has its times in ns. The page counts them in ms from the first question on, and says so over the rows.
- The third form has no judges. There the machine is lost when the connection ended with an error and the one that answers afterwards is another start of it.

`scripts/build-run.ts` adds what was counted over all rounds of the series, from `results/facts.json`:

| Facts | For |
|---|---|
| `<series>-runs`, `<series>-went-on`, `<series>-silent-s`, `<series>-confirmed-before-on-disk` | three servers, and one of three. The name of the series is its folder, with `-` for `/` |
| `<series>-went-on-*` with the version and the commit of the round, `<series>-silence-<round>`, and `<series>-confirmed-before-on-disk*` with its commit when there is one, else the page says "not counted" | one server |
| `<series>-went-on-after-<n>`, `<series>-<load>-after-<n>`, `<series>-silent-after-<n>`, `<series>-least-after-<n>` and `<series>-over-three` | a long series under several loads, with `<n>` rounds. The first one is held against the count of the judges, too |
| `counted-<series>` | one server, virtax alone: how many rounds lost the machine |
| the one count whose line stands in `<series>/summary.txt` | the jobs. They are counted once more from the lines and the files of the jobs |
| `<series>-went-on-ours` and `<series>-went-on-plain` | the open transaction. They are counted once more from `<series>/again.txt` |

A round of one server belongs to the folders beside it that differ only in the number at the end. A folder without a number is a series of its own.
Counts of the same rounds have the same end of their names, so `<series>-went-on-metal-plain-<commit>` belongs to `<series>-confirmed-before-on-disk-metal-plain-<commit>`.

It counts the same once more, from the folders beside the round or from the line that `summary.txt` has for each machine, and stops when the two differ. A machine whose server did not crash is not counted.

The longest wait of a caller comes from the rows of the judges themselves: `silent for ... s` in the `summary.txt` of three servers, `silence_ms` in the `rounds.jsonl` of one. The page says it in the unit of the row and links to the row. The seconds of a row are rounded to a tenth, so the page says "about" there.

No file of a round names the fourth server, which holds the shared storage and does not crash. The page takes that sentence from `docs/CLUSTER-TEST.md` and links to its line. Without the sentence there, three servers are refused.

No file of a round says where the caller was. For a real server the page takes that from the `README.md` of the series: it needs the words "caller on another server" and, on one line, "in the same data centre".
Without them the page says nothing about it, and the build prints a note.

A link to a raw file leads to the commit that holds the file as it is now, not to the commit of the program that wrote it.

A round is refused, and nothing is written, when for example: a folder or a file is missing, git does not hold it as it is, a judge did not say PASS (or, for virtax alone, the machine was not lost), somebody helped by hand, a console was not checked or does not show the panic and the Linux after it, a time or the count goes back, an answer is not the one to its question, there is a silence before the crash or at the end, the count after the silence is not the one before it plus 1, a confirmed write is not on the disk, or the facts and the files say different things. `tests/build-run.test.ts` has the whole list, each with a round that has this one fault.

## The page that says how it works

`how/` has the drawing of `docs/pictures/how.svg`, on a phone `how-narrow.svg`, and under it the crash of the first page step by step (`src/how/page.ts`).
The times are those of the round. Each of them links to the line of `kept.txt` that says when its step was done. `readComeback` in `scripts/rounds.ts` finds the lines while it reads the steps.
Each step names its functions. The build looks for the words with which a function begins and links to that line at the commit that holds the file. When a function has gone, or its words stand there twice, the build stops: then the step has to be told anew. The steps in `docs/DESIGN.md` name the same code.
The made-up sample has no steps of a server, so the page of the sample shows the drawing alone.

## The page that counts

`count/` loads the lines that the caller got on its two connections in [the hundred crashes](../results/hundred/README.md), and the times of the panics. It does so only when the button is pressed.
The visitor can then take one line out, send it twice or change the start that it names, and the page says which line is wrong.

| File | What it does |
|---|---|
| `scripts/count-data.py` | `npm run data:hundred`, and a part of each build: unpacks the files of `results/hundred/hundred-1`, compares them with `src/count/recording.json` and packs them for the browser. Another file is refused |
| `src/count/recording.json` | the SHA-256 of each file as it is unpacked. The browser compares what it got with it before it counts, and `npm run publish-check` does the same with `dist/` |
| `src/count/counter.ts` | the count. Its rules are those of [`count.py`](../tests/hundred/count.py): a panic needs a silence of its own that is longer than 600 ms <!-- not a result: the rule of the count -->, and a last line can still come within a second after it |
| `src/count/worker.ts` | loads, compares and counts beside the page |
| `src/count/main.ts` | draws the two silences of each crash and shows what was found |

What it cannot find: it reads what the caller wrote down, and neither the packets nor the machine's own file nor the consoles. `count.py` reads those too. A long wait without a panic is counted, but the page does not show it.
The connection that asks has no word at its end. When its last line is gone, only the number of the original says so.
The browser compares the hashes only over HTTPS or on the computer itself. Elsewhere the page says that it cannot read the recording.

## The live page

`live/` shows [33 planned crashes](../results/live-1/before.md) of a rented server. What was added to that plan after it was public is in [`changes.txt`](../results/live-1/changes.txt). The first page, the evidence page and the front page of the repository link to it.
Its rows come from `live-plan.json`, which `tests/live/plan.py` makes and the build writes into the page. So a crash has its row before its time, and without scripts too.
What came of them is in one file, `now.json`, which [`tests/live/now.py`](../tests/live/README.md) makes. It is the only thing that a page of this site asks from another address. The page asks for it again every minute until the plan is over, and then for an hour at most, until the last news are there.

| File | What it does |
|---|---|
| `src/live/words.ts` | every word of the page. Only the reason of a stop and the lines of the console come with the data |
| `src/live/data.ts` | the address of `now.json`, and what the page takes for one. A file with a field more, a field less or two things that do not go together is refused as a whole |
| `src/live/view.ts` | what the page says at one time of the clock. The same news and the same time give the same words |
| `src/live/main.ts` | asks, and writes what it got into the page, as text and never as HTML |

When a file cannot be read or does not come, the page says so and keeps the last good one, with its time.
A round whose time has come and that has no word yet stands in `playing` of `now.json`. The page says "being played" as long as that news is less than 20 minutes old, and for 30 minutes after its time at most. Once all has ended nothing is played: the round that is still counted then stands in `judging`, and `playing` is null.

## Drawings

`art/server_block.py` builds one server as a 3D model from its own numbers and writes the line drawing `art/server-block.svg`.
It needs the Blender package: `python art/server_block.py --wire art/server-block.svg`. The drawing is committed, so the build of the page does not need Blender. `--still out.png` renders a picture of the same model.

## How the first screen is made

Boxes in space, folded from flat HTML elements by the style sheets. No pictures.

| File | What it holds |
|---|---|
| `src/stage/render.ts` | the words and the faces of every box, written into the page by the build |
| `src/stage/state.ts` | what the scene shows at one moment of the run: `stateAt(run, t)`. The same time always gives the same picture |
| `src/stage/stage.ts` | shows a state, and plays the run by itself when the button is pressed |
| `src/stage/recovery.ts` | names each step of the silence on the beam and lets the reader go back through the steps |
| `src/stage/tape.ts` | the slider that moves the run, the links to a moment, and the line of the raw file for each moment |
| `src/stage/light.ts` | the light on the floor: one circle around the foot of each memory, painted on one flat sheet as the camera sees it |
| `src/styles/stage.css` | the sizes, the camera, and all that is flat |
| `src/styles/tape.css` | the bars with their slider, and the box that says what holds at a moment |
| `src/styles/room.css` | the beam with the count, the memory, and the two systems of a server |
| `src/entrance.ts` | the entrance, for someone who comes to the site. Any key, press or wheel ends it at once |
| `src/space/tilt.ts` | tips the page back with the scroll until it is the ground of the servers, then drives along it. The scene stays in the upper part of the screen |
| `src/space/way.ts` | lays the run on that ground |

Scrolling is time. The scene shows the run at the time that lies at the lower edge of the screen: what has gone by has happened, and
back up the road it goes backwards, but never to before the number at which the first screen stands. Button and scroll use the same `stateAt(run, t)`. The count is always a line of `guest.jsonl`. It is
never made up between two lines. When the scroll rests, a move that has begun goes on to its end, but no event starts and the count stands.

The road is to the scale of the time, but no stretch of it is without a word for more than a third of a screen. A longer one is made shorter. Between the step of the crash and that of the comeback lie the words that say how long the pause was.

A moment after the answer (`RESULT_MS` in `render.ts`) the result takes the place of the button, and the replay goes on behind it. With several servers that moment counts from the last machine that runs again. The button of the result plays the crash once more, and every server stands again before it falls.

Two bars stand over the button: the answers of the run with my change, and under them those of virtax alone, with both crashes at one place. That is the time at which the line of the panic was seen, and a few answers can still come after it. The round of virtax alone beside `one` has only the time of the order to crash, which is a moment earlier. A bar ends where the caller waited for an answer. What has not been played yet is pale. The slider over them stops the run at any moment. Then the page says what holds there on both sides, and links to the line of each raw file. Of virtax alone it says whether answers still come, and no count: the two recordings began at different ones, and the larger number would look like the better side.
A link can open the replay at such a moment, with or without `?run=<id>` before it:

| Link | Opens the replay |
|---|---|
| `#silence` | in the middle of the longest silence |
| `#answer` | at the first answer after it |
| `#at=4500` | at that time of the recording, in ms, as the road shows it |

Without scripts the bars are a picture, and `#silence` and `#answer` lead to the same two places of the list under the first screen. Only the first run is there then, because `?run=<id>` needs scripts.

On a screen a little shorter than the stage, the first scroll shows the lower edge of the stage, and only then the page tips. When the page scrolls by itself, any scroll of the reader stops it. If the page then rests half tipped, it moves on after a short rest, until it is fully tipped or flat again.
Without scripts, with reduced motion, or on a screen lower than 560 px nothing tips. The run is then a plain list under the first screen.

## Fonts and tools

- Anybody, Instrument Sans and Martian Mono are in `public/fonts/`, each with its SIL Open Font License 1.1 text beside it. They are the Latin cuts of the Fontsource packages, version 5.3.1.
- GSAP 3.15.1 is pinned for the entrance of the page. It comes under its makers' own no-charge licence (gsap.com/standard-license), not under Apache-2.0.
