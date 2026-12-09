"""Invoke the actual recovery executable, with normal flags and private receipts."""
import json
from pathlib import Path
import subprocess
import time


class Tool:
    def __init__(self, binary, release, output, temp, controller=None):
        self.binary = binary
        self.release = release
        self.output = Path(output)
        self.temp = Path(temp)
        self.controller = controller
        self.sequence = 0
        self.calls = []

    def run(self, action, flags, expected_success=True):
        self.sequence += 1
        command = [self.binary['path'], action]
        if action != 'keygen':
            command += ['-release-dir', self.release['directory'], '-trust-key', self.release['trust_key'],
                        '-trust-key-sha256', self.release['trust_key_sha256']]
            if self.controller:
                command += ['-controller-binary', self.controller['path'], '-controller-sha256', self.controller['sha256']]
        command += list(map(str, flags))
        import os
        began = time.monotonic()
        result = subprocess.run(command, env=dict(os.environ, TMPDIR=str(self.temp)),
                                capture_output=True, timeout=120)
        assert len(result.stdout) + len(result.stderr) <= 65536
        prefix = self.output / ('cli-%03d-%s' % (self.sequence, action))
        prefix.with_suffix('.stdout').write_bytes(result.stdout)
        prefix.with_suffix('.stderr').write_bytes(result.stderr)
        self.calls.append(dict(action=action, exit_code=result.returncode, seconds=time.monotonic() - began))
        assert (result.returncode == 0) == expected_success, 'normal recovery CLI result differs at ' + action
        return json.loads(result.stdout) if expected_success else result

    def backup(self, archive, key, controller_config=None, agent_configs=()):
        flags = ['-key-file', key, '-output', archive, '-ack-services-stopped']
        if controller_config:
            flags += ['-config', controller_config]
        for path in agent_configs:
            flags += ['-agent-config', path]
        return self.run('backup', flags)

    def restore(self, archive, key, target, expected_success=True):
        assert not Path(target).exists(), 'empty-target test requires a missing target'
        return self.run('restore', ['-input', archive, '-key-file', key, '-target', target,
            '-ack-snapshot-boundary', '-ack-original-node-paths'], expected_success)
