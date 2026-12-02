#!/usr/bin/env python3
"""Run the frozen trusted P1 binary, own loopback TLS/SQLite and stdin-only auth."""
import hashlib,json,os,secrets,socket,ssl,subprocess,sys,time,urllib.request,urllib.error
from pathlib import Path
root=Path(__file__).resolve().parents[3];candidate=Path(sys.argv[1]).resolve()
assert candidate.is_relative_to(root/'.local/i04b11')
binary=root/'.local/stage4-artifacts/08a79bc87154c67a28fee83468ed5e201fef5a18/meshstrata-controller'
assert hashlib.sha256(binary.read_bytes()).hexdigest()=='47bbbfe83a9c557d92fa0b5a1f18826106b917110cdb7db17a574e0326e5921a'
version=json.loads(subprocess.check_output([str(binary),'version']));assert version['commit']=='08a79bc87154c67a28fee83468ed5e201fef5a18'
run=root/'.local/i04b11'/('live-'+secrets.token_hex(4));run.mkdir(mode=0o700)
def port():
 with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock: sock.bind(('127.0.0.1',0));return sock.getsockname()[1]
web_port,control_port=port(),port();assert web_port!=control_port
origin=f'https://127.0.0.1:{web_port}';keys=run/'keys';state=run/'state';state.mkdir(mode=0o700)
cfg={'state_dir':str(state),'log_level':'error','listen_address':f'127.0.0.1:{web_port}','secure':{'enable_v2':True,'public_origin':origin,'tls_cert_file':str(keys/'web-cert.pem'),'tls_key_file':str(keys/'web-key.pem'),'web_ca_file':str(keys/'web-ca.pem'),'allowed_origins':[origin],'current_key_id':'local','key_files':{'local':str(keys/'master.key')},'bootstrap_file':str(keys/'bootstrap.json'),'control_listen_address':f'127.0.0.1:{control_port}','controller_url':origin,'server_names':['127.0.0.1'],'egress_probes':['127.0.0.1:9']}}
config=run/'controller.json';config.write_text(json.dumps(cfg));config.chmod(0o600)
def cli(action,input=None):return subprocess.run([str(binary),action,'--config',str(config)],input=input,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
assert cli('prepare-local').returncode==0
output=(run/'controller.log').open('w');proc=subprocess.Popen([str(binary),'run','--config',str(config)],stdout=output,stderr=output,env={**os.environ,'CGO_ENABLED':'0','GOMAXPROCS':'1'})
try:
 ctx=ssl.create_default_context(cafile=str(keys/'web-ca.pem'));ready=False
 for _ in range(100):
  if proc.poll() is not None:break
  try:urllib.request.urlopen(origin+'/api/v1/auth/session',context=ctx,timeout=1)
  except urllib.error.HTTPError as e:
   if e.code==401:ready=True;break
  except (OSError,urllib.error.URLError):pass
  time.sleep(.1)
 assert ready,'Controller failed to become ready (private log retained)'
 password=secrets.token_urlsafe(24);credentials={'username':'b11_admin','password':password}
 assert cli('initialize-admin',json.dumps(credentials)).returncode==0
 env={**os.environ,'NODE_EXTRA_CA_CERTS':str(keys/'web-ca.pem')}
 result=subprocess.run(['node',str(candidate/'scripts/integration/i04b11/live.mjs'),str(candidate)],input=json.dumps({**credentials,'origin':origin}),text=True,env=env)
 password='';credentials.clear()
 (run/'result.json').write_text(json.dumps({'exitCode':result.returncode,'binarySha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'version':version,'privateEvidence':str(run.relative_to(root))})+'\n')
 print('Private HTTPS/SQLite evidence: '+str(run.relative_to(root)));sys.exit(result.returncode)
finally:
 proc.terminate()
 try:proc.wait(timeout=10)
 except subprocess.TimeoutExpired:proc.kill();proc.wait()
 output.close()
