#!/usr/bin/env bash
set -euo pipefail
web_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$web_root/../../.local"
# Every page chat uses this lock; do not run competing npm/Vite builds.
exec flock "$web_root/../../.local/frontend-check.lock" bash -c '
  set -euo pipefail
  npm --prefix "$1" run check:foundation
  node "$1/scripts/check-i18n.mjs"
  node "$1/scripts/check-flows.mjs"
  node "$1/scripts/check-data-contracts.mjs"
  node "$1/scripts/check-node-setup.mjs"
  node "$1/scripts/check-node-metadata.mjs"
  node "$1/scripts/check-location.mjs"
  node "$1/scripts/check-resource-query.mjs"
  node "$1/scripts/check-usage.mjs"
  node "$1/scripts/check-log-policy.mjs"
  node "$1/scripts/check-live-boundary.mjs"
  node "$1/src/features/activity/activity-model.test.mjs"
  npm --prefix "$1" run build
' _ "$web_root"
