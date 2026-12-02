"""Select announced combined UI, checking its digest before a Go-only embed build."""
import fcntl
import datetime
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import subprocess


def select_artifact(root, private, marker):
    backend_inputs={}
    for name in ('go.mod','go.sum'):
        backend_inputs[name]=hashlib.sha256((root/name).read_bytes()).hexdigest()
    for name in ('controller/cmd','controller/internal','internal'):
        for p in sorted((root/name).rglob('*')):
            if p.is_file() and (p.suffix=='.go' and not p.name.endswith('_test.go') or p.suffix=='.sql'):
                backend_inputs[str(p.relative_to(root))]=hashlib.sha256(p.read_bytes()).hexdigest()
    backend_digest=hashlib.sha256(json.dumps(backend_inputs,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    strings=[]
    def walk(value):
        if isinstance(value,str):strings.append(value)
        elif isinstance(value,dict):
            for k,v in value.items():strings.append(str(k));walk(v)
        elif isinstance(value,list):
            for v in value:walk(v)
    walk(marker)
    candidates=[];hashes=set()
    for raw in strings:
        hashes.update(v.lower() for v in re.findall(r'\b[a-fA-F0-9]{64}\b',raw))
        for token in [raw]+re.findall(r'(?:/root/meshstrata/|\.local/)[^\s"\x27,}]+',raw):
            p=Path(token)
            if not p.is_absolute():p=root/p
            if p.exists():candidates.append(p.resolve())
    indexes=[]
    for p in candidates:
        if p.is_file() and p.name=='index.html':indexes.append(p)
        if p.is_dir():
            for suffix in ('index.html','dist/index.html','controller/internal/webui/dist/index.html','controller/web/dist/index.html'):
                if (p/suffix).is_file():indexes.append(p/suffix)
    matches=[p for p in indexes if hashlib.sha256(p.read_bytes()).hexdigest() in hashes]
    assert matches,'announced artifact index.html missing or SHA256 mismatch'
    index=matches[0];digest=hashlib.sha256(index.read_bytes()).hexdigest()
    asset_hashes={str(p.relative_to(index.parent)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(index.parent.rglob('*')) if p.is_file()}
    asset_digest=hashlib.sha256(json.dumps(asset_hashes,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    (private/'announced-frontend.json').write_text(json.dumps(asset_hashes,indent=2)+'\n')
    (private/'announced-backend.json').write_text(json.dumps(backend_inputs,indent=2)+'\n')
    if marker.get('controller_binary'):
        binary=Path(marker['controller_binary']).resolve()
        actual=hashlib.sha256(binary.read_bytes()).hexdigest()
        assert actual==marker['controller_sha256'],'declared Controller binary SHA256 differs'
        assert digest==marker['index_html_sha256'],'declared index SHA256 differs'
        declared_manifest=Path(marker['frontend_manifest'])
        assert hashlib.sha256(declared_manifest.read_bytes()).hexdigest()==marker['frontend_manifest_sha256'],'declared frontend manifest SHA256 differs'
        assert json.loads(declared_manifest.read_text())==asset_hashes,'dist differs from full declared frontend manifest'
        return binary,digest,dict(index_sha256=digest,dist=str(index.parent),controller=str(binary),controller_sha256=actual,
            backend_source_sha256=marker.get('backend_source_sha256'),observed_backend_inputs_sha256=backend_digest,
            frontend_manifest_sha256=asset_digest,declared_frontend_manifest_sha256=marker['frontend_manifest_sha256'],
            build_fingerprint_sha256=marker.get('build_fingerprint_sha256'),build='explicit delivered stable Controller; binary and entire frontend manifest verified; no rebuild')
    for previous in sorted((root/'.local/i04journey').glob('*/result.json')):
        try:
            old=json.loads(previous.read_text())['artifact'];binary=Path(old['controller'])
            if old['index_sha256']==digest and old.get('backend_source_sha256')==backend_digest and old.get('frontend_manifest_sha256')==asset_digest and binary.exists() and hashlib.sha256(binary.read_bytes()).hexdigest()==old['controller_sha256']:
                return binary,digest,{**old,'build':'reuse Controller with matching backend source, full frontend manifest, index and binary digests; served assets checked again'}
        except (KeyError,TypeError,ValueError,OSError):pass
    # Prefer a delivered Controller when the marker names one. Its served bytes
    # are verified again after startup by local.py before browser navigation.
    for p in candidates:
        binary=p/'meshstrata-controller' if p.is_dir() else p
        if binary.is_file() and binary.name=='meshstrata-controller':
            return binary,digest,dict(index_sha256=digest,dist=str(index.parent),controller=str(binary),controller_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),backend_source_sha256=backend_digest,frontend_manifest_sha256=asset_digest,build='delivered binary; served index verified before UI')
    # A small source-only staging tree avoids modifying shared dist, copying
    # node_modules, or duplicating the large baseline/artifacts. Copy only Go
    # inputs and the announced assets so later source edits cannot mutate them.
    stage=private/'embed-source';stage.mkdir(mode=0o700)
    for name in ('go.mod','go.sum'):shutil.copyfile(root/name,stage/name)
    for name in ('controller/cmd','controller/internal','internal'):
        src=root/name
        for p in src.rglob('*'):
            if not p.is_file() or 'webui/dist' in str(p.relative_to(root)):continue
            relative=p.relative_to(root)
            if p.suffix not in ('.go','.sql','.json','.html','.yaml','.yml') and p.name!='.gitkeep':continue
            dest=stage/relative;dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700);shutil.copyfile(p,dest)
    dist=stage/'controller/internal/webui/dist'
    shutil.copytree(index.parent,dist,copy_function=shutil.copyfile)
    assert all(hashlib.sha256((stage/name).read_bytes()).hexdigest()==value for name,value in backend_inputs.items()),'backend source changed while preparing embed inputs'
    source_hashes={str(p.relative_to(stage)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(stage.rglob('*')) if p.is_file()}
    binary=private/'meshstrata-controller'
    env=dict(os.environ,CGO_ENABLED='0',GOMAXPROCS='1',GOPROXY='off',GOSUMDB='off',GOCACHE=str(root/'.local/cache/go'),GOTMPDIR=str(root/'.local/cache/go-tmp'))
    commit=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True,check=True).stdout.strip()
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    package='github.com/nicccce/meshstrata/internal/buildinfo'
    flags=f'-X {package}.Version=i04journey-{backend_digest[:12]} -X {package}.Commit={commit}+working-tree -X {package}.BuildTime={stamp}'
    with open(root/'.local/cache/backend-check.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        with open(private/'controller-embed-build.log','wb') as log:
            p=subprocess.run(['go','build','-p','1','-trimpath','-ldflags',flags,'-o',str(binary),'./controller/cmd'],cwd=stage,env=env,stdout=log,stderr=log,timeout=240)
    assert p.returncode==0,'Go-only combined frontend embedding failed'
    assert all(hashlib.sha256((stage/name).read_bytes()).hexdigest()==value for name,value in source_hashes.items()),'build inputs changed during Controller embedding'
    (private/'embed-input-hashes.json').write_text(json.dumps(source_hashes,indent=2)+'\n')
    return binary,digest,dict(index_sha256=digest,dist=str(index.parent),controller=str(binary),controller_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),backend_source_sha256=backend_digest,frontend_manifest_sha256=asset_digest,build='Go-only source staging under existing backend lock; no npm/Agent rebuild')
