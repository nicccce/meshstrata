#!/bin/bash
set -euo pipefail
root=$(realpath "$1")
run=$(realpath "$2")
case_name=$3
platform=$4
case "$run" in /root/meshstrata/.local/coredeploy/*) ;; *) exit 2;; esac
[[ "$case_name" =~ ^[a-z0-9_-]{1,36}$ ]]
case "$platform" in ubuntu|alpine) ;; *) exit 2;; esac
ram=$(cat "$run/ram-base")
case "$ram" in /tmp/meshstrata-coredeploy-*) ;; *) exit 2;; esac
test "$root" = "$ram/$case_name-root"
test -f "$root/.meshstrata-coredeploy"
test -f "$run/cases/$case_name.json"
cg="/sys/fs/cgroup/meshstrata-cd-$(basename "$run")-$case_name-$$"
mkdir "$cg"
printf '%s\n' "$$" > "$cg/cgroup.procs"
printf '%s\n' "$cg" > "$root/.cd-cgroup"
exec unshare --mount --pid --fork --uts --ipc --net --cgroup --kill-child=KILL "$(dirname "$0")/first_init.sh" "$root" "$platform"
