#!/usr/bin/env python3
"""Small navigation-only reproduction from own stopped run5 state."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('journey',Path(__file__).with_name('local.py'))
journey=importlib.util.module_from_spec(spec);spec.loader.exec_module(journey)
root=journey.ROOT;lib=journey.lib
os.umask(0o077)
output=Path(sys.argv[1]).resolve();assert output.is_relative_to(root/'.local/i04journey')
output.mkdir(mode=0o700)
previous=root/'.local/i04journey/run5'
cfg=json.loads((previous/'controller.json').read_text())
cfg['state_dir']=str(output/'controller');(output/'controller').mkdir(mode=0o700)
shutil.copy2(previous/'controller/controller.db',output/'controller/controller.db')
web,control=lib.port(),lib.port();origin=f'https://127.0.0.1:{web}'
cfg['listen_address']=f'127.0.0.1:{web}'
cfg['secure'].update(public_origin=origin,allowed_origins=[origin],control_listen_address=f'127.0.0.1:{control}',controller_url=f'https://127.0.0.1:{control}')
config=output/'controller.json';lib.write(config,cfg)
binary=root/'.local/i04journey/run1/meshstrata-controller'
process=lib.Owned([binary,'run','-config',config],output/'controller.log')
try:
 http=lib.HTTP(origin,Path(cfg['secure']['web_ca_file']));lib.wait_for(lambda:http.api('GET','/readyz'))
 index,_,_=http.raw('GET','/',authenticated=False)
 digest=hashlib.sha256(index).hexdigest()
 assert digest==json.loads((previous/'result.json').read_text())['artifact']['index_sha256']
 credentials=json.loads((previous/'browser-input.json').read_text())
 lib.write(output/'input.json',dict(root=str(root),private_root=str(output),origin=origin,username=credentials['username'],password=credentials['password'],web_cert_file=cfg['secure']['tls_cert_file']))
 env=dict(os.environ,LD_LIBRARY_PATH=str(root/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(root/'.local/browser-check/fonts.conf'))
 p=subprocess.run(['node',str(Path(__file__).with_name('navprobe.mjs')),str(output/'input.json')],capture_output=True,env=env,timeout=150)
 lib.write(output/'browser.log',p.stdout+p.stderr)
 assert p.returncode==0,'navigation probe did not complete'
 observation=json.loads((output/'nav-observation.json').read_text())
 observation.update(served_index_sha256=digest,private_evidence=str(output),binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
finally:
 process.stop()
 if 'observation' in locals():
  observation['owned_controller_stopped']=process.p.poll() is not None
  lib.write(output/'nav-observation.json',observation)
  lib.write(root/'.local/i04-batch1-nav-observation',observation)
print('sanitized navigation observations written; own Controller stopped')
