"""Execute the exact copied public command in an own root and own PTY."""
import contextlib,hashlib,json,os,pty,select,shlex,signal,ssl,subprocess,time
from pathlib import Path
from environment import command,target

INSTALLER_SHA='303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d'
KEY_SHA='19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189'
def install(run,request):
    name=request['platform'];pid,root=target(run,name);out=Path(request['output_dir']).resolve()
    assert out.parent==run
    copied=Path(request['command_file']);input_path=Path(request['input_file'])
    assert copied.resolve().parent==out/'browser' and input_path.resolve().parent==out/'browser'
    text=copied.read_text();parts=shlex.split(text)
    assert parts[:3]==(['sudo','sh','./install.sh'] if name=='ubuntu' else ['sh','./install.sh','--trust-key'])
    assert parts[parts.index('--installer-sha256')+1]==INSTALLER_SHA
    assert parts[parts.index('--trust-key-sha256')+1]==KEY_SHA and '--approve-local-policy' not in parts
    assert parts[-2:]==['<','/secure/node-setup.input']
    generated=json.loads(input_path.read_text());token=generated['enrollment_token']
    assert token not in text and generated['plan']['node_id']==request['node_id']
    ca=Path(request['ca_file']);assert ca.resolve().parent==out/'browser'
    fingerprint=hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.read_text())).hexdigest()
    assert fingerprint==request['ca_fingerprint']==parts[parts.index('--ca-fingerprint')+1]
    (root/'trusted/controller-ca.pem').write_bytes(ca.read_bytes());(root/'trusted/controller-ca.pem').chmod(0o600)
    transferred=root/'secure/node-setup.input';transferred.write_bytes(input_path.read_bytes());transferred.chmod(0o600)
    assert (root/'secure').stat().st_mode&0o777==0o700
    assert transferred.stat().st_mode&0o777==0o600
    input_sha=hashlib.sha256(transferred.read_bytes()).hexdigest()
    argv=command(run,name,'/bin/sh','-c',text)
    argv=[('--wd=/proc/'+str(pid)+'/root/offline') if a.startswith('--wd=') else a for a in argv]
    start=time.monotonic();child,fd=pty.fork()
    if child==0:
        os.execvpe(argv[0],argv,dict(os.environ,TERM='dumb'))
    transcript=bytearray();approved=False;status=None;end=start+150
    try:
        while time.monotonic()<end:
            readable,_,_=select.select([fd],[],[],.2)
            if readable:
                try:chunk=os.read(fd,65536)
                except OSError:chunk=b''
                if chunk:transcript.extend(chunk)
            if not approved and b'Type APPROVE to install this exact local policy:' in transcript:
                # Explicit, real /dev/tty acknowledgement of the displayed public policy.
                assert request['node_id'].encode() in transcript and b'meshstrata-node' in transcript
                os.write(fd,b'APPROVE\n');approved=True
            finished,code=os.waitpid(child,os.WNOHANG)
            if finished:
                status=code
                while select.select([fd],[],[],0)[0]:
                    try:chunk=os.read(fd,65536)
                    except OSError:break
                    if not chunk:break
                    transcript.extend(chunk)
                break
        if status is None:
            os.kill(child,signal.SIGTERM);os.waitpid(child,0)
            raise RuntimeError('exact page command bounded PTY install timed out')
    finally:
        os.close(fd)
        raw=bytes(transcript)
        if token:raw=raw.replace(token.encode(),b'[redacted]')
        (out/(name+'-installer.log')).write_bytes(raw)
    assert approved,'installer did not request actual local terminal approval'
    assert os.waitstatus_to_exitcode(status)==0,'exact copied installer command returned nonzero; sanitized own installer log retained'
    installed=[]
    for line in transcript.decode(errors='replace').replace('\r','').splitlines():
        with contextlib.suppress(ValueError):
            value=json.loads(line)
            if isinstance(value,dict) and 'installed' in value:installed.append(value)
    receipt=installed[-1];assert all(receipt[k] for k in ('installed','service_running','setup_reported','package_verified'))
    health=subprocess.run(command(run,name,'/opt/meshstrata-node/meshstrata-agent','healthcheck','-config','/etc/meshstrata-node/agent.json'),capture_output=True,timeout=15)
    assert health.returncode==0
    if name=='ubuntu':
        state=subprocess.run(command(run,name,'systemctl','show','meshstrata-node','--property=ActiveState,SubState,User,Group,MainPID,FragmentPath,DropInPaths'),capture_output=True,check=True).stdout.decode()
        assert 'ActiveState=active' in state and 'User=meshstrata-node' in state
    else:state=subprocess.run(command(run,name,'rc-service','meshstrata-node','status'),capture_output=True,check=True).stdout.decode()
    openssl=subprocess.run(command(run,name,'/bin/sh','-c','command -v openssl'),capture_output=True).returncode==0
    if name=='alpine':assert not openssl
    binaries={n:hashlib.sha256((root/'opt/meshstrata-node'/n).read_bytes()).hexdigest() for n in ('meshstrata-agent','meshstrata-controller','mihomo')}
    for n,h in binaries.items():assert h==hashlib.sha256((root/'offline'/n).read_bytes()).hexdigest()
    transferred.unlink();input_path.unlink()
    result=dict(platform=name,installed=receipt,pty_approval=True,command_executed_exactly=True,command_sha256=hashlib.sha256(text.encode()).hexdigest(),input_sha256=input_sha,input_transfer_permissions='directory0700/file0600',consumed_input_files_deleted=True,installer_seconds=round(time.monotonic()-start,3),service_state=state,health=json.loads(health.stdout),installed_binary_sha256=binaries,openssl_present=openssl,ca_fingerprint=fingerprint,ca_source='operator-approved export over independently trusted Controller management HTTPS; DER fingerprint locally recomputed; never unverified control endpoint or package CA')
    return result,token
