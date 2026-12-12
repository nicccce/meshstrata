#!/usr/bin/env python3
"""Read-only Controller upgrade assessment against retained private installations.

Run under a private mount namespace. No service lifecycle, backup, restore,
installation, database write or upgrade command is executed.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True
if not __debug__:
    raise RuntimeError('Read-only acceptance requires Python assertions')
ROOT = Path(__file__).resolve().parents[3]
ENTRY = ROOT/'scripts/release/controller-upgrade-preflight/main.py'
SOURCE = ROOT/'.local/offline-media/linux-amd64-observe-fix-v1'
TARGET = Path('/tmp/b16-log-policy-schema15-media/media')
SELECTED = ('etc/passwd','etc/group','etc/shadow','etc/gshadow','etc/meshstrata-controller',
    'etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node',
    'opt/meshstrata-controller','opt/meshstrata-node','etc/systemd/system',
    'etc/init.d','etc/runlevels','etc/conf.d','etc/default')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')
    path.chmod(0o600)


def snapshot(root):
    rows={}
    def visit(path):
        name=str(path.relative_to(root))
        try:meta=path.lstat()
        except FileNotFoundError:rows[name]=None;return
        item=dict(mode=meta.st_mode,uid=meta.st_uid,gid=meta.st_gid,inode=meta.st_ino,
            device=meta.st_dev,links=meta.st_nlink,size=meta.st_size,
            mtime_ns=meta.st_mtime_ns,ctime_ns=meta.st_ctime_ns)
        if stat.S_ISLNK(meta.st_mode):item['link']=str(path.readlink())
        elif stat.S_ISREG(meta.st_mode):item['sha256']=sha(path)
        elif stat.S_ISDIR(meta.st_mode):
            for child in sorted(path.iterdir()):visit(child)
        else:raise AssertionError('unexpected owned artifact type')
        rows[name]=item
    for part in SELECTED:visit(root/part)
    return rows


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def command(*args):
    return subprocess.run(list(map(str,args)),capture_output=True,check=True,timeout=20)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    args=parser.parse_args()
    index=args.run.resolve()
    assert index.parent==ROOT/'.local/controllerupgrade' and not index.exists()
    assert os.geteuid()==0
    assert os.readlink('/proc/self/ns/mnt')!=os.readlink('/proc/1/ns/mnt'),'private mount namespace required'
    os.umask(0o077)
    index.mkdir(mode=0o700)
    out=Path(tempfile.mkdtemp(prefix='meshstrata-controllerupgrade-',dir='/tmp'))
    write(index/'owner.json',dict(purpose='independent read-only Controller upgrade QA',private_output=str(out)))
    (out/'owner.json').write_bytes((index/'owner.json').read_bytes())
    original=json.loads((ROOT/'.local/coredeploy/run1/owner.json').read_text())
    ram=Path(original['ram_base'])
    assert (ram/'owner.json').read_bytes()==(ROOT/'.local/coredeploy/run1/owner.json').read_bytes()
    old_cases={'ubuntu':'ubuntu-media-firstub3','alpine':'alpine-media-firstd4a'}
    roots={platform:ram/(name+'-root') for platform,name in old_cases.items()}
    modern=json.loads((ROOT/'.local/b16platform/prepare1/owner.json').read_text())
    new_ram=Path(modern['ram'])
    assert (new_ram/'owner.json').read_bytes()==(ROOT/'.local/b16platform/prepare1/owner.json').read_bytes()
    roots['new_ubuntu']=new_ram/'ubuntu-root'
    for platform,root in roots.items():
        marker='.cgroup' if platform=='new_ubuntu' else '.cd-cgroup'
        assert not Path((root/marker).read_text().strip()).exists(),'retained instance must remain stopped'
    pinned={path.name:sha(path) for path in (ENTRY,ENTRY.with_name('profiles.json'))}
    before={name:snapshot(root) for name,root in roots.items()}
    write(out/'before.json',before)
    mounts=[];cases=[];failure=None;started=time.monotonic()
    sentinel='private-value-'+secrets.token_hex(24)
    def readonly(source,destination):
        destination.mkdir(mode=0o755)
        command('mount','--bind',source,destination)
        mounts.append(destination)
        command('mount','-o','remount,bind,ro',destination)
    def view(name,platform):
        destination=out/(name+'-view')
        readonly(roots[name],destination)
        base=ROOT/'.local/b16service/run1'/(platform+'-root')
        command('mount','--bind',base/'usr',destination/'usr')
        mounts.append(destination/'usr')
        command('mount','-o','remount,bind,ro',destination/'usr')
        return destination
    def run(label,flags,required):
        assert pinned=={p.name:sha(p) for p in (ENTRY,ENTRY.with_name('profiles.json'))},'entry changed during QA'
        begin=time.monotonic()
        argv=['python3','-B',str(ENTRY),'--source-media',str(SOURCE),'--target-media',str(TARGET),*map(str,flags)]
        result=subprocess.run(argv,capture_output=True,timeout=90,env=dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LANG='C'))
        assert len(result.stdout)+len(result.stderr)<128<<10
        (out/(label+'.stdout')).write_bytes(result.stdout)
        (out/(label+'.stderr')).write_bytes(result.stderr)
        value=json.loads(result.stdout)
        codes=[row['code'] for row in value['blockers']]
        row=dict(case=label,exit=result.returncode,seconds=round(time.monotonic()-begin,6),
            status=value['status'],upgrade_allowed=value['upgrade_allowed'],read_only=value['read_only'],
            writes_performed=value['writes_performed'],checks=value['checks'],blockers=codes,
            database_inspected='database' in value,runtime_observed=value.get('runtime',{}).get('verified',False))
        cases.append(row)
        write(out/'cases.json',cases)
        print(json.dumps(row),flush=True)
        assert result.returncode==3 and value['upgrade_allowed'] is False
        assert value['writes_performed'] is False and value['read_only'] is True
        assert set(required).issubset(codes),'first refusal differs from expected semantic boundary'
        assert sentinel.encode() not in result.stdout+result.stderr
        return value
    try:
        packages=run('fixed_signed_pair',['--packages-only'],['CU_UPGRADE_TRANSACTION_MISSING',
            'CU_SCHEMA_ROLLBACK_UNSUPPORTED','CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED','CU_INSTALLATION_NOT_INSPECTED'])
        for platform in ('ubuntu','alpine'):
            run(platform+'_actual_both_refused',['--root',view(platform,platform)],['CU_BOTH_ROLE_UNSUPPORTED'])
        run('new_installation_wrong_source_profile',['--root',view('new_ubuntu','ubuntu')],['CU_FOREIGN_INSTALL_INTENT'])
        empty=out/'unknown-root';(empty/'etc').mkdir(parents=True,mode=0o755)
        (empty/'etc/os-release').write_text('ID=ubuntu\nPRETTY_NAME="'+sentinel+'"\n')
        run('unknown_installation_refused',['--root',empty],['CU_SOURCE_NOT_MANAGED'])
        run('target_used_as_source_refused',['--source-media',TARGET,'--packages-only'],['CU_MEDIA_PIN_MISMATCH'])
        assert pinned=={p.name:sha(p) for p in (ENTRY,ENTRY.with_name('profiles.json'))}
    except BaseException as error:
        failure=dict(type=type(error).__name__,step=cases[-1]['case'] if cases else 'prepare')
        (out/'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        for path in reversed(mounts):command('umount',path)
        after={name:snapshot(root) for name,root in roots.items()}
        write(out/'after.json',after)
        unchanged=before==after
        if not unchanged:failure=dict(type='ArtifactMutation',step='post_run_snapshot')
        private_values={sentinel.encode()}
        for root in roots.values():
            keys=root/'etc/meshstrata-controller/keys'
            for p in keys.iterdir():
                if p.is_file() and (p.suffix=='.key' or 'private' in p.name):
                    raw=p.read_bytes();private_values.add(raw)
                    private_values.update(row for row in raw.splitlines() if len(row)>24 and not row.startswith(b'-----'))
        for p in out.glob('*.stdout'):
            raw=p.read_bytes()+p.with_suffix('.stderr').read_bytes()
            for secret in private_values:
                if len(secret)>12:
                    assert secret not in raw and base64.b64encode(secret) not in raw
                    assert secret.hex().encode() not in raw
        record=dict(status='partial_actual_refusals_pass_no_controller_only_target' if not failure else 'first_breakpoint',
            failure=failure,entry_sha256=pinned,cases=cases,seconds=round(time.monotonic()-started,6),
            original_artifacts_unchanged=unchanged,snapshot_digest_before=digest(before),snapshot_digest_after=digest(after),
            snapshot_semantics='contents, mode, owner, inode, links, mtime and ctime; access time deliberately excluded',
            snapshot_entries={name:len(rows) for name,rows in before.items()},
            native_managers_started=False,upgrade_executed=False,readonly_mounts_removed=True,
            output_private_key_and_sentinel_scan='pass',git_writes=False,
            missing='Original-profile complete Controller-only installation; no transformed both fixture counted as applicable')
        write(out/'result.json',record);write(index/'result.json',record)
        write(ROOT/'.local/controller-upgrade-qa.json',dict(record,private_index=str(index.relative_to(ROOT))))
    return 1 if failure else 0


if __name__=='__main__':
    raise SystemExit(main())
