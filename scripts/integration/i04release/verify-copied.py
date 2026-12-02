#!/usr/bin/env python3
"""Package/flag verification ONLY. Never consumes stdin or installs a service."""
import hashlib,json,os,shlex,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3];run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/i04release'
package=ROOT/'.local/i04-batch2-release/linux-amd64';out=[]
for name in ('ubuntu','alpine'):
 argv=shlex.split((run/'journey2/browser'/(name+'-command.txt')).read_text())
 prefix=['sudo','sh','./install.sh']if name=='ubuntu'else['sh','./install.sh'];assert argv[:len(prefix)]==prefix
 assert argv[-2:]==['<','/secure/node-setup.input'];args=argv[len(prefix):-2]
 assert args[args.index('--installer-sha256')+1]=='303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d'
 assert '--approve-local-policy'not in args
 # The target-host trust-key path is mapped ONLY for verification on this runner.
 # Original clipboard command/input bytes remain unchanged, are not executed here.
 args[args.index('--trust-key')+1]=str(package/'review-key.pub')
 result=subprocess.run([str(package/'meshstrata-installer'),'--bundle',str(package),'--verify-only',*args],capture_output=True,timeout=30)
 assert result.returncode==0
 receipt=json.loads(result.stdout);assert receipt['package_verified']is True
 out.append(dict(platform=name,original_command_sha256=hashlib.sha256((run/'journey2/browser'/(name+'-command.txt')).read_bytes()).hexdigest(),exact_hash_argument=True,original_command_and_input_unchanged=True,actual_frozen_installer_accepts_all_page_flag_names=True,verification_only=True,stdin_consumed=False,service_installation_attempted=False,trust_key_path_mapped_for_verify_only=True,receipt=receipt))
(run/'copied-command-arguments.json').write_text(json.dumps(out,indent=2)+'\n');print('both copied command flag sets accepted by frozen installer verify-only; signed package verified; no stdin/service mutation')
