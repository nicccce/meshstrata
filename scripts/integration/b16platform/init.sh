#!/bin/bash
set -euo pipefail
root=$1
platform=$2
case "$root" in /dev/shm/meshstrata-b16platform-*/ubuntu-root|/dev/shm/meshstrata-b16platform-*/alpine-root) ;; *) exit 2;; esac
case "$platform" in ubuntu|alpine) ;; *) exit 2;; esac
test -f "$root/.b16platform"
mount --make-rprivate /
# Clear noexec only on this private root bind. Host /dev/shm is unchanged.
mount --bind "$root" "$root"
mount -o remount,bind,exec "$root"
base="/root/meshstrata/.local/b16service/run1/$platform-root"
test "$(cat "$base/.meshstrata-b16service")" = "$platform"
for part in usr bin sbin lib lib64; do
 if [ -d "$base/$part" ] && [ ! -L "$base/$part" ]; then
  mount --bind "$base/$part" "$root/$part"
  mount -o remount,bind,ro "$root/$part"
 fi
done
hostname "b16-schema15-$platform"
ip link set lo up
mount -t proc proc "$root/proc"
mount --bind "$root/proc/sys" "$root/proc/sys"
mount -o remount,bind,ro "$root/proc/sys"
mount -t tmpfs -o mode=755,dev tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
 read -r dev major minor <<< "$spec"
 mknod -m 666 "$root/dev/$dev" c "$major" "$minor"
done
mkdir -p "$root/dev/pts"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
ln -s /proc/self/fd "$root/dev/fd"
touch "$root/.console.log" "$root/dev/console"
mount --bind "$root/.console.log" "$root/dev/console"
mount -t tmpfs -o mode=755 tmpfs "$root/run"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$root/sys/fs/cgroup"
export container=meshstrata-b16platform
if [ "$platform" = ubuntu ]; then
 exec chroot "$root" /sbin/init --unit=q1b-test.target --log-target=console
else
 exec chroot "$root" /sbin/init
fi
