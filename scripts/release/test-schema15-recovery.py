#!/usr/bin/env python3
"""Targeted publication regression using read-only frozen role fixtures; no Go build.
Run with --fixture-root and --scratch on the same private filesystem. New fixture
signatures use a disposable development key, never an accepted package's key.
"""
import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load('schema15_release', ROOT / 'scripts/release/package-schema15-recovery.py')
signer = load('schema15_signer', ROOT / 'scripts/release/package-b16-rc.py')


class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='publication-regression-', dir=ARGS.scratch)
        cls.work = Path(cls.temporary.name)
        private = cls.work / 'private'
        private.mkdir(mode=0o700)
        cls.key = private / 'test.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', str(cls.key)], check=True, capture_output=True)
        cls.key.chmod(0o600)
        cls.node, cls.tool = cls.work / 'node', cls.work / 'tool'
        for source, target in [(ARGS.fixture_root / 'release15', cls.node),
                               (ARGS.fixture_root / 'recovery15-release', cls.tool)]:
            target.mkdir()
            names = [line.split('  ', 1)[1] for line in (source / 'SHA256SUMS').read_text().splitlines()]
            for name in names:
                if name == 'manifest.json':
                    shutil.copyfile(source / name, target / name)
                else:
                    # Read-only large inputs only: no write/chmod to these links.
                    os.link(source / name, target / name)
            signer.sign(target, names, cls.key)
        cls.pub = cls.node / 'review-key.pub'
        cls.provenance = json.loads((ARGS.fixture_root / 'PROFILE.json').read_text())['provenance']
        roles, seed = release.load_seed(release.SEED_INDEX)
        cls.provenance.update(role_bytes=roles, seed_index=seed)
        cls.before = {str(p): release.sha(p) for p in [ROOT / '.local/b16-recovery-ready.json',
            ARGS.fixture_root / 'release15/SHA256SUMS', ARGS.fixture_root / 'recovery15-release/SHA256SUMS']}

    @classmethod
    def tearDownClass(cls):
        for path, digest in cls.before.items():
            assert release.sha(path) == digest, 'accepted input changed'
        cls.temporary.cleanup()

    def publish(self, name, provenance=None, handoff=None):
        work = self.work / name
        work.mkdir()
        command = [str(self.node / 'meshstrata-installer'), '--bundle', str(self.node),
                   '--trust-key', str(self.pub), '--trust-key-sha256', release.sha(self.pub),
                   '--installer-sha256', release.OLD_INSTALLER, '--verify-only']
        (work / 'node-native-verify.json').write_bytes(release.run(command))
        return work, release.publish_delivery(work, self.node, self.tool, self.key, self.pub,
            provenance or self.provenance, command, handoff or work / 'HANDOFF.json')

    def test_immutable_seed_remains_readable_after_QA_summary_replacement(self):
        roles, seed = release.load_seed(release.SEED_INDEX)
        self.assertEqual(seed['sha256'], release.SEED_SHA256)
        self.assertEqual(roles['agent']['sha256'], self.provenance['role_bytes']['agent']['sha256'])
        summary = self.work / 'mutable-QA-summary.json'
        summary.write_text('{"status":"passed_independent_schema15_and_legacy12_CLI"}\n')
        with self.assertRaisesRegex(AssertionError, 'immutable cold seed'):
            release.load_seed(summary)

    def test_default_handoff_is_local_and_explicit_output_is_supported(self):
        args = release.parse_arguments(['--work', str(self.work)])
        self.assertIsNone(args.handoff)
        self.assertEqual(args.seed_index, release.SEED_INDEX)
        exported = self.work / 'separate-ready.json'
        work, handoff = self.publish('positive', handoff=exported)
        self.assertEqual(json.loads(exported.read_text()), json.loads((work / 'HANDOFF.json').read_text()))
        preflight = load('schema15_independent_preflight', ROOT / 'scripts/integration/b16restore/preflight.py')
        state, inputs = preflight.inspect(exported)
        self.assertEqual(state['status'], 'verified_recovery_QA_inputs')
        self.assertIsNotNone(inputs)
        profile = json.loads(Path(handoff['profile']['path']).read_text())
        self.assertEqual(profile['roles']['recovery']['sha256'], release.sha(self.tool / 'meshstrata-recovery'))
        self.assertEqual(profile['recovery_index_sha256'], release.sha(self.tool / 'SHA256SUMS'))
        indexed = (Path(handoff['profile']['path']).parent / 'SHA256SUMS').read_text()
        self.assertIn('  public-role-fingerprints.json\n', indexed)
        self.assertIn('  recovery.md\n', indexed)
        with self.assertRaises(AssertionError):
            release.publish_delivery(work, self.node, self.tool, self.key, self.pub,
                self.provenance, [], exported)

    def test_default_handoff_passes_independent_preflight(self):
        work, handoff = self.publish('default-output')
        preflight = load('schema15_default_preflight', ROOT / 'scripts/integration/b16restore/preflight.py')
        state, inputs = preflight.inspect(work / 'HANDOFF.json')
        self.assertEqual(state['status'], 'verified_recovery_QA_inputs')
        self.assertEqual(inputs['roles']['recovery'], handoff['roles']['recovery'])

    def test_atomic_handoff_refuses_existing_file_and_symlink(self):
        target = self.work / 'accepted-ready.json'
        target.write_bytes(b'accepted bytes\n')
        with self.assertRaises(FileExistsError):
            release.write_handoff(target, {'status': 'ready'})
        link = self.work / 'accepted-ready-link.json'
        link.symlink_to(target)
        with self.assertRaises(FileExistsError):
            release.write_handoff(link, {'status': 'ready'})
        self.assertEqual(target.read_bytes(), b'accepted bytes\n')

    def test_mismatched_role_is_refused_without_ready(self):
        provenance = copy.deepcopy(self.provenance)
        provenance['role_bytes']['agent']['sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            self.publish('wrong-role', provenance)
        self.assertFalse((self.work / 'wrong-role/HANDOFF.json').exists())
        self.assertFalse((self.work / 'wrong-role/final-profile').exists())

    def test_signed_recovery_for_another_node_is_refused(self):
        manifest = self.tool / 'manifest.json'
        original = manifest.read_bytes()
        names = [line.split('  ', 1)[1] for line in (self.tool / 'SHA256SUMS').read_text().splitlines()]
        try:
            wrong = json.loads(original)
            wrong['tested_input_release_sha256'] = '0' * 64
            release.write(manifest, wrong)
            signer.sign(self.tool, names, self.key)
            with self.assertRaisesRegex(AssertionError, 'another Node profile'):
                self.publish('wrong-profile')
            self.assertFalse((self.work / 'wrong-profile/final-profile').exists())
            self.assertFalse((self.work / 'wrong-profile/HANDOFF.json').exists())
        finally:
            manifest.write_bytes(original)
            signer.sign(self.tool, names, self.key)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture-root', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True)
    ARGS, remaining = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *remaining])
