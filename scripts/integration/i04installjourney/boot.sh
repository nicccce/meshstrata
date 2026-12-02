#!/bin/bash
# Reviewable Q1B namespace pattern, new roots/cgroups and one private network.
set -euo pipefail
root=$(realpath "$1")
name=$2
run=$(dirname "$root")
case "$run:$name" in /root/meshstrata/.local/i04installjourney/*:ubuntu|/root/meshstrata/.local/i04installjourney/*:alpine) ;; *) exit 2 ;; esac
test -f "$run/owner.json"
test "$(basename "$root")" = "$name-root"
test "$(cat "$root/.meshstrata-installjourney")" = "$name"
cg="/sys/fs/cgroup/meshstrata-ij-$(basename "$run")-$name-$$"
mkdir "$cg"
printf '%s\n' "$$" > "$cg/cgroup.procs"
printf '%s\n' "$cg" > "$root/.ij-cgroup"
if [ "$name" = ubuntu ]; then
  exec unshare --mount --pid --fork --uts --ipc --net --cgroup --kill-child=KILL "$(dirname "$0")/init.sh" "$root" "$name"
else
  test "${3:-0}" -gt 1
  test "$(readlink -f "/proc/$3/root")" = "$run/ubuntu-root"
  exec nsenter --target "$3" --net unshare --mount --pid --fork --uts --ipc --cgroup --kill-child=KILL "$(dirname "$0")/init.sh" "$root" "$name"
fi
