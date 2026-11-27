#!/usr/bin/env bash
# Static double CLI + embedded frontend, always from one final committed archive.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../../.."
root="$PWD"
commit=$(git rev-parse HEAD)
out="$root/.local/stage4-artifacts/$commit"
if [[ -e "$out" ]]; then
  printf '%s\n' 'Final artifact directory already exists.' >&2
  exit 1
fi
mkdir -p "$root/.local/i04q1a" "$root/.local/stage4-artifacts" "$root/.local/cache/go-tmp"
exec 9>"$root/.local/cache/backend-check.lock"
flock 9
exec 8>"$root/.local/frontend-check.lock"
flock 8
work=$(mktemp -d "$root/.local/i04q1a/build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
git archive "$commit" | tar -x -C "$work"
ln -s "$root/controller/web/node_modules" "$work/controller/web/node_modules"
export CGO_ENABLED=0 GOMAXPROCS=1 GOOS=linux GOARCH=amd64 GOAMD64=v1
export GOCACHE="$root/.local/cache/go" GOTMPDIR="$root/.local/cache/go-tmp"
export npm_config_cache="$root/.local/cache/npm" PYTHONDONTWRITEBYTECODE=1
version="i04q1a-$commit"
make -C "$work" -o controller/web/node_modules/.meshstrata-installed build GO_PARALLEL=1 COMMIT="$commit" VERSION="$version"
stage="$work/artifacts"
mkdir -m 0700 "$stage"
install -m 0700 "$work/bin/meshstrata-controller" "$work/bin/meshstrata-agent" "$stage/"
"$stage/meshstrata-controller" version > "$stage/controller-version.json"
"$stage/meshstrata-agent" version > "$stage/agent-version.json"
for binary in "$stage/meshstrata-controller" "$stage/meshstrata-agent"; do
  if readelf -l "$binary" | rg -q INTERP; then
    printf '%s\n' 'Unexpected dynamic ELF interpreter.' >&2
    exit 1
  fi
done
python3 - "$work" "$stage" "$commit" "$version" <<'PY'
import datetime,hashlib,json,sys
from pathlib import Path
work,stage,commit,version=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4]
for component in ('controller','agent'):
    info=json.loads((stage/(component+'-version.json')).read_text())
    assert info['component']==component and info['commit']==commit and info['version']==version
    assert info['build_time'] not in ('','unknown')
web=work/'controller/internal/webui/dist'
frontend={str(p.relative_to(web)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(web.rglob('*')) if p.is_file()}
(stage/'embedded-frontend.json').write_text(json.dumps(frontend,indent=2)+'\n')
manifest=dict(commit=commit,version=version,platform='linux/amd64',goamd64='v1',cgo_enabled=False,frontend='embedded in Controller; default demo; live pages gated',built_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(stage.iterdir()) if p.is_file()})
(stage/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
PY
(cd "$stage" && sha256sum meshstrata-controller meshstrata-agent controller-version.json agent-version.json embedded-frontend.json manifest.json > SHA256SUMS && sha256sum -c SHA256SUMS)
mv "$stage" "$out"
printf '%s\n' "$out"
