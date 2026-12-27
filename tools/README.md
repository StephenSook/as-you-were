These Git hooks can stop a commit or push before private text leaves the repository.

| Open | What Git refuses |
| --- | --- |
| [pre-commit](hooks/pre-commit) | The staged secret scan fails, or added lines contain long dashes or curly quotes. |
| [commit-msg](hooks/commit-msg) | The subject is too long, or a line breaks one of the rules in the file. |
| [pre-push](hooks/pre-push) | A scan for secrets fails, or the time for changes is over. |

[install.sh](hooks/install.sh) copies the hooks into the Git hooks folder shared by worktrees.

From the repository root, run `bash tests/ci/hooks.sh` with Git and Gitleaks. It installs the hooks in a temporary repository and tests pushes to another local repository. GitHub's [secrets job](../.github/workflows/ci.yml) fails if a clean push is blocked or a push with a planted word is let through.
