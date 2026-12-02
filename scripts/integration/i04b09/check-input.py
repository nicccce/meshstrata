#!/usr/bin/env python3
"""Validate a UI download with the installer's actual restricted-input/type gate.
Uses a Go overlay; never writes installer sources or installs host services.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
ROOT = Path(__file__).resolve().parents[3]
p = argparse.ArgumentParser()
p.add_argument('--input', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
os.umask(0o077)
a.output.mkdir(parents=True, mode=0o700, exist_ok=True)
overlay = a.output.resolve()/'overlay.json'
virtual = ROOT/'installer/node/b09_consume_test.go'
overlay.write_text(json.dumps({'Replace': {str(virtual): str(Path(__file__).with_name('input-consumer_test.go.in'))}}))
env = dict(os.environ, B09_INPUT_PATH=str(a.input.resolve()), GOCACHE=str(ROOT/'.local/cache/go'), GOTMPDIR=str(ROOT/'.local/cache/go-tmp'), GOMAXPROCS='2', CGO_ENABLED='0')
# Deliberately run only the real production source and the input-gate test.
# Installer/service ownership and its other tests belong to a separate chat.
sources = sorted(str(f) for f in (ROOT/'installer/node').glob('*.go') if not f.name.endswith('_test.go'))
result = subprocess.run(['go','test','-mod=readonly','-p','2','-overlay',str(overlay),*sources,str(virtual),'-run','^TestB09GeneratedInputConsumption$','-count=1'], cwd=ROOT, env=env, capture_output=True)
(a.output/'go-check.log').write_bytes(result.stdout+result.stderr)
(a.output/'result.json').write_text(json.dumps({'passed': result.returncode==0,'scope':'Actual installer readInput, setupInput, DecodeSetupJSON and Plan.Valid only; no installation or service/platform acceptance'},indent=2))
print('B09 installer input gate '+('passed' if result.returncode==0 else 'failed; see private go-check.log'))
raise SystemExit(result.returncode)
