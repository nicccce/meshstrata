#!/bin/bash
# Only run by this acceptance harness. All mounts and PIDs are private.
set -euo pipefail
root=$(realpath "$1")
shift
case "$root" in /root/meshstrata/.local/i04q1b/*-root) ;; *) exit 2 ;; esac
mount --make-rprivate /
mount -t proc proc "$root/proc"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/random" c 1 8
mknod -m 666 "$root/dev/urandom" c 1 9
mkdir -p "$root/dev/pts" "$root/run" "$root/sys"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
ln -s /proc/self/fd "$root/dev/fd"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
mount --rbind /sys "$root/sys"
mount --make-rslave "$root/sys"
mount -o remount,bind,ro "$root/sys"
exec chroot "$root" "$@"
