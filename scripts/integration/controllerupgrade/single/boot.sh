#!/bin/bash
set -euo pipefail
root=$1
case "$root" in /tmp/meshstrata-cu-single-*/ubuntu-root) ;; *) exit 2;; esac
test -f "$root/.cu-single"
test "$(readlink /proc/self/ns/net)" != "$2"
hostname cu-single-ubuntu
ip link set lo up
mount -t proc proc "$root/proc"
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t tmpfs -o mode=755,dev tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
    read -r dev major minor <<< "$spec"
    mknod -m 666 "$root/dev/$dev" c "$major" "$minor"
done
mkdir "$root/dev/pts"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
ln -s /proc/self/fd "$root/dev/fd"
touch "$root/.console.log" "$root/dev/console"
mount --bind "$root/.console.log" "$root/dev/console"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$root/sys/fs/cgroup"
export container=meshstrata-cu-single
cd "$root"
mkdir .old-root
pivot_root . .old-root
umount -l /.old-root
rmdir /.old-root
exec /sbin/init --unit=cu-single.target --log-target=console
