#!/usr/bin/env python3
"""Build a signed, fixed-path offline node package from a frozen source snapshot.
No dependency upgrades, no downloads, no key generation, no host services.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ['install.sh', 'meshstrata-installer', 'meshstrata-agent', 'meshstrata-controller',
         'mihomo', 'meshstrata-node.service', 'meshstrata-node.openrc', 'manifest.json',
         'source-files.json', 'source.tar.gz', 'README.md']
def digest(data):
    return hashlib.sha256(data).hexdigest()
def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False)+'\n').encode()
def cmd(*args, **kw):
    return subprocess.check_output(args, cwd=kw.pop('cwd', ROOT), **kw)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mihomo', type=Path, required=True)
    parser.add_argument('--signing-key', type=Path, required=True)
    parser.add_argument('--trust-description', required=True)
    args=parser.parse_args()
    out=args.output.resolve()
    if out.exists():
        raise SystemExit('output must be a new directory; existing acceptance artifacts are immutable')
    key=args.signing_key.resolve()
    if key.is_symlink() or key.stat().st_mode & 0o077 or key.parent.stat().st_mode & 0o077:
        raise SystemExit('signing key and its parent must be private (0600 / 0700)')
    lock=json.loads((ROOT/'scripts/compat/mihomo/version-lock.json').read_bytes())
    kernel=args.mihomo.read_bytes()
    if digest(kernel)!=lock['binary_sha256']:
        raise SystemExit('locked Mihomo binary hash mismatch')
    base=cmd('git','rev-parse','HEAD').decode().strip()
    now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    # Include only build inputs, not runtime .local state or unrelated test artifacts.
    names=set(['go.mod','go.sum','scripts/compat/mihomo/version-lock.json','scripts/package-node.py'])
    for root in ['agent','controller','internal','installer']:
        for path in (ROOT/root).rglob('*'):
            rel=path.relative_to(ROOT).as_posix()
            if 'node_modules' in path.parts or 'integration' in path.parts:
                continue
            if path.is_file() and (path.suffix in ('.go','.sql') or root=='installer' or rel.startswith('controller/internal/webui/dist/')):
                if path.is_symlink():
                    raise SystemExit('source symlinks are not supported: '+rel)
                names.add(rel)
    with tempfile.TemporaryDirectory(prefix='meshstrata-package-',dir=ROOT/'.local') as temporary:
        snap=Path(temporary)/'source';snap.mkdir()
        inventory={}
        for name in sorted(names):
            data=(ROOT/name).read_bytes();inventory[name]=digest(data)
            target=snap/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        inventory_raw=encode(inventory);source_digest=digest(inventory_raw)
        build_commit=base+'+working-tree.'+source_digest[:16]
        version='i04-q1b-offline'
        build_time=now
        flags=' '.join('-X github.com/nicccce/meshstrata/internal/buildinfo.'+k+'='+v for k,v in [('Version',version),('Commit',build_commit),('BuildTime',build_time)])
        env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='2',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'),GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOOS='linux',GOARCH='amd64')
        staging=Path(temporary)/'package';staging.mkdir()
        for component,target in [('installer','installer/cmd'),('agent','agent/cmd'),('controller','controller/cmd')]:
            subprocess.run(['go','build','-mod=readonly','-p','2','-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(staging/('meshstrata-'+component)),'./'+target],cwd=snap,env=env,check=True)
        for source,target in [('installer/install.sh','install.sh'),('installer/templates/meshstrata-node.service','meshstrata-node.service'),('installer/templates/meshstrata-node.openrc','meshstrata-node.openrc'),('installer/README.md','README.md')]:
            shutil.copyfile(snap/source,staging/target)
        (staging/'mihomo').write_bytes(kernel)
        (staging/'source-files.json').write_bytes(inventory_raw)
        with tarfile.open(staging/'source.tar.gz','w:gz') as archive:
            for name in sorted(inventory):
                archive.add(snap/name,arcname=name,recursive=False)
        manifest=dict(contract='meshstrata.node-package.v1',os='linux',architecture='amd64',base_commit=base,build_commit=build_commit,source_digest=source_digest,dirty=True,build_time=build_time,go_version=cmd('go','version').decode().strip(),version=version,mihomo_version=lock['version'],mihomo_sha256=lock['binary_sha256'],trust=args.trust_description,files={name:digest((staging/name).read_bytes()) for name in FILES if name!='manifest.json'})
        (staging/'manifest.json').write_bytes(encode(manifest))
        sums=''.join(digest((staging/name).read_bytes())+'  '+name+'\n' for name in FILES)
        (staging/'SHA256SUMS').write_text(sums)
        cmd('openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(staging/'SHA256SUMS'),'-out',str(staging/'SHA256SUMS.sig'))
        cmd('openssl','pkey','-in',str(key),'-pubout','-out',str(staging/'review-key.pub'))
        for path in staging.iterdir():
            path.chmod(0o755 if path.name in ['install.sh','meshstrata-installer','meshstrata-agent','meshstrata-controller','mihomo','meshstrata-node.openrc'] else 0o644)
        staging.chmod(0o755);out.parent.mkdir(parents=True,exist_ok=True)
        staging.rename(out)
    print(json.dumps(dict(package=str(out),base_commit=base,build_commit=build_commit,source_digest=source_digest,key_file_sha256=digest((out/'review-key.pub').read_bytes())),indent=2))
if __name__=='__main__':main()
