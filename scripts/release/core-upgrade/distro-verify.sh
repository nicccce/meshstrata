#!/bin/bash
# Product-side read-only entry smoke. No system service or user is accessed.
set -euo pipefail
platform=$1
label=${2:-$platform}
[[ "$label" =~ ^[a-z0-9-]{1,40}$ ]]
case "$platform" in ubuntu|alpine) ;; *) exit 2;; esac
base=/root/meshstrata
source_root="$base/.local/b16service/run1/$platform-root"
run="$base/.local/core-upgrade/distro-smoke/$label-root"
test ! -e "$run"
mkdir -p "$run"
chmod 755 "$run"
mount --make-rprivate /
mounts=()
cleanup() {
 for ((i=${#mounts[@]}-1;i>=0;i--)); do umount "${mounts[i]}"; done
}
trap cleanup EXIT
for part in usr bin sbin lib lib64; do
 if [ -L "$source_root/$part" ]; then
  ln -s "$(readlink "$source_root/$part")" "$run/$part"
 elif [ -d "$source_root/$part" ]; then
  mkdir "$run/$part"
  mount --bind "$source_root/$part" "$run/$part"
  mounts+=("$run/$part")
  mount -o remount,bind,ro "$run/$part"
 fi
done
mkdir -p "$run"/{tmp,proc,dev,etc,packages/rc4,packages/b16,upgrade/candidate}
cp "$source_root/etc/os-release" "$run/etc/os-release"
mount -t proc -o nosuid,nodev,noexec proc "$run/proc"
mounts+=("$run/proc")
mount -t tmpfs -o size=64m,mode=1777 tmpfs "$run/tmp"
mounts+=("$run/tmp")
mknod -m 666 "$run/dev/null" c 1 3
while IFS=$'\t' read -r source target; do
 mount --bind "$source" "$run/$target"
 mounts+=("$run/$target")
 mount -o remount,bind,ro "$run/$target"
done < <(python3 -B - <<'PY'
import json
from pathlib import Path
h=json.loads(Path('/root/meshstrata/.local/core-upgrade-handoff.json').read_text())
print(h['addon_directory']+'\tupgrade/candidate')
for v,target in [('old','packages/rc4'),('new','packages/b16')]:print(h['profiles'][v]['root']+'\t'+target)
PY
)
mapfile -t pins < <(python3 -B - <<'PY'
import json
from pathlib import Path
h=json.loads(Path('/root/meshstrata/.local/core-upgrade-handoff.json').read_text());print(h['tool_sha256']);print(h['public_key_sha256'])
PY
)
# The interpreted preparation runs outside; target executes original shell and
# the signed static entry only, with its actual original distro /usr and /lib.
chroot "$run" /bin/sh -c 'command -v python3 || :; command -v openssl || :' > "$run/../$label-dependencies.txt"
chroot "$run" /bin/sh /upgrade/candidate/upgrade.sh --tool-sha256 "${pins[0]}" verify --trust-key /upgrade/candidate/review-key.pub --trust-key-sha256 "${pins[1]}" --rc4 /packages/rc4 --b16 /packages/b16 > "$run/../$label-verify.json"
