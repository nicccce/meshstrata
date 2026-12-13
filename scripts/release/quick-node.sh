#!/bin/sh
# Produce only the pinned B16 Node role. GNU tar and gzip on the build machine.
set -eu
digest=9728b088f66cd7730d512dae4e73b0c3704c6a3d933cc607cfaa8e89f379c337
verify() {
  printf '%s  %s\n' "$digest" "$1" | sha256sum -c -
}
if [ "${1:-}" = "--verify" ]; then
  verify "$2"
  exit
fi
dir=${1:-.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node}
out=${2:-bin/quickstart/meshstrata-node.tar.gz}
mkdir -p "$(dirname "$out")"
tmp=$(mktemp "$out.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
tar -C "$dir" --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@0 --mode=0644 -cf - \
  install.sh meshstrata-installer meshstrata-agent meshstrata-controller mihomo \
  meshstrata-node.service meshstrata-node.openrc manifest.json source-files.json source.tar.gz \
  README.md SHA256SUMS SHA256SUMS.sig review-key.pub | gzip -n -6 > "$tmp"
verify "$tmp"
chmod 0644 "$tmp"
mv "$tmp" "$out"
