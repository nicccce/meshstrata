#!/bin/sh
# Pin this script and the independent public key/tool hashes through local review.
set -eu
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
fail() { echo UPGRADE_BOOTSTRAP_UNTRUSTED >&2; exit 1; }
[ "$#" -ge 3 ] || fail
[ "$1" = --tool-sha256 ] || fail
pin=$2; shift 2
case "$pin" in *[!0-9a-f]*|'') fail;; esac
[ "${#pin}" = 64 ] || fail
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
stage=$(mktemp -d /tmp/meshstrata-upgrade-bootstrap.XXXXXXXX) || fail
child=
cleanup() { rm -rf "$stage"; }
forward() {
 trap - HUP INT TERM
 if [ -n "$child" ]; then kill -s "$1" "$child" 2>/dev/null || :; wait "$child" || :; fi
 exit "$2"
}
trap cleanup EXIT
trap 'forward HUP 129' HUP
trap 'forward INT 130' INT
trap 'forward TERM 143' TERM
[ -f "$root/meshstrata-upgrade" ] && [ ! -L "$root/meshstrata-upgrade" ] || fail
cp "$root/meshstrata-upgrade" "$stage/meshstrata-upgrade" || fail
actual=$(sha256sum "$stage/meshstrata-upgrade") || fail
[ "${actual%% *}" = "$pin" ] || fail
chmod 0700 "$stage/meshstrata-upgrade"
"$stage/meshstrata-upgrade" "$@" --addon-dir "$root" --tool-sha256 "$pin" &
child=$!
set +e
wait "$child"
status=$?
set -e
child=
exit "$status"
