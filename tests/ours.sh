#!/usr/bin/env bash
# Lists what we changed in virtax since it came in.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ours=$(grep -oE '^Import commit: `[0-9a-f]{40}`' docs/VIRTAX-IMPORT.md | grep -oE '[0-9a-f]{40}')
git diff --stat=160 "$ours" -- virtax/
