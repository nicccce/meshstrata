#!/bin/bash
# Own fresh roots only; no host services/cgroups/sysctl changes.
set -euo pipefail
root=$(realpath "$1")
platform=$2
shift 2
case "$root:$platform" in /root/meshstrata/.local/b16rc/ubuntu-root:ubuntu|/root/meshstrata/.local/b16rc/alpine-root:alpine) ;; *) exit 2;; esac
base=/root/meshstrata/.local/b16rc
mount --make-rprivate /
mount -t proc proc /proc
mount --bind /proc/sys /proc/sys
mount -o remount,bind,ro /proc/sys
hostname "b16rc-$platform"
ip link set lo up
mount -t proc proc "$root/proc"
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
for device in null:3 zero:5 random:8 urandom:9; do mknod -m 666 "$root/dev/${device%:*}" c 1 "${device#*:}"; done
ln -s /proc/self/fd "$root/dev/fd"
for path in "$base/work" /root/meshstrata/.local/b16rc-delivery /root/meshstrata/.local/localrc-delivery/meshstrata-local-rc4; do
 mkdir -p "$root$path"
 mount --bind "$path" "$root$path"
done
mount -o remount,bind,ro "$root/root/meshstrata/.local/b16rc-delivery"
mount -o remount,bind,ro "$root/root/meshstrata/.local/localrc-delivery/meshstrata-local-rc4"
exec "$@" --platform "$platform" --rootfs "$root"
