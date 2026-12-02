#!/bin/bash
set -euo pipefail
run=$(realpath "$1")
side=$2
case "$run" in /root/meshstrata/.local/coreegress/*) ;; *) exit 2;; esac
case "$side" in client|server) ;; *) exit 2;; esac
test -f "$run/owner.json"
cg="/sys/fs/cgroup/meshstrata-egress-$(basename "$run")-$side-$$"
mkdir "$cg"
printf '%s\n' "$$" > "$cg/cgroup.procs"
printf '%s\n' "$cg" > "$run/$side-cgroup"
exec unshare --mount --net --pid --fork --mount-proc --kill-child=KILL "$(dirname "$0")/init.sh" "$run" "$side"
