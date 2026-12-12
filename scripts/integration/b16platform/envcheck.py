#!/usr/bin/env python3
"""Check only the product-empty native managers; never consumes an old medium."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sys
import time
import traceback
sys.dont_write_bytecode=True
from environment import ROOT,Instance,boot,owned,prepare,source,stop,write

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--run',type=Path,required=True)
p.add_argument('--prepare',action='store_true')
a=p.parse_args()
if a.prepare:prepare(a.run)
index,ram=owned(a.run)
assert not (index/'environment-result.json').exists(), 'preserve earlier environment evidence'
started=time.monotonic();records={}
for platform in ('ubuntu','alpine'):
    instance=None;failure=None;proof={};phase='native_empty_manager_boot'
    before=os.statvfs('/dev/shm').f_flag
    try:
        source(platform)
        instance=boot(index,platform)
        proof['manager']=instance.cli('systemctl' if platform=='ubuntu' else 'rc-service','--version').stdout.decode().splitlines()[0]
        proof['os_release']=instance.cli('cat','/etc/os-release').stdout.decode()
        proof['private_network']=os.readlink('/proc/self/ns/net')!=os.readlink('/proc/'+str(instance.pid)+'/ns/net')
        assert proof['private_network']
        phase='private_exec_mount_and_product_absence'
        probe=instance.root/'tmp/own-exec-probe'
        probe.write_text('#!/bin/sh\nexit 0\n');probe.chmod(0o700)
        proof['private_exec_probe_exit']=instance.cli('/tmp/own-exec-probe').returncode
        probe.unlink()
        assert not any((instance.root/'opt').iterdir())
        assert all(not(instance.root/path).exists() for path in (
            'etc/meshstrata-controller','etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node'))
        proof['product_preinstalled_bytes']=0
        proof['no_product_config_state_accounts']=not any('meshstrata-' in line for line in (instance.root/'etc/passwd').read_text().splitlines())
        assert proof['no_product_config_state_accounts']
        openssl=instance.cli('sh','-c','command -v openssl',check=False)
        proof['openssl_available']=openssl.returncode==0
        if platform=='alpine':assert openssl.returncode!=0
        proof['host_RAM_mount_flags_unchanged']=os.statvfs('/dev/shm').f_flag==before
        assert proof['host_RAM_mount_flags_unchanged']
        phase='prepared_environment_pass'
    except BaseException as error:
        failure=dict(first_step=phase,type=type(error).__name__)
        (ram/(platform+'-environment-private-traceback.txt')).write_text(traceback.format_exc())
    finally:
        root=ram/(platform+'-root')
        if (root/'.cgroup').exists():
            with contextlib.suppress(Exception):proof['cleanup']=stop(index,platform)
        records[platform]=dict(result='fail' if failure else 'pass_environment_only',failure=failure,phase=phase,proof=proof)
        write(index/(platform+'-environment.json'),records[platform])
        print(json.dumps(dict(platform=platform,result=records[platform]['result'],failure=failure)),flush=True)
    if failure:break
record=dict(status='prepared_native_managers_only' if len(records)==2 and all(v['failure'] is None for v in records.values()) else 'environment_fixture_failed',
    platforms=records,seconds=time.monotonic()-started,new_media_consumed=False,new_product_installed=False,git_writes=False)
write(index/'environment-result.json',record)
write(ROOT/'.local/b16-schema15-platform-qa.json',dict(status=record['status'],private_index=str(index.relative_to(ROOT)),
    new_media_consumed=False,new_product_installed=False,signature_install_service_checks_pending=True))
raise SystemExit(0 if record['status']=='prepared_native_managers_only' else 1)
