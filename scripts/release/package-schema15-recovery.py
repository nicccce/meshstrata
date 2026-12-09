#!/usr/bin/env python3
"""Recovery-QA-only development profile: fixed cold roles, fresh trust, no deployment.
Reuses the native Node contract/verifier and package-recovery builder. Does not
replace old packages, change role bytes, use production signing or run services.
"""
import argparse,datetime,hashlib,importlib.util,json,os,shutil,subprocess,tarfile,tempfile
from pathlib import Path
if not __debug__:
    raise RuntimeError('Recovery packaging requires Python assertions')

ROOT=Path(__file__).resolve().parents[2]
MODULE='github.com/nicccce/meshstrata'
OLD=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1'
OLD_KEY='9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678'
OLD_SUMS='7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29'
OLD_INSTALLER='dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad'
SEED_INDEX=ROOT/'.local/b16restore/seed1/seed-result.json'
SEED_SHA256='d94e165339f63a26921eb24c040271c49b5bf28124b280379f70326b0e849f1a'
MIHOMO='19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'
FILES=['install.sh','meshstrata-installer','meshstrata-agent','meshstrata-controller','mihomo','meshstrata-node.service','meshstrata-node.openrc','manifest.json','source-files.json','source.tar.gz','README.md']
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def enc(v):return (json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(enc(v))
def run(args,**kw):return subprocess.check_output(list(map(str,args)),**kw)
def verify(p,key,pin):
 assert sha(key)==pin
 run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',key,'-in',p/'SHA256SUMS','-sigfile',p/'SHA256SUMS.sig'],stderr=subprocess.PIPE)
 for line in (p/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split('  ',1);assert not Path(name).is_absolute()and '..'not in Path(name).parts;assert sha(p/name)==digest

def parse_arguments(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,required=True,help='new private build directory; existing package outputs are refused')
    parser.add_argument('--seed-index',type=Path,default=SEED_INDEX,help='immutable seed-result.json, pinned to the reviewed cold baseline SHA256')
    parser.add_argument('--handoff',type=Path,help='new handoff path; default: WORK/HANDOFF.json; never overwrites an existing file')
    return parser.parse_args(argv)


def load_seed(path):
    path=Path(path)
    assert not path.is_symlink() and sha(path)==SEED_SHA256, 'immutable cold seed index changed'
    seed=json.loads(path.read_text())
    assert seed['status']=='cold_baseline_prepared'
    proof=seed['proof']
    assert proof['all_registered_processes_exited'] is True
    assert proof['cold_database']['schema']==list(range(1,16))
    roles={role:dict(proof['roles'][role]) for role in ['agent','controller']}
    for role,item in roles.items():
        assert item['sha256']==proof['actual_executables'][role]
        assert sha(item['path'])==item['sha256'], 'cold role bytes changed: '+role
    # Only the public role references and index pin are propagated, never private seed data.
    return roles,dict(path=str(path.resolve()),sha256=SEED_SHA256)


def write_handoff(path,data):
    """Publish complete JSON atomically, with no replacement even under a race."""
    path=Path(path)
    assert path.parent.is_dir()
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.recovery-handoff-',delete=False) as stream:
            temporary=Path(stream.name)
            stream.write(enc(data))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o644)
        os.link(temporary,path)
    finally:
        if temporary is not None:temporary.unlink()


def publish_delivery(work,node,recovery,key,pub,provenance,native,handoff_path):
    """Bind the actual signed Node and Recovery bytes; no implicit latest-tool lookup."""
    work,node,recovery,key,pub,handoff_path=map(Path,[work,node,recovery,key,pub,handoff_path])
    output=work/'final-profile'
    targets={work/'HANDOFF.json',handoff_path}
    assert not os.path.lexists(output), 'never replace an existing signed profile'
    for path in targets:
        assert not os.path.lexists(path), 'never replace an existing handoff'
        assert path.parent.is_dir()
    pin=sha(pub)
    verify(node,pub,pin);verify(recovery,pub,pin)
    assert sha(recovery/'review-key.pub')==pin
    manifest=json.loads((recovery/'manifest.json').read_text())
    node_manifest=json.loads((node/'manifest.json').read_text())
    assert manifest['contract']=='meshstrata.recovery-tool.v1'
    assert manifest['supported_database_schemas']==[12,15]
    assert manifest['tested_input_release_sha256']==sha(node/'SHA256SUMS'), 'Recovery bound to another Node profile'
    roles={role:dict(path=str(node/('meshstrata-'+role)),sha256=sha(node/('meshstrata-'+role))) for role in ['agent','controller','installer']}
    roles['mihomo']=dict(path=str(node/'mihomo'),sha256=sha(node/'mihomo'))
    roles['recovery']=dict(path=str(recovery/'meshstrata-recovery'),sha256=sha(recovery/'meshstrata-recovery'))
    for role in ['agent','controller']:
        assert roles[role]['sha256']==provenance['role_bytes'][role]['sha256']
        assert node_manifest['files']['meshstrata-'+role]==roles[role]['sha256']
    assert roles['installer']['sha256']==OLD_INSTALLER and roles['mihomo']['sha256']==MIHOMO
    assert manifest['files']['meshstrata-recovery']==roles['recovery']['sha256']
    buildinfo=json.loads(run([recovery/'meshstrata-recovery','version']))
    assert buildinfo['commit']==manifest['build_commit'] and buildinfo['version']==manifest['version']
    legacy=dict(directory=str(OLD/'roles/node'),trust_key=str(OLD/'review-key.pub'),trust_key_sha256=OLD_KEY,sha256sums_sha256=OLD_SUMS)
    assert sha(OLD/'roles/node/SHA256SUMS')==OLD_SUMS
    verify(OLD/'roles/node',OLD/'review-key.pub',OLD_KEY);verify(OLD/'roles/recovery',OLD/'review-key.pub',OLD_KEY)
    legacy_tool=dict(path=str(OLD/'roles/recovery/meshstrata-recovery'),sha256=sha(OLD/'roles/recovery/meshstrata-recovery'))
    release15=dict(directory=str(node),trust_key=str(pub),trust_key_sha256=pin,sha256sums_sha256=sha(node/'SHA256SUMS'))
    tool_package=dict(directory=str(recovery),trust_key=str(pub),trust_key_sha256=pin,sha256sums_sha256=sha(recovery/'SHA256SUMS'),manifest_sha256=sha(recovery/'manifest.json'))
    output.mkdir(mode=0o755)
    profile=dict(contract='meshstrata.recovery-QA-profile.v1',status='development_recovery_QA_only',production_trust=False,
        created_at=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),roles=roles,
        node_index_sha256=release15['sha256sums_sha256'],recovery_index_sha256=tool_package['sha256sums_sha256'],
        trust_key_file_sha256=pin,release_schema=15,legacy_schema=12,legacy_release=legacy,legacy_recovery=legacy_tool,
        recovery_source_digest=manifest['source_digest'],recovery_buildinfo=buildinfo,provenance=provenance)
    write(output/'PROFILE.json',profile);write(output/'public-role-fingerprints.json',roles)
    shutil.copyfile(recovery/'recovery.md',output/'recovery.md')
    spec=importlib.util.spec_from_file_location('fixed_profile_sign',ROOT/'scripts/release/package-b16-rc.py')
    signer=importlib.util.module_from_spec(spec);spec.loader.exec_module(signer)
    signer.sign(output,['PROFILE.json','public-role-fingerprints.json','recovery.md'],key)
    verify(output,pub,pin)
    for path in output.iterdir():path.chmod(0o644)
    handoff=dict(status='ready_for_independent_recovery_QA',
        evidence_level='Producer verifies development signatures, exact signed role bytes and native Installer verify-only; this new profile has no cold-restore acceptance yet.',
        roles=roles,release15=release15,release12=legacy,legacy_recovery=legacy_tool,recovery_package=tool_package,
        profile=dict(path=str(output/'PROFILE.json'),sha256=sha(output/'PROFILE.json'),sha256sums_sha256=sha(output/'SHA256SUMS'),trust_key=str(pub),trust_key_sha256=pin),
        public_role_fingerprints=dict(path=str(output/'public-role-fingerprints.json'),sha256=sha(output/'public-role-fingerprints.json')),
        source=dict(base_commit=provenance['source_base_commit'],dirty=True,node_source_digest=node_manifest['source_digest'],
            actual_binary_buildinfo=provenance['actual_binary_buildinfo'],recovery_buildinfo=buildinfo,recovery_source_digest=manifest['source_digest'],
            seed_index=provenance.get('seed_index'),native_node_verify=str(work/'node-native-verify.json')),
        trust=dict(scope='new isolated local recovery-QA only; independent approval required; never production',public_key_file_sha256=pin),
        schema_profiles='Exact signed001-015 new profile; original signed001-012 and legacy tool remain separate. Cross-profile archives refused; no implicit migration.',
        composite_controller=False,
        commands=dict(native_node_verify=native,tool_version=[str(recovery/'meshstrata-recovery'),'version'],
            qa_preflight=['python3','-B','scripts/integration/b16restore/run.py','--preflight','--handoff',str(handoff_path)],
            verify_profile_signature=['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(pub),'-in',str(output/'SHA256SUMS'),'-sigfile',str(output/'SHA256SUMS.sig')],
            verify_profile_files=['sha256sum','-c','SHA256SUMS'],verify_profile_files_cwd=str(output),recovery_guide=str(output/'recovery.md')),
        scope_limits=['No installation/service/upgrader/portable-media acceptance','Cold restore acceptance belongs to the exact tested profile/tool, not a rebuilt successor',
            'Never alter old signed packages or archive profile bindings','Reused role binaries retain dev/unknown buildinfo'],
        resource=dict(delivery_directory=str(work),note='Keep bounded private temporary disk mounted through QA; old inputs read-only; no private keys in packages or handoff.'),
        git_action='No staging/commit/push')
    for path in targets:write_handoff(path,handoff)
    return handoff

def main():
 a=parse_arguments();work=a.work.resolve();handoff_path=a.handoff.absolute() if a.handoff else work/'HANDOFF.json'
 assert work.is_dir()
 for name in ['private','trust','node-source','release15.stage','release15','recovery15','final-profile','HANDOFF.json']:
  assert not os.path.lexists(work/name), 'never replace an existing build output: '+name
 assert not os.path.lexists(handoff_path), 'never replace an existing handoff'
 assert handoff_path.parent.is_dir(), 'handoff parent must already exist'
 assert shutil.disk_usage(work).free>320<<20,'need320MiB independent work capacity; do not remove old evidence'
 os.umask(0o022)
 private=work/'private';private.mkdir(mode=0o700);key=private/'review.pem'
 run(['openssl','genpkey','-algorithm','ED25519','-out',key],stderr=subprocess.PIPE);key.chmod(0o600)
 trust=work/'trust';trust.mkdir(mode=0o755);pub=trust/'schema15-review.pub';pub.write_bytes(run(['openssl','pkey','-in',key,'-pubout'],stderr=subprocess.PIPE));pub.chmod(0o644);pin=sha(pub)
 # Verify every old payload under its independently fixed key before reuse.
 assert sha(OLD/'roles/node/SHA256SUMS')==OLD_SUMS;verify(OLD/'roles/node',OLD/'review-key.pub',OLD_KEY)
 verify(OLD/'roles/recovery',OLD/'review-key.pub',OLD_KEY)
 assert sha(OLD/'roles/node/meshstrata-installer')==OLD_INSTALLER and sha(OLD/'roles/node/mihomo')==MIHOMO
 implementation=json.loads((ROOT/'.local/b16-recovery-schema15/ready.json').read_text())
 for manifest_name in ['owned_source_manifest','dependency_snapshot']:
  for name,digest in json.loads(Path(implementation[manifest_name]).read_text()).items():assert sha(ROOT/name)==digest,('recovery source drift',name)
 roles,seed=load_seed(a.seed_index)
 approved=json.loads((ROOT/'.local/b16-log-policy-final-ready.json').read_text())
 for role in ['agent','controller']:
  assert roles[role]['sha256']==approved['binaries'][role]['sha256'];assert sha(roles[role]['path'])==roles[role]['sha256']
 readonly=json.loads(Path(approved['source_manifest']).read_text())
 env=dict(os.environ,CGO_ENABLED='0',GOMAXPROCS='1',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',MESHSTRATA_BUILD_JOBS='1')
 assert all(env.get(n) and Path(env[n]).resolve().is_relative_to(work) for n in ['GOCACHE','GOTMPDIR']), 'private cache/scratch must be beneath --work'
 overlay=json.loads((Path(approved['build_directory'])/'overlay.json').read_text())['Replace']
 def graph(targets,use_overlay=False):
  cmd=['go','list','-mod=readonly','-deps','-json']
  if use_overlay:cmd+=['-overlay='+str(Path(approved['build_directory'])/'overlay.json')]
  raw=run([*cmd,*targets],cwd=ROOT,env=env).decode();decoder=json.JSONDecoder();objects=[]
  while raw.strip():
   raw=raw.lstrip();obj,end=decoder.raw_decode(raw);raw=raw[end:]
   if obj.get('Module',{}).get('Path')==MODULE:objects.append(obj)
  return objects
 source=work/'node-source';source.mkdir(mode=0o700);inventory={}
 def freeze(name,path):
  assert path.is_file()and not path.is_symlink();raw=path.read_bytes();dest=source/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw);inventory[name]=hashlib.sha256(raw).hexdigest()
 role_graph=graph(['./agent/cmd','./controller/cmd'],True)
 assert not any(o['ImportPath']in [MODULE+'/agent/backup',MODULE+'/controller/internal/backup']for o in role_graph),'reused role unexpectedly depends on changed recovery code'
 for obj in role_graph:
  directory=Path(obj['Dir']);assert directory.is_relative_to(ROOT)
  for n in obj.get('GoFiles',[])+obj.get('EmbedFiles',[])+obj.get('SFiles',[]):
   original=directory/n;name=original.relative_to(ROOT).as_posix();actual=Path(overlay.get(str(original),str(original)))
   if name.endswith('.go'):
    expected=readonly.get(name)
    if expected is None:
     assert name=='controller/cmd/main.go','unrecorded role dependency: '+name
     expected=hashlib.sha256(run(['git','show',approved['source_base_commit']+':'+name],cwd=ROOT)).hexdigest()
    assert expected==sha(actual),('reused role source changed',name)
   freeze(name,actual)
 for name in ['go.mod','go.sum','scripts/compat/mihomo/version-lock.json','scripts/release/package-schema15-recovery.py','scripts/release/package-recovery.py']:
  freeze(name,ROOT/name)
 # The unchanged installer has its own older build graph. Preserve that full
 # signed source as namespaced provenance, never call today's graph its origin.
 for name in ['manifest.json','source-files.json','source.tar.gz','SHA256SUMS','SHA256SUMS.sig','review-key.pub']:
  freeze('provenance/legacy-installer/'+name,OLD/'roles/node'/name)
 for name in ['install.sh','meshstrata-node.service','meshstrata-node.openrc','README.md']:
  freeze('provenance/legacy-installer/'+name,OLD/'roles/node'/name)
 base=run(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip();now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
 version_info={r:json.loads(run([roles[r]['path'],'version']))for r in ['agent','controller']}
 provenance=dict(status='recovery_QA_development_only',production_trust=False,source_base_commit=base,source_dirty=True,
  role_bytes=roles,actual_binary_buildinfo=version_info,seed_index=seed,
  source_note='Controller/Agent exact cold-seed bytes, current dependency inputs matched frozen final-role Go source inventory (the omitted controller/cmd/main.go additionally matched its approved base commit); unchanged Installer source preserved under namespaced original signed archive. Package build_commit is assembly provenance, not a claim those development executables report it.',
  legacy_installer=dict(sha256=OLD_INSTALLER,key_file_sha256=OLD_KEY,signed_index_sha256=OLD_SUMS),
  schema15_recovery_source_manifest_sha256=sha(Path(implementation['owned_source_manifest'])),
  reuse_no_composite='Node package contains the actual Controller9e6b5fa3 and Agent0c6e2d4e; explicit composite flags optional and must use these same hashes.',
  excluded='No private signing/recovery keys, runtime state, QA credentials, node identity or unrelated worktree copied')
 provenance_raw=enc(provenance);(source/'release-provenance.json').write_bytes(provenance_raw);inventory['release-provenance.json']=hashlib.sha256(provenance_raw).hexdigest()
 migrations=sorted(n for n in inventory if n.startswith('controller/internal/storage/migrations/')and n.endswith('.sql'));assert len(migrations)==15
 assert [Path(n).name for n in migrations[-3:]]==['013_b13_node_metadata.sql','014_b13_location.sql','015_b16_log_policy.sql']
 stage=work/'release15.stage';stage.mkdir(mode=0o755)
 for name in ['install.sh','meshstrata-installer','mihomo','meshstrata-node.service','meshstrata-node.openrc','README.md']:shutil.copyfile(OLD/'roles/node'/name,stage/name)
 for role in ['agent','controller']:shutil.copyfile(roles[role]['path'],stage/('meshstrata-'+role));assert sha(stage/('meshstrata-'+role))==roles[role]['sha256']
 (stage/'source-files.json').write_bytes(enc(inventory));source_digest=sha(stage/'source-files.json');commit=base+'+working-tree.'+source_digest[:16]
 with tarfile.open(stage/'source.tar.gz','w:gz',compresslevel=3)as archive:
  for name in sorted(inventory):archive.add(source/name,arcname=name,recursive=False)
 manifest=dict(contract='meshstrata.node-package.v1',os='linux',architecture='amd64',base_commit=base,build_commit=commit,source_digest=source_digest,dirty=True,build_time=now,go_version=run(['go','version'],env=env).decode().strip(),version='b16-schema15-recovery-dev1',files={n:sha(stage/n)for n in FILES if n!='manifest.json'},mihomo_version='v1.19.33',mihomo_sha256=MIHOMO,trust='New isolated local recovery-QA development key; independent operator must approve the external public-key file fingerprint. No production/installation/upgrade authority claimed; reused development binaries retain their actual dev/unknown buildinfo.')
 write(stage/'manifest.json',manifest)
 spec=importlib.util.spec_from_file_location('fixed_node_sign',ROOT/'scripts/release/package-b16-rc.py');helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)
 helpers.sign(stage,FILES,key)
 for f in stage.iterdir():f.chmod(0o755 if f.name in ['install.sh','meshstrata-installer','meshstrata-agent','meshstrata-controller','mihomo']else 0o644)
 stage.rename(work/'release15');node=work/'release15';verify(node,pub,pin)
 native=[str(node/'meshstrata-installer'),'--bundle',str(node),'--trust-key',str(pub),'--trust-key-sha256',pin,'--installer-sha256',OLD_INSTALLER,'--verify-only']
 (work/'node-native-verify.json').write_bytes(run(native,stderr=subprocess.PIPE))
 # The standard release builder freezes only Recovery's actual dependency graph,
 # injects a truthful working-tree build identity, and signs its separate index.
 recovery=work/'recovery15'
 subprocess.run(['python3','-B',str(ROOT/'scripts/release/package-recovery.py'),'--output',str(recovery),'--signing-key',str(key),'--version','b16-schema15-recovery-dev1','--work-dir',str(work/'recovery-build'),'--input-release',str(node),'--schema','15','--guide',str(ROOT/'scripts/release/schema15-recovery-guide.md')],cwd=ROOT,env=env,check=True,stdout=(work/'recovery-build-result.json').open('wb'))
 verify(recovery,pub,pin)
 handoff=publish_delivery(work,node,recovery,key,pub,provenance,native,handoff_path)
 print(json.dumps({'handoff':str(handoff_path),'public_key_file_sha256':pin,'roles':handoff['roles']},indent=2))
if __name__=='__main__':main()
