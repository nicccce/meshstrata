#!/usr/bin/env bash
set -euo pipefail
web_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd -- "$web_root/../.." && pwd)"
dist="${1:-$repo_root/.local/b16-log-policy-ui/dist}"
[[ "$dist" = /* ]] || { printf "%s\n" "Output must be absolute." >&2; exit 2; }
dist="$(realpath -m -- "$dist")"
case "$dist" in
  "$repo_root"/.local/*|/tmp/b16-log-policy-*) ;;
  *) printf '%s\n' 'Use a new absolute .local or /tmp/b16-log-policy-* output directory.' >&2; exit 2 ;;
esac
mkdir -p "$repo_root/.local"
exec flock "$repo_root/.local/frontend-check.lock" bash -c '
  set -euo pipefail
  test ! -e "$2" || { printf "%s\n" "Output exists; select a fresh directory to preserve evidence." >&2; exit 2; }
  npm --prefix "$1" run check:foundation
  node "$1/scripts/check-i18n.mjs"
  node "$1/scripts/check-flows.mjs"
  node "$1/scripts/check-data-contracts.mjs"
  node "$1/scripts/check-usage.mjs"
  node "$1/scripts/check-log-policy.mjs"
  node "$1/scripts/check-node-metadata.mjs"
  node "$1/scripts/check-location.mjs"
  node "$1/scripts/check-resource-query.mjs"
  node "$1/scripts/check-live-boundary.mjs"
  npm --prefix "$1" run typecheck
  cd "$1"
  node node_modules/vite/bin/vite.js build --outDir "$2" --emptyOutDir true
' _ "$web_root" "$dist"
