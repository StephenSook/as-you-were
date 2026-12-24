#!/usr/bin/env bash
# merge-ok.sh <commit, 40 hex digits> [owner/repository] [--dropped <job>]...
# Says whether that commit may be merged: every job of tests/ci/jobs.txt, as main lists them and as the
# commit does, ran and ended in success, no other check of the workflows did otherwise, and no check of another
# service failed. A commit that changes virtax/ also needs the record of a run, on a machine of our own,
# of the tests that a runner leaves out (tests/ci/left-out.txt): the last line that
# "bash tests/ci/suite.sh left-out" prints, in the pull request or a comment on it by one of the project.
# No review thread of its pull request may be unresolved.
# A run of a pull request leaves out the parts of the suite that the branch cannot have changed, so a whole
# run of that very commit on a branch suite/... is asked for too, with every job of the list in it:
# "git push origin <commit>:refs/heads/suite/<name>".
# Run it, then: gh pr merge <number> --merge --match-head-commit <commit>
# then: merge-ok.sh --after <number> [owner/repository]
# which waits some minutes (AYW_AFTER_SECONDS) and reads the threads once more: review bots write late.
# AYW_CHECK_RUNS names a file of "name, status, conclusion, service" lines to read in place of GitHub;
# with it, AYW_CHANGED names a file of the changed paths, AYW_RECORD one of what was written and
# AYW_MAIN_JOBS main's list of jobs, AYW_PULLS names the pull requests and AYW_WHOLE a file of the jobs of
# the runs on suite/..., lines "run, branch, job, conclusion"; "gh" still answers for the threads.
# A commit cannot take a job out of its own check: a job that main names and the commit does not is a
# refusal, unless --dropped names it.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
refuse() { echo "merge refused: $1"; exit 1; }

# Names each review thread of a pull request that is not marked resolved, and then fails. A question that
# GitHub does not answer is a refusal and not "no thread".
unresolved() { # unresolved <number of the pull request>
  local number=$1 query found path line who
  # shellcheck disable=SC2016 # the dollar signs are GraphQL's
  query='query($owner: String!, $name: String!, $number: Int!, $endCursor: String) {
    repository(owner: $owner, name: $name) { pullRequest(number: $number) {
      reviewThreads(first: 100, after: $endCursor) { pageInfo { hasNextPage endCursor }
        nodes { isResolved path line originalLine comments(first: 1) { nodes { author { login } } } } } } } }'
  found=$(gh api graphql --paginate -f owner="${repo%/*}" -f name="${repo#*/}" -F number="$number" -f query="$query" \
    --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved | not)
      | [.path, (.line // .originalLine // 0), (.comments.nodes[0].author.login // "?")] | @tsv') ||
    refuse "GitHub did not answer about the review threads of pull request $number"
  found=$(tr -d '\r' <<< "$found")
  [ -n "$found" ] || return 0
  while IFS=$'\t' read -r path line who; do
    echo "unresolved review thread: $path:$line ($who), pull request $number"
  done <<< "$found"
  return 1
}

repo=StephenSook/as-you-were
if [ "${1:-}" = --after ]; then
  [[ ${2:-} =~ ^[0-9]+$ ]] && [ $# -le 3 ] || refuse 'give the number of the pull request: --after <number> [owner/repository]'
  repo=${3:-$repo}
  sleep "${AYW_AFTER_SECONDS:-420}"
  unresolved "$2" || { echo "after the merge of pull request $2: read them, they are not answered"; exit 1; }
  echo "merge-ok: no unresolved review thread on pull request $2"
  exit 0
fi

sha=${1:-}
shift || true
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
  pulls=${AYW_PULLS?}
  whole=$(cat "${AYW_WHOLE:?}")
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
  found=$(gh api "repos/$repo/actions/workflows/ci.yml/runs?head_sha=$sha&event=push&per_page=100" \
    --jq '.workflow_runs[] | select(.head_branch | startswith("suite/")) | [.id, .head_branch] | @tsv') ||
    refuse 'GitHub did not name the runs of that commit'
  whole=''
  while IFS=$'\t' read -r run branch; do
    [ -n "$run" ] || continue
    branch=${branch%$'\r'}
    # git takes quotes, brackets and "#" in a name. Nothing from outside goes into a jq program, and a name
    # with more in it than these is not taken at all.
    [[ $run =~ ^[0-9]+$ && $branch =~ ^suite/[A-Za-z0-9._/-]+$ ]] ||
      refuse "run $run is on a branch with a name that this gate does not take: $branch"
    whole+=$(AYW_RUN=$run AYW_BRANCH=$branch gh api --paginate "repos/$repo/actions/runs/$run/jobs?filter=latest&per_page=100" \
      --jq '.jobs[] | [env.AYW_RUN, env.AYW_BRANCH, .name, .conclusion // "none"] | @tsv') ||
      refuse 'GitHub did not show the jobs of a run'
    whole+=$'\n'
  done <<< "$found"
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
[ -n "$pulls" ] || refuse 'no pull request holds this commit, so its review threads cannot be read'
for number in $pulls; do
  unresolved "$number" || bad=1
done
[ "$seen" -ge "$wanted" ] || refuse "$seen checks for $wanted jobs"
[ "$bad" = 0 ] || refuse 'see above'

# One run on suite/... in which every job of the list ended in success: not a job from here and one from there.
whole=$(tr -d '\r' <<< "$whole")
full='' nearest="there is none"
while IFS= read -r run; do
  [ -n "$run" ] || continue
  missing=0
  while IFS= read -r job; do
    case $job in '' | '#'*) continue ;; esac
    awk -F '\t' -v r="$run" -v j="$job" '$1 == r && $3 == j && $4 == "success" { found = 1 } END { exit !found }' \
      <<< "$whole" || missing=$((missing + 1))
  done <<< "$(names "$jobs")"
  if [ "$missing" = 0 ]; then
    full="run $run on $(awk -F '\t' -v r="$run" '$1 == r { print $2; exit }' <<< "$whole")"
  else
    nearest="run $run lacks $missing"
  fi
done <<< "$(cut -f1 <<< "$whole" | sort -u)"
[ -n "$full" ] || refuse "no whole run on suite/... of $sha with all $wanted jobs green ($nearest)"
echo "the whole suite ran on that commit: $full"
out_named=$(grep -c -v -e '^#' -e '^$' <<< "$left" || true)
if [ "$out_named" != 0 ] && grep -q '^virtax/' <<< "$changed"; then
  # Through a pipe: Git Bash on Windows hangs on a here-string of 65,536 to about 65,600 bytes.
  record=$(printf '%s\n' "$said" | tr -d '\r' |
    sed -n "s/.*\(left-out: [0-9]* of $out_named passed, of \([0-9a-f]\{7,40\}\)\).*/\2 \1/p" |
    awk -v sha="$sha" 'index(sha, $1) == 1 { sub(/^[^ ]* /, ""); line = $0 } END { print line }')
  [ -n "$record" ] || refuse "virtax changed, and there is no record of a run of the $out_named left-out tests on $sha"
  echo "record of the left-out tests, read it before you merge: $record"
fi
echo "merge-ok: $sha, $wanted jobs of the list ran, $seen checks seen, none failed"
for number in $pulls; do echo "after the merge: bash tests/merge-ok.sh --after $number"; done
