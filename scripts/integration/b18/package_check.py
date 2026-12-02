#!/usr/bin/env python3
"""Verify the separate tool signature and rebuild byte-identically, no private key."""
import argparse,hashlib,json,os,subprocess,tarfile,tempfile,io
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
NAMES=['meshstrata-recovery','recovery.md','source-files.json','source.tar.gz','manifest.json']
sha=lambda b:hashlib.sha256(b).hexdigest()
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate JSON field')
        out[k]=v
    return out
def load(b):return json.loads(b,object_pairs_hook=unique)
def main():
    p=argparse.ArgumentParser();p.add_argument('--package',type=Path,required=True);p.add_argument('--trust-key',type=Path,required=True);p.add_argument('--trust-key-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    package=a.package.resolve();assert not a.trust_key.is_symlink();assert sha(a.trust_key.read_bytes())==a.trust_key_sha256,'independent public key pin mismatch'
    for name in [*NAMES,'SHA256SUMS','SHA256SUMS.sig']:assert (package/name).is_file() and not (package/name).is_symlink()
    proc=subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(a.trust_key.resolve()),'-rawin','-in',str(package/'SHA256SUMS'),'-sigfile',str(package/'SHA256SUMS.sig')],capture_output=True);assert proc.returncode==0,'signature rejected'
    data={name:(package/name).read_bytes() for name in NAMES}
    assert (package/'SHA256SUMS').read_text()==''.join(sha(data[name])+'  '+name+'\n' for name in NAMES),'fixed path/hash mismatch'
    manifest=load(data['manifest.json']);inventory=load(data['source-files.json']);assert manifest['contract']=='meshstrata.recovery-tool.v1' and manifest['dirty'] and manifest['supported_database_schema']==12
    assert manifest['os']=='linux' and manifest['architecture']=='amd64' and not manifest['cgo_enabled']
    assert manifest['source_digest']==sha(data['source-files.json']) and manifest['source_files']==len(inventory)
    assert manifest['build_commit']==manifest['base_commit']+'+working-tree.'+manifest['source_digest'][:16]
    assert manifest['files']=={name:sha(data[name]) for name in NAMES if name!='manifest.json'}
    checks=['approved_public_key_pin_and_ed25519_signature','fixed_path_complete_payload_hashes','working_tree_source_identity_and_schema_contract']
    with tempfile.TemporaryDirectory(prefix='review-',dir=ROOT/'.local/b18') as temporary:
        temp=Path(temporary);source=temp/'source';source.mkdir();verified=temp/'verified-tool';verified.write_bytes(data['meshstrata-recovery']);verified.chmod(0o700)
        info=load(subprocess.check_output([str(verified),'version']));assert info['component']=='recovery' and info['commit']==manifest['build_commit'] and info['version']==manifest['version'] and info['build_time']==manifest['build_time'];checks.append('version_from_private_copy_of_verified_executable')
        with tarfile.open(fileobj=io.BytesIO(data['source.tar.gz'])) as archive:
            members=archive.getmembers();assert {m.name for m in members}==set(inventory) and len(members)==len(inventory)
            for m in members:
                path=Path(m.name);assert m.isfile() and not path.is_absolute() and '..' not in path.parts
                content=archive.extractfile(m).read();assert sha(content)==inventory[m.name];dest=source/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
        checks.append('all_archived_compiler_inputs_and_recipe_match_source_inventory')
        env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='2',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
        flags=' '.join('-X github.com/nicccce/meshstrata/internal/buildinfo.'+k+'='+v for k,v in [('Version',manifest['version']),('Commit',manifest['build_commit']),('BuildTime',manifest['build_time'])])
        rebuilt=temp/'rebuilt-tool';subprocess.run(['go','build','-mod=readonly','-p','2','-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(rebuilt),'./controller/cmd/recovery'],cwd=source,env=env,check=True)
        assert sha(rebuilt.read_bytes())==sha(data['meshstrata-recovery']);checks.append('byte_identical_rebuild_from_signed_source_with_existing_locks_no_network')
        assert b'INTERP' not in subprocess.check_output(['readelf','-l',str(rebuilt)]);checks.append('static_linux_amd64_elf_without_dynamic_loader')
        subprocess.run(['go','test','-mod=readonly','-p','2','./controller/internal/backup'],cwd=source,env=env,check=True,capture_output=True);checks.append('backup_safety_tests_from_same_signed_source')
    result=dict(result='pass',checks=checks,manifest=manifest,public_key_file_sha256=a.trust_key_sha256,sha256sums_sha256=sha((package/'SHA256SUMS').read_bytes()),tool_sha256=sha(data['meshstrata-recovery']))
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(result='pass',checks=len(checks),evidence=str(a.output))))
if __name__=='__main__':main()
