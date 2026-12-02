#!/bin/sh
# Independently approve this bootstrap and the service-tool/public-key SHA values.
set -eu
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
fail() { echo B17_BOOTSTRAP_UNTRUSTED >&2; exit 1; }
[ "$#" -ge 7 ] || fail
[ "$1" = --trust-key ] || fail
key=$2; shift 2
[ "$1" = --trust-key-sha256 ] || fail
pin=$2; shift 2
[ "$1" = --service-tool-sha256 ] || fail
expected=$2; shift 2
case "$pin$expected" in *[!0-9a-f]*|'') fail;; esac
[ "${#pin}" = 64 ] && [ "${#expected}" = 64 ] || fail
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || fail
[ -f "$key" ] && [ ! -L "$key" ] || fail
actual=$(sha256sum "$key") || fail
[ "${actual%% *}" = "$pin" ] || fail
[ -f "$root/meshstrata-service" ] && [ ! -L "$root/meshstrata-service" ] || fail
actual=$(sha256sum "$root/meshstrata-service") || fail
[ "${actual%% *}" = "$expected" ] || fail
action=$1; shift
for arg do
 case "$arg" in --addon-dir|--addon-dir=*|--addon-trust-key|--addon-trust-key=*|--addon-trust-key-sha256|--addon-trust-key-sha256=*|-addon-dir|-addon-dir=*|-addon-trust-key|-addon-trust-key=*|-addon-trust-key-sha256|-addon-trust-key-sha256=*) fail;; esac
done
stage=$(mktemp -d /tmp/meshstrata-b17.XXXXXXXX) || fail
child=
cleanup() { rm -rf "$stage"; }
forward() { trap - HUP INT TERM; if [ -n "$child" ]; then kill -s "$1" "$child" 2>/dev/null || :; wait "$child" || :; fi; exit "$2"; }
trap cleanup EXIT
trap 'forward HUP 129' HUP
trap 'forward INT 130' INT
trap 'forward TERM 143' TERM
cp "$root/meshstrata-service" "$stage/service" || fail
actual=$(sha256sum "$stage/service") || fail
[ "${actual%% *}" = "$expected" ] || fail
chmod 0700 "$stage/service"
exec 3<&0
"$stage/service" "$action" --addon-dir "$root" --addon-trust-key "$key" --addon-trust-key-sha256 "$pin" "$@" <&3 3<&- &
child=$!
exec 3<&-
set +e
wait "$child"
status=$?
set -e
child=
exit "$status"
