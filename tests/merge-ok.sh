#!/usr/bin/env bash
# merge-ok.sh <commit, 40 hex digits> [owner/repository] [--dropped <job>]...
# Says whether that commit may be merged: every job of tests/ci/jobs.txt, as main lists them and as the
# commit does, ran and ended in success, no other check of the workflows did otherwise, and no check of another
# service failed. A commit that changes virtax/ also needs the record of a run, on a machine of our own,
# of the tests that a runner leaves out (tests/ci/left-out.txt): the last line that
# "bash tests/ci/suite.sh left-out" prints, in the pull request or a comment on it by one of the project.
# Run it, then: gh pr merge <number> --merge --match-head-commit <commit>
# AYW_CHECK_RUNS names a file of "name, status, conclusion, service" lines to read in place of GitHub;
# with it, AYW_CHANGED names a file of the changed paths, AYW_RECORD one of what was written and
# AYW_MAIN_JOBS main's list of jobs.
# A commit cannot take a job out of its own check: a job that main names and the commit does not is a
# refusal, unless --dropped names it.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
refuse() { echo "merge refused: $1"; exit 1; }

sha=${1:-}
shift || true
repo=StephenSook/as-you-were
if [ $# -gt 0 ] && [[ $1 != --* ]]; then repo=$1; shift; fi
dropped=''
while [ $# -gt 0 ]; do
  [ "$1" = --dropped ] && [ $# -ge 2 ] || refuse "not understood: $*"
  dropped+=$2$'\n'
  shift 2
done
[[ $sha =~ ^[0-9a-f]{40}$ ]] || refuse 'give the whole commit id, 40 hex digits'

if [ -n "${AYW_CHECK_RUNS:-}" ]; then
  runs=$(cat "$AYW_CHECK_RUNS")
  jobs=$(cat "$here/ci/jobs.txt")
  left=$(cat "$here/ci/left-out.txt")
  changed=$(cat "${AYW_CHANGED:?}")
  said=$(cat "${AYW_RECORD:?}")
  main_jobs=$(cat "${AYW_MAIN_JOBS:?}")
else
  runs=$(gh api --paginate "repos/$repo/commits/$sha/check-runs?per_page=100" \
    --jq '.check_runs[] | [.name, .status, .conclusion // "none", .app.slug] | @tsv') || refuse 'GitHub did not answer'
  jobs=$(gh api "repos/$repo/contents/tests/ci/jobs.txt?ref=$sha" -H 'Accept: application/vnd.github.raw') ||
    refuse 'that commit has no list of jobs'
  main_jobs=$(gh api "repos/$repo/contents/tests/ci/jobs.txt?ref=main" -H 'Accept: application/vnd.github.raw') ||
    refuse 'main has no list of jobs'
  left=$(gh api "repos/$repo/contents/tests/ci/left-out.txt?ref=$sha" -H 'Accept: application/vnd.github.raw') ||
    refuse 'that commit has no list of the tests left out'
  changed=$(gh api "repos/$repo/compare/main...$sha" --jq '.files[].filename') || refuse 'GitHub did not say what changed'
  # GitHub names at most 300 files: a longer change counts as one of virtax and of the workflow.
  [ "$(grep -c . <<< "$changed" || true)" -lt 300 ] || changed=$'virtax/\ntests/ci/jobs.txt\n.github/workflows/'
  pulls=$(gh api "repos/$repo/commits/$sha/pulls" --jq '.[].number') || refuse 'GitHub did not name the pull request'
  said=''
  for number in $pulls; do
    ours='select(.author_association == "OWNER" or .author_association == "MEMBER" or .author_association == "COLLABORATOR") | .body // ""'
    said+=$(gh api "repos/$repo/issues/$number" --jq "$ours")$'\n' || refuse 'GitHub did not show the pull request'
    said+=$(gh api --paginate "repos/$repo/issues/$number/comments?per_page=100" --jq ".[] | $ours")$'\n' ||
      refuse 'GitHub did not show the comments'
  done
fi

names() { tr -d '\r' <<< "$1" | grep -v -e '^#' -e '^$' || true; }
gone=$(grep -vxF -f <(names "$jobs") <<< "$(names "$main_jobs")" || true)
wanted=0 bad=0
while IFS= read -r job; do
  [ -n "$job" ] || continue
  if grep -qxF -- "$job" <<< "$dropped"; then
    echo "note: main asks for $job, this commit does not, and you named it"
  else
    echo "main asks for $job, which this commit dropped from tests/ci/jobs.txt: --dropped \"$job\" lifts it"
    bad=1
  fi
done <<< "$gone"
read_it=$(grep -E '^(tests/ci/jobs\.txt$|\.github/workflows/)' <<< "$changed" | sort | tr '\n' ' ' || true)
[ -z "$read_it" ] || echo "READ THE DIFF of $read_it before you merge: it says which jobs run"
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
out_named=$(grep -c -v -e '^#' -e '^$' <<< "$left" || true)
if [ "$out_named" != 0 ] && grep -q '^virtax/' <<< "$changed"; then
  record=$(tr -d '\r' <<< "$said" |
    sed -n "s/.*\(left-out: [0-9]* of $out_named passed, of \([0-9a-f]\{7,40\}\)\).*/\2 \1/p" |
    awk -v sha="$sha" 'index(sha, $1) == 1 { sub(/^[^ ]* /, ""); line = $0 } END { print line }')
  [ -n "$record" ] || refuse "virtax changed, and there is no record of a run of the $out_named left-out tests on $sha"
  echo "record of the left-out tests, read it before you merge: $record"
fi
echo "merge-ok: $sha, $wanted jobs of the list ran, $seen checks seen, none failed"
