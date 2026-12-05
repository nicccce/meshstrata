#!/usr/bin/env python3
"""Passive local Linux CLI check; fresh own paths, no services or network ports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary', type=Path, required=True)
    p.add_argument('--run', type=Path, required=True)
    a = p.parse_args()
    binary, root = a.binary.resolve(), a.run.resolve()
    assert binary.is_file() and not root.exists()
    os.umask(0o077)
    root.mkdir(mode=0o700, parents=True)
    state = root / 'state'
    state.mkdir(mode=0o700)
    config = root / 'agent.json'
    config.write_text(json.dumps({'state_dir': str(state), 'log_level': 'warn'}))
    config.chmod(0o600)
    command = [str(binary), 'sample-resources', '-config', str(config)]
    before = sha(config)
    r = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert r.returncode == 0, r.stderr.decode()
    snapshot = json.loads(r.stdout)
    assert snapshot['contract'] == 'meshstrata.agent.resources.v1'
    assert snapshot['requested_window_ms'] == 1000 and snapshot['interval']['elapsed_ms'] >= 1000
    assert snapshot['cpu']['state'] == snapshot['memory']['state'] == snapshot['disk']['state'] == 'available'
    assert 0 <= snapshot['cpu']['usage_percent'] <= 100
    assert 0 <= snapshot['memory']['used_percent'] <= 100 and 0 <= snapshot['disk']['used_percent'] <= 100
    for interface in snapshot['network']['interfaces']:
        if interface['state'] == 'available':
            assert interface['rx_bytes_per_second'] >= 0 and interface['tx_bytes_per_second'] >= 0
    (root / 'sample.json').write_bytes(r.stdout)
    # Cancellation must go through the normal context, not a killed Go process.
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(.1)
    started = time.monotonic()
    proc.send_signal(signal.SIGTERM)
    stdout, stderr = proc.communicate(timeout=3)
    cancel_seconds = time.monotonic() - started
    (root / 'cancel.stderr').write_bytes(stderr)
    assert proc.returncode == 1 and stdout == b'' and b'"error":"CANCELLED"' in stderr, (proc.returncode, stdout, stderr)
    # The requested filesystem path cannot silently fall back to another disk.
    missing = root / 'missing.json'
    missing_path = root / 'absent-state'
    missing.write_text(json.dumps({'state_dir': str(missing_path)}))
    r = subprocess.run([str(binary), 'sample-resources', '-config', str(missing)], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert r.returncode == 0, r.stderr.decode()
    partial = json.loads(r.stdout)
    assert partial['state'] == 'partial' and partial['disk']['state'] == 'unavailable'
    assert partial['disk']['reason'] == 'disk_stat_unavailable' and partial['disk']['total_bytes'] is None
    assert not missing_path.exists() and not list(state.iterdir()) and sha(config) == before
    (root / 'partial.json').write_bytes(r.stdout)
    result = {'status': 'passed', 'binary': str(binary), 'binary_sha256': sha(binary), 'command': command,
              'sample_path': str(root / 'sample.json'), 'sample_sha256': sha(root / 'sample.json'),
              'cancel_seconds': round(cancel_seconds, 6), 'cancel_exit': proc.returncode,
              'checks': ['real Linux aggregate snapshot with actual interval and explicit scope',
                         'SIGTERM returns existing CANCELLED error, nonzero exit and no snapshot',
                         'missing state disk stays null without creating it or changing existing state'],
              'boundary': 'passive read only; no traffic generation, installed-service action or control/UI integration'}
    (root / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
