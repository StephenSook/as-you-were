These scripts check the repository and test whether GitHub reports a failure when something breaks.

| Open | What turns red |
| --- | --- |
| [workflow.py](workflow.py) | `text` fails if a job in the workflow is missing from [jobs.txt](jobs.txt) or listed twice. |
| [green.py](green.py) | `text` fails if a step can hide an error without a listed reason. |
| [controls.sh](controls.sh) | `text` fails if the judge counts too few [recorded controls](../../results/crash-controls-1). |
| [suite.sh](suite.sh) | A `suite` job turns red if a virtax test program ends without its summary. |
| [order.sh](order.sh) | `suite (cluster-order)` turns red if a test of the cluster's slowest program passed in no job, or in two. |
| [which.py](which.py) | `site` and `witness` fail if one of their tests passed in no part, or in two. |
| [jump.py](jump.py) | `papers` fails if a link to a function no longer leads to its line. `--write` puts it right. |
| [anchors.py](anchors.py) | `papers` fails if a link in our Markdown files leads to a heading, a file or a folder that is not there. |
| [moved.py](moved.py) | `papers` fails if a line of the front page as it was before it was made short ([front-page-before.txt](front-page-before.txt)) stands nowhere any more, or if a word in [moved.txt](moved.txt), the list of the lines that were changed on purpose, is not so. |
| [theirs.py](theirs.py) | `papers` fails if one of virtax's own Rust tests is gone from our tree. It names those that we changed. |
| [ran.py](ran.py) | `papers` fails if [docs/TESTS.md](../../docs/TESTS.md) and [ran.txt](ran.txt) differ about how many of virtax's own tests ran in the CI run of the 100-round build. |
| [stranger.py](stranger.py) | `stranger` turns red if a command of the front page, or of the two pages with the other commands, fails as it stands there, if the program's list does not know it, or if the front page has no link to one of the two. |
| [selftest.sh](selftest.sh) | The job running a check fails if the check accepts a planted fault. |

The other files check builds, licenses, history and secrets, or compare tests with unchanged virtax.

Run `python3 tests/ci/workflow.py` from the repository root. GitHub's [text job](../../.github/workflows/ci.yml) runs the same check.
