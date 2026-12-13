import errno
import fcntl
import os
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guard


class InstallerLockTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.runtime = os.open(self.path, guard.DIR)
        self.addCleanup(os.close, self.runtime)
        self.instance = SimpleNamespace(run=self.run_guest)

    def run_guest(self, *args, **kwargs):
        if args[0] == 'stat':
            entry = (self.path / guard.LOCK).stat()
            return CompletedProcess(args, 0, f'{entry.st_dev}:{entry.st_ino}'.encode())
        if args[0] == 'flock':
            with (self.path / guard.LOCK).open('r+b') as fd:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    if exc.errno in (errno.EACCES, errno.EAGAIN):
                        return CompletedProcess(args, 99, b'')
                    raise
            return CompletedProcess(args, 0, b'')
        raise AssertionError(args)

    @unittest.skipUnless(os.geteuid() == 0, 'the B17 installer lock requires a root owner')
    def test_busy_and_exception_release(self):
        with self.assertRaisesRegex(ValueError, 'abort'):
            with guard.installer_lock(self.instance, self.runtime):
                with self.assertRaisesRegex(RuntimeError, 'B17_INSTALL_BUSY'):
                    with guard.installer_lock(self.instance, self.runtime):
                        self.fail('concurrent lock was accepted')
                raise ValueError('abort')
        with guard.installer_lock(self.instance, self.runtime):
            self.assertTrue((self.path / guard.LOCK).is_file())

    def test_dropin_exception_cleanup(self):
        units = self.path / 'systemd/system'
        units.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'abort'):
            with guard.start_restriction(self.runtime) as (path, gate):
                dropin = self.path / path.removeprefix('/run/')
                self.assertEqual(dropin.read_text(), f'[Unit]\nConditionPathExists={gate}\n')
                self.assertFalse((self.path / gate.removeprefix('/run/')).exists())
                raise ValueError('abort')
        self.assertEqual(list(units.iterdir()), [])


class ListenerTests(unittest.TestCase):
    def test_tcp6_listening_port_fails_the_offline_check(self):
        state = dict(ActiveState='inactive', SubState='dead', MainPID='0', ControlPID='0', Result='success')
        header = 'sl local_address remote_address st'
        serving = '0: 00000000000000000000000000000000:480C 00000000000000000000000000000000:0000 0A'
        with patch.object(guard, 'service', return_value=state), patch.object(
            guard, 'guest', side_effect=('', header, f'{header}\n{serving}')
        ):
            with self.assertRaisesRegex(RuntimeError, 'listeners remained open'):
                guard.verify_offline(object())


if __name__ == '__main__':
    unittest.main()
