#!/usr/bin/env bash
# merge-ok.sh <commit, 40 hex digits> [owner/repository]
# Says whether that commit may be merged: every job of tests/ci/jobs.txt (as that commit lists them)
# ran and ended in success, no other check of the workflows did otherwise, and no check of another
# service failed. Run it, then: gh pr merge <number> --merge --match-head-commit <commit>
# AYW_CHECK_RUNS names a file of "name, status, conclusion, service" lines to read in place of GitHub.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
refuse() { echo "merge refused: $1"; exit 1; }

sha=${1:-}
repo=${2:-StephenSook/as-you-were}
[[ $sha =~ ^[0-9a-f]{40}$ ]] || refuse 'give the whole commit id, 40 hex digits'

if [ -n "${AYW_CHECK_RUNS:-}" ]; then
  runs=$(cat "$AYW_CHECK_RUNS")
  jobs=$(cat "$here/ci/jobs.txt")
else
  runs=$(gh api --paginate "repos/$repo/commits/$sha/check-runs?per_page=100" \
    --jq '.check_runs[] | [.name, .status, .conclusion // "none", .app.slug] | @tsv') || refuse 'GitHub did not answer'
  jobs=$(gh api "repos/$repo/contents/tests/ci/jobs.txt?ref=$sha" -H 'Accept: application/vnd.github.raw') ||
    refuse 'that commit has no list of jobs'
fi

wanted=0 bad=0
while IFS= read -r job; do
  case $job in '' | '#'*) continue ;; esac
  wanted=$((wanted + 1))
  if ! awk -F '\t' -v job="$job" '$1 == job && $4 == "github-actions" { found = 1 } END { exit !found }' <<< "$runs"; then
    echo "missing: $job"
    bad=1
  fi
done <<< "$jobs"
[ "$wanted" -ge 1 ] || refuse 'the list of jobs is empty'

seen=0
while IFS=$'\t' read -r name status conclusion service; do
  [ -n "$name" ] || continue
  seen=$((seen + 1))
  if [ "$service" = github-actions ]; then
    if [ "$status" != completed ] || [ "$conclusion" != success ]; then
      echo "not green: $name ($status, $conclusion)"
      bad=1
    fi
  elif [ "$status" != completed ]; then
    echo "note: $name of $service has not finished, read it before you merge"
  elif [ "$conclusion" != success ] && [ "$conclusion" != neutral ] && [ "$conclusion" != skipped ]; then
    echo "not green: $name of $service ($conclusion)"
    bad=1
  fi
done <<< "$runs"
[ "$seen" -ge "$wanted" ] || refuse "$seen checks for $wanted jobs"
[ "$bad" = 0 ] || refuse 'see above'
echo "merge-ok: $sha, $wanted jobs of the list ran, $seen checks seen, none failed"
