#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Builds odd.c and changes its registers one by one (try.c). It needs /dev/kvm on an x86-64 server and no root rights.
#   try.sh <folder for what is built> [seed]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=${1:?a folder} seed=${2:-1}
mkdir -p "$to"
bash "$here/build.sh" "$to/odd"
"${CC:-cc}" -std=gnu11 -O2 -Wall -Wextra -Wno-missing-field-initializers -Werror -o "$to/try" "$here/try.c"
for how in "" odd-calls odd-listed; do timeout 300 "$to/try" "$to/odd" "$seed" $how; done
