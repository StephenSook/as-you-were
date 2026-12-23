# The page

A static page that shows one recorded run: the servers fall at the run's times, their memory stays lit, the caller's count goes on.
Every number on it comes from a run folder under `results/`. No number is typed in.

## Commands

Node 22.18 or newer.

| Command | What it does |
|---|---|
| `npm ci` | installs the pinned tools |
| `npm run build` | reads `../results/run-*`, writes `public/data/`, builds `dist/`. Stops when a run folder cannot be trusted or when there is none |
| `npm run publish-check` | stops when `dist/` holds sample data. Run it before every publish |
| `npm run build:sample` | the same build from the made-up folders in `tests/rounds/`. The page then says "Sample data. Not a run." in large letters |
| `npm test` | all tests, the pages in Chromium. The page tests build the sample page first. `npm test -- tokens` runs one group |
| `BROWSERS=all npm test` | the pages in Firefox and WebKit too. Install them with `npx playwright install firefox webkit`. On Windows WebKit has to run on a Linux, `playwright.config.ts` says how |
| `npm run tokens` | writes `src/styles/tokens.css` again after a change in `tokens/tokens.json` |

## What the build reads from a run folder

Only `readRaw` in `scripts/build-run.ts` knows these names.

| File | What is read |
|---|---|
| `meta.json` | `run_id` (the folder's name), `commit`, `date_utc`, `servers`, `real`, `virtax`, `clock` (must be `caller`), `sample`, `stage` |
| `verdict.json` | `python` and `go`, both must be `PASS`. `silence_ms`, when it is there, must be the pause that the answers show |
| `events.jsonl` | per line `t_ms`, `server`, `step`, `count`, `text`, `file`, `line`, `kind` |
| `caller.jsonl` | one line for each question of the caller: `t_ms`, `count`. The first one is time 0 of the page |
| `guest.jsonl` | one line for each answer, in the order of the questions: `t_ms`, `count`. The page takes its counts and the pause from here |
| `count.csv` | the same once more for each tenth of a second. It must agree with the answers |
| `SHA256SUMS` | every other file of the folder must match its line |
| the file that an event names | its line `line` must hold the event's `text` |

A silence is a question that waits longer than 500 ms. A caller that rests before it asks is
not one. The machines run again at the first answer after the silence: that answer is the event, and a later line about it is not.

`results/facts.json` holds one entry for each row of the evidence page, and other measured numbers, which the page leaves out: `{id: {value, unit, n, worst, commit, run, source_line, must_fail}}`.
The ids are `run-a`, `run-b`, `control-plain`, `control-no-kept-disk` and `control-no-capture`. `value` is the count of rounds that went on, `n` the count of rounds, `worst` the longest pause in ms or null, `source_line` is `path/in/the/repository:line`, and `must_fail` marks a control.
`run` is the folder of one of these rounds. Its pause may not be longer than `worst`.

A link to a raw file leads to the commit that holds the file, not to the `commit` of the round: that is the program, and the files come later.

A folder is refused when: it is empty, a sum is wrong, a checker did not say PASS, git does not know the commit, a second clock is named, the count never changes, a time or the count goes back, there is a silence without a panic, the run starts or ends in a silence, an answer is not the one to its question, the files do not agree, git does not hold the folder as it is, or the count after the pause is not the count before it plus 1.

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
| `src/stage/light.ts` | the light on the floor: one circle around the foot of each memory, painted on one flat sheet as the camera sees it |
| `src/styles/stage.css` | the sizes, the camera, and all that is flat |
| `src/styles/room.css` | the beam with the count, the memory, and the two systems of a server |
| `src/entrance.ts` | the entrance, once in a session. Any key, press or wheel ends it at once |
| `src/space/tilt.ts` | tips the page back with the scroll until it is the ground of the servers, then drives along it. The scene stays in the upper part of the screen |
| `src/space/way.ts` | lays the run on that ground |

Scrolling is time. The scene shows the run at the time that lies at the lower edge of the screen: what has gone by has happened, and
back up the road it goes backwards. Button and scroll use the same `stateAt(run, t)`. The count is always a line of `guest.jsonl`. It is
never made up between two lines. When the scroll rests, a move that has begun goes on to its end, but no event starts and the count stands.

Without scripts, with reduced motion, or on a screen lower than 560 px nothing tips. The run is then a plain list under the first screen.

## Fonts and tools

- Anybody, Instrument Sans and Martian Mono are in `public/fonts/`, each with its SIL Open Font License 1.1 text beside it. They are the Latin cuts of the Fontsource packages, version 5.3.1.
- GSAP 3.15.1 is pinned for the entrance of the page. It comes under its makers' own no-charge licence (gsap.com/standard-license), not under Apache-2.0.
