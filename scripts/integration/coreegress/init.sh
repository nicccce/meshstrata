#!/bin/bash
set -euo pipefail
run=$1
side=$2
mount --make-rprivate /
if [ "$side" = client ]; then
 mount -t tmpfs -o size=8m,mode=755 tmpfs /dev
 for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9'; do
  read -r name major minor <<< "$spec"
  mknod -m 666 "/dev/$name" c "$major" "$minor"
 done
 mkdir -p /dev/net
 mknod -m 600 /dev/net/tun c 10 200
 ln -s /proc/self/fd /dev/fd
fi
ip link set lo up
exec python3 -B "$(dirname "$0")/hold.py" "$run" "$side"
