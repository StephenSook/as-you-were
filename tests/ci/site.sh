#!/usr/bin/env bash
# The tests of the page (site/): installed from its lock file, type-checked, then every test, none left out.
# site.sh [root of the repository]. AYW_PREPARE=1 installs the browser's system packages too (it uses sudo).
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
stop() { echo "$1"; exit 1; }

if [ ! -d site ]; then
  echo 'site: no site/ folder here yet, so there is nothing to test'
  exit 0
fi
[[ $(node --version) == v22.* ]] || stop "site: Node 22 is needed, this is $(node --version)"
cd site
[ -f package-lock.json ] || stop 'site: no package-lock.json'
npm ci --no-audit --no-fund
if [ "${AYW_PREPARE:-}" = 1 ]; then
  npx --no-install playwright install --with-deps chromium
else
  npx --no-install playwright install chromium
fi
npx --no-install tsc --noEmit || stop 'site: the types do not check'

log=$(mktemp)
npx --no-install playwright test --list > "$log" || { cat "$log"; stop 'site: the tests cannot be listed'; }
# The step that builds the page is a test too: it alone proves nothing.
listed=$(grep -cE '\.(test|spec)\.ts:[0-9]+' "$log" || true)
all=$(sed -n 's/^Total: \([0-9]*\) tests\{0,1\} in .*/\1/p' "$log")
[ "$listed" -gt 0 ] || stop 'site: there is no test'

npm test 2>&1 | tee "$log" || stop 'site: tests failed'
passed=$(sed -n 's/^ *\([0-9]*\) passed.*/\1/p' "$log")
if grep -qE '^ *[0-9]+ (skipped|flaky|did not run)' "$log"; then stop 'site: a test was skipped, was flaky or did not run'; fi
[ "$passed" = "$all" ] || stop "site: $passed tests passed of $all listed"
echo "site: $listed tests and the build of the page, all passed"
