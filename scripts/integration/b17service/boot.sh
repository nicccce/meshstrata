#!/bin/bash
# Reviewable Q1B namespace pattern, new roots/cgroups and one private network.
set -euo pipefail
root=$(realpath "$1")
name=$2
run=$(dirname "$root")
case "$run:$name" in /root/meshstrata/.local/b17service/*:ubuntu|/root/meshstrata/.local/b17service/*:alpine) ;; *) exit 2 ;; esac
test -f "$run/owner.json"
test "$(basename "$root")" = "$name-root"
test "$(cat "$root/.meshstrata-b17service")" = "$name"
cg="/sys/fs/cgroup/meshstrata-b17s-$(basename "$run")-$name-$$"
mkdir "$cg"
printf '%s\n' "$$" > "$cg/cgroup.procs"
printf '%s\n' "$cg" > "$root/.b17s-cgroup"
exec unshare --mount --pid --fork --uts --ipc --net --cgroup --kill-child=KILL "$(dirname "$0")/init.sh" "$root" "$name"
