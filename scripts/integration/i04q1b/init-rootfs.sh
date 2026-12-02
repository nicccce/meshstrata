#!/bin/bash
set -euo pipefail
root=$1
name=$2
mount --make-rprivate /
mount --bind "$root" "$root"
hostname "q1b-$name"
ip link set lo up
mount -t proc proc "$root/proc"
# Read-only proc sysctl tree prevents accidental writes to host-global knobs.
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/random" c 1 8
mknod -m 666 "$root/dev/urandom" c 1 9
mkdir -p "$root/dev/pts" "$root/run" "$root/sys"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
ln -s /proc/self/fd "$root/dev/fd"
touch "$root/.q1b-console.log" "$root/dev/console"
mount --bind "$root/.q1b-console.log" "$root/dev/console"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$root/sys/fs/cgroup"
printf '%s\n' "$BASHPID" > "$root/.q1b-init-host-pid"
export container=meshstrata-q1b
export SYSTEMD_LOG_LEVEL=debug
if [ "$name" = ubuntu ]; then
    exec chroot "$root" /sbin/init --unit=q1b-test.target --log-target=console
else
    exec chroot "$root" /sbin/init
fi
