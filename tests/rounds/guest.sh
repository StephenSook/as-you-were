#!/bin/sh
set -eu
umask 077
# Keep the value in this shell. Only the digest and a session verifier leave it.
unset value
value=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
test "${#value}" = 64
ram=$(mktemp /dev/shm/witness.XXXXXXXX)
trap 'rm -f "$ram"' EXIT
head -c 32 /dev/urandom > "$ram"
test "$(wc -c < "$ram")" -eq 32

digest() { sha256sum | cut -d ' ' -f 1; }
while read -r session word challenge; do
    shell_hash=$(printf '%s' "$value" | digest)
    ram_hash=$(digest < "$ram")
    verifier=$({ printf '%s' "$session" "$word" "$value"; cat "$ram"; } | digest)
    response=$(printf '%s' "$verifier" "$challenge" | digest)
    printf '%s %s %s %s\n' "$shell_hash" "$ram_hash" "$verifier" "$response"
done
