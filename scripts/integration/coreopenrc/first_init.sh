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
python3 -B "$(dirname "$0")/first_opt.py" "$root"
hostname "openrc-diag-$name"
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
touch "$root/.cd-console.log" "$root/dev/console"
mount --bind "$root/.cd-console.log" "$root/dev/console"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
# All mutable files already live in the own retained /tmp RAM root.
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$root/sys/fs/cgroup"
printf '%s\n' "$BASHPID" > "$root/.cd-init-host-pid"
export container=meshstrata-coredeploy
if [ "$name" = ubuntu ]; then
  exec chroot "$root" /sbin/init --unit=q1b-test.target --log-target=console
else
  exec chroot "$root" /sbin/init
fi
