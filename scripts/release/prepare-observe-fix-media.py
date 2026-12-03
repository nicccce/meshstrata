#!/usr/bin/env python3
"""Prepare only the reviewed BUSY fix profile; old profile entry stays separate."""
import importlib.util
import json
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('offline_media', ROOT / 'scripts/release/prepare-offline-media.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
pins = json.loads((ROOT / 'scripts/release/offline-media/observe-fix/profile.json').read_text())
module.PROFILE = 'b16-egress-observe-fix-v1'
module.INPUTS = [(n, pins[n]['directory'], pins[n]['archive_sha256']) for n in ['b16_archive', 'controller_archive', 'service_archive']]
module.ENTRY = ROOT / 'scripts/release/offline-media/observe-fix/media.sh'
module.GUIDE = ROOT / 'documents/deployment/OFFLINE-MEDIA-OBSERVE-FIX.md'

if __name__ == '__main__':
    try:
        if pins['profile'] != module.PROFILE or module.sha(module.ENTRY) != pins['entry_sha256']:
            raise module.Refused('PROFILE_SOURCE_MISMATCH')
        module.main()
    except (module.Refused, OSError, tarfile.TarError) as e:
        print(str(e) if isinstance(e, module.Refused) else 'OFFLINE_MEDIA_IO_FAILURE', file=sys.stderr)
        raise SystemExit(1)
