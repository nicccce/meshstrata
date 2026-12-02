#!/bin/sh
# Obtain this small bootstrap and verifier SHA through an approved offline channel.
set -eu
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
fail() { echo RC_BOOTSTRAP_UNTRUSTED >&2; exit 1; }
[ "$#" -ge 7 ] || fail
[ "$1" = --trust-key ] || fail
key=$2; shift 2
[ "$1" = --trust-key-sha256 ] || fail
pin=$2; shift 2
[ "$1" = --verifier-sha256 ] || fail
verifier=$2; shift 2
case "$verifier" in *[!0-9a-f]*|'') fail;; esac
[ "${#verifier}" = 64 ] || fail
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || fail
[ -f "$root/meshstrata-rc" ] && [ ! -L "$root/meshstrata-rc" ] || fail
actual=$(sha256sum "$root/meshstrata-rc") || fail
[ "${actual%% *}" = "$verifier" ] || fail
stage=$(mktemp -d /tmp/meshstrata-rc-bootstrap.XXXXXXXX) || fail
child=
cleanup() { rm -rf "$stage"; }
forward() {
    trap - HUP INT TERM
    if [ -n "$child" ]; then
        kill -s "$1" "$child" 2>/dev/null || :
        wait "$child" || :
    fi
    exit "$2"
}
trap cleanup EXIT
trap 'forward HUP 129' HUP
trap 'forward INT 130' INT
trap 'forward TERM 143' TERM
cp "$root/meshstrata-rc" "$stage/meshstrata-rc" || fail
actual=$(sha256sum "$stage/meshstrata-rc") || fail
[ "${actual%% *}" = "$verifier" ] || fail
chmod 0700 "$stage/meshstrata-rc"
# Preserve restricted stdin when waiting on a child, including Alpine ash.
exec 3<&0
"$stage/meshstrata-rc" -root "$root" -trust-key "$key" -trust-key-sha256 "$pin" "$@" <&3 3<&- &
child=$!
exec 3<&-
set +e
wait "$child"
status=$?
set -e
child=
exit "$status"
