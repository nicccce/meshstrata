#!/bin/bash
set -euo pipefail
root=$1
name=$2
mount --make-rprivate /
mount --bind "$root" "$root"
base="/root/meshstrata/.local/b16service/run1/$name-root"
test -f "$base/.meshstrata-b16service"
# Immutable distro trees only. All mutable configuration/state is private.
for part in usr bin sbin lib lib64; do
 if [ -d "$base/$part" ] && [ ! -L "$base/$part" ]; then
  mount --bind "$base/$part" "$root/$part"
  mount -o remount,bind,ro "$root/$part"
 fi
done
hostname "b17s-$name"
ip link set lo up
mount -t proc proc "$root/proc"
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
  read -r dev major minor <<< "$spec"
  mknod -m 666 "$root/dev/$dev" c "$major" "$minor"
done
mkdir -p "$root/dev/pts"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
ln -s /proc/self/fd "$root/dev/fd"
touch "$root/.b17s-console.log" "$root/dev/console"
mount --bind "$root/.b17s-console.log" "$root/dev/console"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
mount -t tmpfs -o mode=1777,size=192m tmpfs "$root/tmp"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$root/sys/fs/cgroup"
printf '%s\n' "$BASHPID" > "$root/.b17s-init-host-pid"
export container=meshstrata-b17service
if [ "$name" = ubuntu ]; then
  exec chroot "$root" /sbin/init --unit=q1b-test.target --log-target=console
else
  exec chroot "$root" /sbin/init
fi
