#!/usr/bin/env bash
# door.sh <what...>: on a runner of GitHub. Builds the worker's tests with each named change and runs those of the taps and of an older view.
# "before" is the code before both repairs, "alone" the tree of the one before the last commit, a letter one line of door.py put back.
set -uo pipefail
cd "$(dirname "$0")/../.."
top=$PWD
bash tests/ci/tools.sh zig bpf-linker || exit 2
sudo sysctl -qw net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
(cd virtax && rustup toolchain install && cargo fetch --locked) || exit 2
(cd virtax/worker/ebpf && rustup toolchain install) || exit 2
(cd virtax/worker/images && GOTOOLCHAIN=local go mod download) || exit 2
VIRTAX_KERNEL_HEADERS=$(bash tests/ci/headers.sh) || exit 2
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
src=virtax/worker/bin/src last=HEAD
for what in "$@"; do
  git checkout -q "$last" -- virtax || exit 2
  words='work::tests::taps work::tests::older work::tests::alter work::found work::tests::last::prepared'
  case $what in
    before) for f in work.rs work/found.rs work/alter.rs; do git show "$last~2:$src/$f" > $src/$f || exit 2; done
      python3 -I tests/ci/door.py before . || exit 2; words='work::tests::taps work::tests::older' ;;
    now) : ;;
    alone) git checkout -q "$last~1" -- virtax || exit 2; rm -- $src/work/tests/taps.rs; words='work::tests::older work::tests::alter work::found' ;;
    *) python3 -I tests/ci/door.py "$what" . || exit 2 ;;
  esac
  find $src -name '*.rs' -exec touch {} +
  echo "::group::build $what"
  (cd virtax && cargo test --locked -p virtax-worker --bin virtax-worker --no-run) 2>&1 | tee /tmp/build.txt | grep -v '^ *\(Compiling\|Downloaded\)'
  echo "::endgroup::"
  program=$(sed -n 's/.*Executable.*(\(.*\)).*/\1/p' /tmp/build.txt | tail -n 1)
  [ -n "$program" ] || { echo "== $what: it does not build"; exit 1; }
  # shellcheck disable=SC2086 # words are words
  (cd virtax/worker/bin && sudo env "PATH=$PATH" unshare -n -- "$top/virtax/$program" --include-ignored --test-threads 2 $words) > /tmp/run.txt 2>&1
  echo "== $what rc=$?"
  one=work::tests::last::prepared::as_root_a_line_that_a_thread_without_a_log_came_to_first_is_kept
  (cd virtax/worker/bin && sudo env "PATH=$PATH" unshare -n -- "$top/virtax/$program" --include-ignored --exact $one) > /tmp/one.txt 2>&1; echo "== $what, the new test alone rc=$?"
  grep -a '^test ' /tmp/one.txt
  bad=0; for _ in $(seq 25); do (cd virtax/worker/bin && sudo env "PATH=$PATH" unshare -n -- "$top/virtax/$program" --include-ignored --test-threads 2 as_root_a_tap_removed_from_outside as_root_a_machine_started_again_after_its_host) > /tmp/two.txt 2>&1 || { bad=$((bad + 1)); grep -a '^test .*FAILED' /tmp/two.txt; }; done
  echo "== $what, the two tests side by side: $bad of 25 failed, $(grep -a -c '^test .* ok' /tmp/two.txt) ok in the last"
  grep -a '^test ' /tmp/run.txt | grep -av ' ok$'
  grep -a -A3 'panicked at' /tmp/run.txt | cut -c1-240 | head -n 60
done
