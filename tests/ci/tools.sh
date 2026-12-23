#!/usr/bin/env bash
# Installs a pinned tool on the build machine and refuses a file with another checksum.
set -euo pipefail

get() { # get <address> <sha256> <program in the archive>
  local dir
  dir=$(mktemp -d)
  curl -fsSL --retry 3 -o "$dir/tool.tar.gz" "$1"
  echo "$2  $dir/tool.tar.gz" | sha256sum -c -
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
    actionlint)
      get https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
        8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 actionlint
      actionlint -version
      shellcheck --version | sed -n 2p
      ;;
    reuse)
      # Every package of it is pinned with its checksum in reuse-requirements.txt.
      python3 -m venv "$HOME/.local/reuse"
      "$HOME/.local/reuse/bin/pip" install --quiet --require-hashes --only-binary :all: --no-deps \
        -r "$(dirname "${BASH_SOURCE[0]}")/reuse-requirements.txt"
      sudo ln -sfn "$HOME/.local/reuse/bin/reuse" /usr/local/bin/reuse
      reuse --version | head -1
      ;;
    *) echo "no tool called $tool"; exit 1 ;;
  esac
done
