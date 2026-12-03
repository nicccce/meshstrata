#!/bin/sh
# Approve this file's SHA256 independently before use. No online downloads.
set -eu
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
fail() { echo OFFLINE_MEDIA_UNTRUSTED >&2; exit 1; }
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || fail
base="$root/releases/meshstrata-b16-local-rc1"
delta="$root/releases/controller-observe-fix-v1"
addon="$root/releases/egress-service-observe-fix-v1"
check() {
    [ -f "$1" ] && [ ! -L "$1" ] || fail
    actual=$(sha256sum "$1") || fail
    [ "${actual%% *}" = "$2" ] || fail
}
base_rc() {
    sh "$base/rc.sh" --trust-key "$base/review-key.pub" \
      --trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678 \
      --verifier-sha256 01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2 "$@"
}
service_rc() {
    sh "$addon/controller-service.sh" --trust-key "$addon/review-key.pub" \
      --trust-key-sha256 f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14 \
      --service-tool-sha256 3fc27ae240f273ef6bffc616b28c4b62832f12818a515ad0e9d943783bda1a42 "$@" \
      --product-dir "$base/roles/node" --product-trust-key "$base/review-key.pub" \
      --product-trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678 \
      --controller-delta-dir "$delta" --controller-delta-trust-key "$delta/review-key.pub" \
      --controller-delta-trust-key-sha256 d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781 \
      --recovery-dir "$base/roles/recovery" --recovery-trust-key "$base/review-key.pub" \
      --recovery-trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678
}
verify() {
    (cd "$root" && sha256sum -c SHA256SUMS >/dev/null) || fail
    check "$base/rc.sh" d46d52d449ec2036b2a97fcf8cf66f81cb20f63a66820617b75319c426b98efc
    check "$base/meshstrata-rc" 01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2
    check "$addon/controller-service.sh" 9e507c13a1ac9f7dce3d76943611e0f1b65f2c71fe4ccbbf680b832d81efd543
    check "$addon/meshstrata-service" 3fc27ae240f273ef6bffc616b28c4b62832f12818a515ad0e9d943783bda1a42
    check "$delta/meshstrata-controller" 76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869
    base_rc verify </dev/null
    service_rc verify </dev/null
}
action=${1:-verify}
[ "$#" -eq 0 ] || shift
case "$action" in
    verify)
        [ "$#" -eq 0 ] || fail
        verify
        echo 'OFFLINE_MEDIA_VERIFIED profile=b16-egress-observe-fix-v1'
        ;;
    svc)
        [ "$#" -gt 0 ] || fail
        verify
        service_rc "$@"
        ;;
    node)
        verify
        base_rc installer "$@"
        ;;
    *) echo 'usage: sh media.sh verify | svc ACTION [flags] | node [installer flags]' >&2; exit 2;;
esac
