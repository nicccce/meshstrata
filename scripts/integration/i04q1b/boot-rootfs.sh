#!/bin/bash
# This entry owns exactly one disposable cgroup; no host unit/service is managed.
set -euo pipefail
root=$(realpath "$1")
name=$2
case "$root:$name" in /root/meshstrata/.local/i04q1b/ubuntu-root:ubuntu|/root/meshstrata/.local/i04q1b/alpine-root:alpine) ;; *) exit 2 ;; esac
cg="/sys/fs/cgroup/meshstrata-q1b-$name-$$"
mkdir "$cg"
printf '%s\n' "$$" > "$cg/cgroup.procs"
# The harness records and removes this OWN empty cgroup after its namespace exits.
printf '%s\n' "$cg" > "$root/.q1b-cgroup"
exec unshare --mount --pid --fork --uts --ipc --net --cgroup --kill-child=KILL "$(dirname "$0")/init-rootfs.sh" "$root" "$name"
