#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# odd.c as the kernel that virtax's monitor starts:  build.sh <file> [-DAGAIN=1] [-DLISTED=1]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
"${CC:-cc}" -std=gnu11 -O2 -Wall -Wextra -Wno-missing-field-initializers -Werror -ffreestanding -fno-stack-protector -fcf-protection=none -fno-pic -mno-red-zone \
  -mgeneral-regs-only -mcmodel=small -static -nostdlib -no-pie -Wl,-T,"$here/odd.ld",--build-id=none,--no-warn-rwx-segments -o "${1:?a file}" "${@:2}" "$here/odd.c"
