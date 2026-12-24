#!/usr/bin/env bash
# Installs from the files that release.sh made, on a test server that has nothing else of ours: no repository, no program
# that was brought by hand. What is missing in the package is missing there. About 5 minutes.
#
#   package.sh <n> <folder>     <folder> as release.sh made it, <n> is the number of the server (server.sh). It is made anew
#
# AYW_NET, AYW_STATE and AYW_CACHE as for server.sh. The server is down afterwards and keeps its disk, to be looked at.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 2 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/package.sh" >&2; exit 2; }
n=$1 from=$(cd "$2" && pwd)
dir=$(mktemp -d)
sizes='--region 1 --keep 1' # what the second Linux gets is for the installer to say
# shellcheck source=/dev/null
. "$here/checks.sh"
server() { bash "$here/server.sh" "$@"; }
leave() {
  server down "$n" --hard > /dev/null || true # ignored: what the checks said is the result, and down names what is left itself
  rm -r -- "$dir"
}
trap leave EXIT

read -r _ sum _ name < <(grep -- '-x86_64\.tar\.xz$' "$from/release.txt")
says 'the package is the one of its release.txt' "$sum" bash -c "sha256sum < '$from/$name' | cut -d' ' -f1"
mkdir "$dir/package"
tar -xJf "$from/$name" -C "$dir/package"
again() ( # the list of the programs, made once more from what came out of the package
  cd "$dir/package" && cp raise/bin/release "$dir/list" && bash raise/install/list.sh raise/bin . > /dev/null && cmp "$dir/list" raise/bin/release
)
takes 'its list of programs is right' again
takes 'it names all software of others that a program says is linked in' python3 -I "$here/notices.py" check "$dir/package" "$dir/package/THIRD-PARTY.txt"

# As much memory as in tests/rounds/next.sh, where it says why.
server up "$n" --fresh --virtax "$dir/package" --mem 8448
version=$(server ssh "$n" 'head -n 1 /var/lib/virtax/installed-server-version-worker')
if [[ $version == *+ayw.* ]]; then ok "virtax on the server is our build: $version"; else no "virtax on the server is $version"; fi

# The whole package goes there in one piece, and all that follows is called in there.
server ssh "$n" 'rm -rf package && mkdir package && tar -xJ -C package' < "$from/$name"
there() { server ssh "$n" "cd package && $1"; }
install() { there "sudo bash raise/install/install.sh $sizes --programs raise/bin 2>&1; echo \"code \$?\""; }
out=$(install)
echo "$out"
says 'it installs from the package' 'code 0' tail -1 <<< "$out"

boot=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
server ssh "$n" 'sudo systemctl reboot' > /dev/null 2>&1 || true # ignored: the connection ends with the server, and the loop looks
for _ in $(seq 180); do
  now=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id 2> /dev/null) && [ -n "$now" ] && [ "$now" != "$boot" ] && break
  sleep 1
done
takes 'virtax runs again after the restart' server wait "$n"
# Nothing else is called for it. It takes about half a minute after a start, and until then a second call would say so and end
# with 1.
for _ in $(seq 180); do
  server ssh "$n" '/usr/lib/raise/raise loaded' > /dev/null && break
  sleep 1
done
out=$(server ssh "$n" '/usr/lib/raise/raise status 2>&1; echo "code $?"')
echo "$out"
says 'the restart alone protects this server: a second Linux is ready' 'code 0' tail -1 <<< "$out"
out=$(install)
echo "$out"
says 'the memory is kept and /keep is there' 1 grep -c '^The kept areas are in force and /keep is mounted\.$' <<< "$out"
says 'and a second call ends well too' 'code 0' tail -1 <<< "$out"
finish package 9
