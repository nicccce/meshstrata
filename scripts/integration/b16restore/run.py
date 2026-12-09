#!/usr/bin/env python3
"""Independent public schema15 recovery CLI acceptance; never builds or signs."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from preflight import ROOT, inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--handoff', type=Path, default=ROOT / '.local/b16-recovery-ready.json')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--run', type=Path)
    parser.add_argument('--seed', type=Path, default=ROOT / '.local/b16restore/seed1')
    parser.add_argument('--legacy', type=Path, default=ROOT / '.local/b16restore/legacy1')
    parser.add_argument('--inside', action='store_true')
    args = parser.parse_args()
    if args.inside:
        from execute import execute
        return execute(args.run.resolve())
    state, inputs = inspect(args.handoff.resolve())
    print(json.dumps(state), flush=True)
    if inputs is None:
        return 3
    if args.preflight:
        return 0
    seed = json.loads((args.seed / 'seed-result.json').read_text())
    legacy = json.loads((args.legacy / 'result.json').read_text())
    assert seed['status'] == 'cold_baseline_prepared'
    assert legacy['result'] == 'pass_legacy_original_CLI'
    for role in ('controller', 'agent'):
        assert seed['proof']['roles'][role]['sha256'] == inputs['roles'][role]['sha256'], 'candidate mismatches preserved seed bytes'
    from isolate import launch
    return launch(__file__, args.run, dict(inputs=inputs, seed_index=str(args.seed.resolve()),
                                          legacy_index=str(args.legacy.resolve())))


if __name__ == '__main__':
    raise SystemExit(main())
