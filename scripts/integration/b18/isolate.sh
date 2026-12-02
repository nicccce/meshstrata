#!/bin/bash
# Invoke only through unshare --mount --net --pid --fork --uts --ipc --kill-child.
# No host service, cgroup, sysctl, user account or network settings are modified.
set -euo pipefail
root=$(realpath "$1")
name=$2
shift 2
case "$root:$name" in /root/meshstrata/.local/b18/ubuntu-root:ubuntu|/root/meshstrata/.local/b18/alpine-root:alpine) ;; *) exit 2 ;; esac
base=/root/meshstrata/.local/b18
release=/root/meshstrata/.local/i04-batch2-release/linux-amd64
mount --make-rprivate /
mount -t proc proc /proc
mount --bind /proc/sys /proc/sys
mount -o remount,bind,ro /proc/sys
hostname "b18-$name"
ip link set lo up
mount -t proc proc "$root/proc"
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/urandom" c 1 9
mknod -m 666 "$root/dev/random" c 1 8
ln -s /proc/self/fd "$root/dev/fd"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
for path in "$base/work" "$base/bin" "$release" /root/meshstrata/.local/b18-release/linux-amd64; do
    mkdir -p "$root$path"
    mount --bind "$path" "$root$path"
done
mount -o remount,bind,ro "$root$base/bin"
mount -o remount,bind,ro "$root$release"
mount -o remount,bind,ro "$root/root/meshstrata/.local/b18-release/linux-amd64"
# Host Python runs the harness in this isolated PID/net/mount namespace; all
# product CLIs (including backup/restore) execute inside the actual distro root.
exec "$@" --platform "$name" --rootfs "$root"
