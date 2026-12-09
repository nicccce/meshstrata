#!/usr/bin/env python3
"""Build a separately signed B18 recovery tool from a frozen dependency snapshot.
The existing node release is a read-only compatibility input, never replaced.
"""
import argparse,datetime,hashlib,json,os,shutil,subprocess,tarfile,tempfile
from pathlib import Path
if not __debug__:
    raise RuntimeError('Recovery packaging requires Python assertions')

ROOT=Path(__file__).resolve().parents[2]
MODULE='github.com/nicccce/meshstrata'
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--signing-key',type=Path,required=True);p.add_argument('--version',default='b18-recovery-v1');p.add_argument('--source-root',type=Path);p.add_argument('--base-commit');p.add_argument('--work-dir',type=Path);p.add_argument('--input-release',type=Path);p.add_argument('--schema',type=int,choices=[12,15],default=12);p.add_argument('--guide',type=Path);a=p.parse_args()
    source_root=a.source_root.resolve() if a.source_root else ROOT
    guide=(a.guide.resolve() if a.guide else source_root/'documents/deployment/B18-recovery.md')
    assert guide.is_relative_to(source_root) and guide.is_file() and not guide.is_symlink()
    guide_name=guide.relative_to(source_root).as_posix()
    out=a.output.resolve();assert not out.exists(),'never replace a frozen tool package'
    key=a.signing_key.resolve();assert not a.signing_key.is_symlink() and key.stat().st_mode&0o077==0 and key.parent.stat().st_mode&0o077==0,'private signing key required'
    env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS=os.environ.get('GOMAXPROCS','2'),GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=os.environ.get('GOCACHE',str(ROOT/'.local/cache/go')),GOTMPDIR=os.environ.get('GOTMPDIR',str(ROOT/'.local/cache/go-tmp')))
    raw=subprocess.check_output(['go','list','-mod=readonly','-deps','-json','./controller/cmd/recovery'],cwd=source_root,env=env).decode()
    decoder=json.JSONDecoder();names={'go.mod','go.sum','scripts/release/package-recovery.py','documents/deployment/B18-recovery.md','controller/internal/backup/backup_test.go',guide_name}
    while raw.strip():
        obj,end=decoder.raw_decode(raw.lstrip());raw=raw.lstrip()[end:]
        if obj.get('Module',{}).get('Path')!=MODULE:continue
        directory=Path(obj['Dir']);assert directory.is_relative_to(source_root)
        for f in obj.get('GoFiles',[])+obj.get('EmbedFiles',[])+obj.get('SFiles',[]):names.add((directory/f).relative_to(source_root).as_posix())
    base=a.base_commit or subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip();assert len(base)==40;now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    work=a.work_dir.resolve() if a.work_dir else ROOT/'.local/b18'
    work.mkdir(mode=0o700,parents=True,exist_ok=True)
    input_release=a.input_release.resolve() if a.input_release else ROOT/'.local/i04-batch2-release/linux-amd64'
    with tempfile.TemporaryDirectory(prefix='build-',dir=work) as temporary:
        temporary=Path(temporary);source=temporary/'source';source.mkdir();inventory={}
        for name in sorted(names):
            path=source_root/name;assert path.is_file() and not path.is_symlink();data=path.read_bytes();inventory[name]=digest(data);dest=source/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        inventory_raw=encode(inventory);source_digest=digest(inventory_raw);commit=base+'+working-tree.'+source_digest[:16];version=a.version
        flags=' '.join('-X '+MODULE+'/internal/buildinfo.'+k+'='+v for k,v in [('Version',version),('Commit',commit),('BuildTime',now)])
        stage=temporary/'package';stage.mkdir()
        subprocess.run(['go','build','-mod=readonly','-p',os.environ.get('MESHSTRATA_BUILD_JOBS','2'),'-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(stage/'meshstrata-recovery'),'./controller/cmd/recovery'],cwd=source,env=env,check=True)
        (stage/'source-files.json').write_bytes(inventory_raw)
        with tarfile.open(stage/'source.tar.gz','w:gz') as archive:
            for name in sorted(inventory):archive.add(source/name,arcname=name,recursive=False)
        shutil.copyfile(source/guide_name,stage/'recovery.md')
        files=['meshstrata-recovery','recovery.md','source-files.json','source.tar.gz']
        manifest=dict(contract='meshstrata.recovery-tool.v1',os='linux',architecture='amd64',cgo_enabled=False,version=version,base_commit=base,build_commit=commit,dirty=True,source_digest=source_digest,source_files=len(inventory),go_version=subprocess.check_output(['go','version'],env=env).decode().strip(),build_time=now,supported_database_schema=a.schema,supported_database_schemas=([12,15] if a.schema==15 else [12]),backup_contract='meshstrata.recovery.v1',encryption='AES-256-GCM random nonce; separate 32-byte recovery key; archive AEAD is not third-party signature',tested_input_release_sha256=digest((input_release/'SHA256SUMS').read_bytes()),trust=('isolated schema15 recovery-QA development key; independently approve the external public-key fingerprint before use; no production release trust' if a.schema==15 else 'independently approved local B18 review key; no production release trust claimed'),files={n:digest((stage/n).read_bytes()) for n in files})
        (stage/'manifest.json').write_bytes(encode(manifest));files.append('manifest.json');(stage/'SHA256SUMS').write_text(''.join(digest((stage/n).read_bytes())+'  '+n+'\n' for n in files))
        subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(stage/'SHA256SUMS'),'-out',str(stage/'SHA256SUMS.sig')],check=True,capture_output=True)
        subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(stage/'review-key.pub')],check=True,capture_output=True)
        info=json.loads(subprocess.check_output([str(stage/'meshstrata-recovery'),'version']));assert info['commit']==commit and info['version']==version
        assert b'INTERP' not in subprocess.check_output(['readelf','-l',str(stage/'meshstrata-recovery')])
        for path in stage.iterdir():path.chmod(0o755 if path.name=='meshstrata-recovery' else 0o644)
        stage.chmod(0o755);out.parent.mkdir(parents=True,exist_ok=True);stage.rename(out)
    print(json.dumps(dict(directory=str(out),build_commit=commit,source_digest=source_digest,tool_sha256=digest((out/'meshstrata-recovery').read_bytes()),public_key_file_sha256=digest((out/'review-key.pub').read_bytes())),indent=2))
if __name__=='__main__':main()
