#!/bin/sh
# Obtain THIS bootstrap and the key fingerprint from an approved offline channel.
# No input/credentials are consumed until every signed package file is verified.
set -eu
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
fail() { echo 'INSTALL_PACKAGE_UNTRUSTED' >&2; exit 1; }
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || fail
uninstall=
if [ "${1:-}" = uninstall ]; then uninstall=yes; shift; fi
key= fingerprint= installer_fingerprint=
want=
for arg do
    if [ "$want" = key ]; then key=$arg; want=; continue; fi
    if [ "$want" = fingerprint ]; then fingerprint=$arg; want=; continue; fi
    if [ "$want" = installer ]; then installer_fingerprint=$arg; want=; continue; fi
    case "$arg" in --trust-key) want=key ;; --trust-key-sha256) want=fingerprint ;; --installer-sha256) want=installer ;; esac
done
[ -n "$key" ] && [ -n "$fingerprint" ] && [ -z "$want" ] || fail
[ ${#fingerprint} -eq 64 ] || fail
case "$fingerprint" in *[!0-9a-f]*) fail ;; esac
[ -f "$key" ] && [ ! -L "$key" ] || fail
actual=$(sha256sum "$key") || fail
[ "${actual%% *}" = "$fingerprint" ] || fail
cd "$bundle"
[ -f SHA256SUMS ] && [ ! -L SHA256SUMS ] && [ -f SHA256SUMS.sig ] && [ ! -L SHA256SUMS.sig ] || fail
if [ -n "$installer_fingerprint" ]; then
    [ ${#installer_fingerprint} -eq 64 ] || fail
    case "$installer_fingerprint" in *[!0-9a-f]*) fail ;; esac
fi
if command -v openssl >/dev/null 2>&1; then
    openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig >/dev/null 2>&1 || fail
else
    # Minimal Alpine has sha256sum but no OpenSSL CLI. The executable must
    # instead be pinned independently BEFORE execution. Its trusted Go verifier
    # then authenticates the signature and all payloads before reading stdin.
    [ -n "$installer_fingerprint" ] || fail
fi
# Strict fixed path allowlist; no shell interpretation or manifest-controlled paths.
files='install.sh meshstrata-installer meshstrata-agent meshstrata-controller mihomo meshstrata-node.service meshstrata-node.openrc manifest.json source-files.json source.tar.gz README.md'
[ "$(wc -l < SHA256SUMS | tr -d ' ')" = 11 ] || fail
for file in $files; do
    [ -f "$file" ] && [ ! -L "$file" ] || fail
    line=$(awk -v file="$file" '$2 == file {print}' SHA256SUMS)
    hash=${line%% *}
    [ ${#hash} -eq 64 ] && [ "$line" = "$hash  $file" ] || fail
    case "$hash" in *[!0-9a-f]*) fail ;; esac
    actual=$(sha256sum "$file") || fail
    [ "$actual" = "$line" ] || fail
done
# Run an independently hashed copy from a private root/user staging directory.
stage=$(mktemp -d /tmp/meshstrata-bootstrap.XXXXXXXX) || fail
trap 'rm -rf "$stage"' EXIT HUP INT TERM
cp ./meshstrata-installer "$stage/meshstrata-installer" || fail
expected=$(awk '$2 == "meshstrata-installer" {print $1}' SHA256SUMS)
if [ -n "$installer_fingerprint" ]; then [ "$expected" = "$installer_fingerprint" ] || fail; fi
actual=$(sha256sum "$stage/meshstrata-installer") || fail
[ "${actual%% *}" = "$expected" ] || fail
chmod 0700 "$stage/meshstrata-installer"
if [ -n "$uninstall" ]; then
    "$stage/meshstrata-installer" uninstall --bundle "$bundle" "$@"
    exit
fi
"$stage/meshstrata-installer" --bundle "$bundle" "$@"
