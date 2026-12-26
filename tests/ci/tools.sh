#!/usr/bin/env bash
# Installs a pinned tool on the build machine and refuses a file with another checksum.
# zig, bpf-linker and Go take their version and checksum from virtax/setup, where virtax pins them.
set -euo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/fetch.sh"
setup=$(dirname "${BASH_SOURCE[0]}")/../../virtax/setup

pinned() { # pinned <name in virtax/setup>: its first value, which is the one for x86-64
  local value
  value=$(sed -n "s/^ *$1=//p" "$setup" | head -n 1)
  [ -n "$value" ] || { echo "virtax/setup names no $1" >&2; return 1; }
  echo "$value"
}

# One version on every machine, so that a script passes or fails everywhere alike.
shellcheck_version=0.12.0
shellcheck_sha256=11b3672390576d2dc9d7172d52d51a90f917100b07e0f840a1a96bcc6bc9294e

fetch() { # fetch <address> <sha256> <file to write>
  fetch_any "$2" "$3" "$1"
}

# ziglang.org can serve a build machine so slowly that the job runs out of time, and asks automated
# users to take one of its mirrors (ziglang.org/download/community-mirrors.txt).
zig_from=(https://zig.squirl.dev https://zig.chainsafe.dev https://zig.bcr.ist https://pkg.hexops.org/zig)

get() { # get <address> <sha256> <program in the archive>
  local dir
  dir=$(mktemp -d)
  fetch "$1" "$2" "$dir/tool.tar.gz"
  tar -xzf "$dir/tool.tar.gz" -C "$dir" "$3"
  sudo install -m 0755 "$dir/$3" "/usr/local/bin/$3"
}

for tool in "$@"; do
  case $tool in
    gitleaks)
      get https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
        551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb gitleaks
      gitleaks version
      ;;
    shellcheck)
      dir=$(mktemp -d)
      fetch "https://github.com/koalaman/shellcheck/releases/download/v$shellcheck_version/shellcheck-v$shellcheck_version.linux.x86_64.tar.gz" \
        "$shellcheck_sha256" "$dir/shellcheck.tar.gz"
      tar -xzf "$dir/shellcheck.tar.gz" -C "$dir"
      sudo install -m 0755 "$dir/shellcheck-v$shellcheck_version/shellcheck" /usr/local/bin/shellcheck
      shellcheck --version | sed -n 2p
      ;;
    actionlint)
      get https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
        8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 actionlint
      actionlint -version
      ;;
    reuse)
      # Every package of it is pinned with its checksum in reuse-requirements.txt.
      python3 -m venv "$HOME/.local/reuse"
      "$HOME/.local/reuse/bin/pip" install --quiet --require-hashes --only-binary :all: --no-deps \
        -r "$(dirname "${BASH_SOURCE[0]}")/reuse-requirements.txt"
      sudo ln -sfn "$HOME/.local/reuse/bin/reuse" /usr/local/bin/reuse
      reuse --version | head -1
      ;;
    zig)
      version=$(pinned zig_version)
      sum=$(pinned zig_sha256)
      dir=$(mktemp -d)
      file=zig-x86_64-linux-$version.tar.xz
      addresses=()
      for mirror in "${zig_from[@]}"; do addresses+=("$mirror/$file?source=as-you-were-ci"); done
      fetch_any "$sum" "$dir/zig.tar.xz" "${addresses[@]}" "https://ziglang.org/download/$version/$file"
      sudo tar -xJf "$dir/zig.tar.xz" -C /usr/local/lib
      sudo ln -sfn "/usr/local/lib/zig-x86_64-linux-$version/zig" /usr/local/bin/zig
      echo "zig $(zig version), archive sha256 $sum"
      ;;
    bpf-linker)
      version=$(pinned bpf_linker_version)
      sum=$(pinned bpf_linker_sha256)
      dir=$(mktemp -d)
      fetch "https://github.com/aya-rs/bpf-linker/releases/download/v$version/bpf-linker-x86_64-unknown-linux-musl.tar.zst" \
        "$sum" "$dir/bpf-linker.tar.zst"
      tar --zstd -xf "$dir/bpf-linker.tar.zst" -C "$dir"
      sudo install -m 0755 "$dir/bpf-linker" /usr/local/bin/bpf-linker
      bpf-linker --version
      ;;
    pebble)
      # The certificate server that virtax's own tests of certificates talk to, as virtax/setup pins it.
      version=$(pinned pebble_version)
      sum=$(pinned pebble_sha256)
      dir=$(mktemp -d)
      fetch "https://github.com/letsencrypt/pebble/releases/download/v$version/pebble-linux-amd64.tar.gz" \
        "$sum" "$dir/pebble.tar.gz"
      tar -xzf "$dir/pebble.tar.gz" -C "$dir"
      sudo install -m 0755 "$dir/pebble-linux-amd64/linux/amd64/pebble" /usr/local/bin/pebble
      pebble -version
      ;;
    llvm)
      # The guest's kernel module is built with the clang of the same major version as zig's, which
      # virtax/setup takes from apt.llvm.org. apt checks each package against the key pinned here.
      major=$(pinned llvm_major)
      dir=$(mktemp -d)
      fetch https://apt.llvm.org/llvm-snapshot.gpg.key \
        8b2a587ffd672c4687e7581dad4b2f6c1bb2ad6b480cd9771ba2ff48e0b8c75d "$dir/llvm.key"
      gpg --batch --yes --dearmor -o "$dir/llvm.gpg" "$dir/llvm.key"
      sudo install -m 0644 "$dir/llvm.gpg" /usr/share/keyrings/llvm.gpg
      # shellcheck source=/dev/null
      codename=$(. /etc/os-release && echo "$VERSION_CODENAME")
      echo "deb [signed-by=/usr/share/keyrings/llvm.gpg] http://apt.llvm.org/$codename/ llvm-toolchain-$codename-$major main" |
        sudo tee "/etc/apt/sources.list.d/llvm-$major.list" > /dev/null
      sudo apt-get update -qq
      sudo apt-get install -y -qq --no-install-recommends "clang-$major" "lld-$major" "llvm-$major" > /dev/null
      "clang-$major" --version | head -n 1
      ;;
    go)
      # worker/images builds with this Go alone since v0.1.22, and refuses any other.
      version=$(pinned go_version)
      sum=$(pinned go_sha256)
      dir=$(mktemp -d)
      fetch "https://go.dev/dl/go$version.linux-amd64.tar.gz" "$sum" "$dir/go.tar.gz"
      sudo mkdir -p "/usr/local/lib/go-$version"
      sudo tar -xzf "$dir/go.tar.gz" -C "/usr/local/lib/go-$version" --strip-components=1
      for name in go gofmt; do sudo ln -sfn "/usr/local/lib/go-$version/bin/$name" "/usr/local/bin/$name"; done
      GOTOOLCHAIN=local go version
      ;;
    *) echo "no tool called $tool"; exit 1 ;;
  esac
done
