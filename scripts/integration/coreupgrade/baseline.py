#!/usr/bin/env python3
"""Own real old-version service baseline, via genuine signed installer/APIs."""
import argparse,contextlib,importlib.util,json,os,shutil,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,resources
from checks import AuthorizationBaseline,assert_running_version,critical_files,sha
spec=importlib.util.spec_from_file_location('cu_q1a',ROOT/'scripts/integration/i04q1a/local.py');q1a=importlib.util.module_from_spec(spec);spec.loader.exec_module(q1a);lib=q1a.lib
OLD=ROOT/'.local/localrc-delivery/meshstrata-local-rc4';NEW=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1';PKG=OLD/'roles/node'
KEY='19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189'
PINS=[(OLD,'f7da1267d018ab00eb634d602c094e7b8ca5c04f3a757f53f98996422efafc5b','9edf996149c476cdea28da9e0197d3f539eeec469d12502dcc82f3803eae83f5'),(NEW,'9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678','01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2')]
def verify_releases():
 proofs=[]
 for folder,key,tool in PINS:
  assert sha(folder/'review-key.pub')==key and sha(folder/'meshstrata-rc')==tool
  p=subprocess.run(['sh',str(folder/'rc.sh'),'--trust-key',str(folder/'review-key.pub'),'--trust-key-sha256',key,'--verifier-sha256',tool,'verify'],capture_output=True,timeout=120)
  assert p.returncode==0,'original outer signature/roles verification rejected'
  proofs.append(dict(root=str(folder),key_sha256=key,verifier_sha256=tool,verification=json.loads(p.stdout)))
 return proofs

def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');a=p.parse_args();run,ram=owned(a.run);pid,root,meta=target(run,a.case)
 assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net'),'enter owned network only before launching harness'
 os.umask(0o077);out=ram/(a.case+'-baseline');assert not out.exists();out.mkdir(mode=0o700)
 r=q1a.Run(out,OLD/'roles/controller/meshstrata-controller',PKG/'meshstrata-agent',PKG/'mihomo');started=time.monotonic();phase='verify';result='fail';failure=None;evidence={};servers=[]
 def save(name,value):lib.write(out/name,value)
 def service(action):
  v=subprocess.run(command(run,a.case,*(['systemctl',action,'meshstrata-node']if meta['platform']=='ubuntu'else['rc-service','meshstrata-node',action])),capture_output=True,timeout=45);assert v.returncode==0,'own init operation rejected: '+action
 try:
  evidence['signature_verification']=verify_releases();resources(run,anticipated=270<<20)
  assert not(root/'etc/meshstrata-node').exists();assert sha(r.controller)=='6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016'
  phase='new_controlled_controller';echo=lib.TCP(('127.0.0.1',0),lib.Echo);r.echo='127.0.0.1:%d'%echo.server_address[1]
  target_server=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);r.target=target_server
  for server in (echo,target_server):threading.Thread(target=server.serve_forever,daemon=True).start();servers.append(server)
  r.start_controller();r.fixture();servers.append(r.reality)
  save('private-controller-restart.json',dict(controller_config=str(r.ccfg),controller_password=r.password,origin=r.origin,node_origin=r.node_origin,echo_port=echo.server_address[1],target_port=target_server.server_address[1],reality_port=r.reality.server_address[1]))
  created=r.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='Upgrade old '+meta['platform'],connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));r.passwords.append(created['token']);node=created['node_id']
  lib.write(root/'trusted/controller-ca.pem',created['ca_pem']);shutil.copyfile(PKG/'review-key.pub',root/'trusted/release.pub');(root/'trusted/release.pub').chmod(0o600)
  first=r.pool();choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=r.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=echo.server_address[1]),allowed_next_nodes=[])
  plan=r.http.api('POST','/api/v1/nodes/'+node+'/setup-plan',dict(expected_revision=1,idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices))
  lib.write(root/'secure/node-setup.input',dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=created['token']))
  phase='genuine_old_signed_installer';flags=['--trust-key','/trusted/release.pub','--trust-key-sha256',KEY,'--installer-sha256','303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d','--controller',r.node_origin,'--ca-file','/trusted/controller-ca.pem','--ca-fingerprint',created['ca_fingerprint'],'--api-endpoint',r.origin.removeprefix('https://'),'--protect-endpoint','127.0.0.1:1999','--approve-local-policy','--input-stdin']
  v=subprocess.run(command(run,a.case,'/bin/sh','-c','exec sh /packages/rc4/roles/node/install.sh "$@" < /secure/node-setup.input','--',*flags),capture_output=True,timeout=120);save('installer.stderr',v.stderr);assert v.returncode==0,'old installer rejected; private stderr retained';receipt=json.loads(v.stdout);assert all(receipt[k]for k in ('installed','service_running','setup_reported','package_verified'));evidence['old_install_receipt']=receipt
  phase='explicit_apply_current_ready';reported=r.http.api('GET','/api/v1/nodes/'+node+'/setup');assert reported['state']=='reported'and reported['prepared']is None
  r.http.api('POST','/api/v1/nodes/'+node+'/setup-apply',dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']),status=(202,))
  ready=lib.wait_for(lambda:r.ready(node),60);prep=ready['prepared']['preparation'];info=dict(id=node,dns=prep['dns'],sockets=prep['sockets'],endpoints=[ready['prepared']['hop']['endpoint']])
  evidence['running_old']=assert_running_version(run,a.case,'node','5c63723bab2d9fa8f639786711759314a9a1fe85ecd4a1803fc87dcac05ba6c2','i04-q1b-offline','/opt/meshstrata-node/meshstrata-agent')
  phase='live_and_revoked_authorization';auth=AuthorizationBaseline(r);evidence['authorization_seed']=auth.seed(info);evidence['authorization_assertions']=auth.assert_effective();evidence['critical_files']=critical_files(run,a.case)
  assert(root/'var/lib/meshstrata-node/runtime/checkpoint/initialized.aead').is_file()
  save('private-state.json',dict(controller_config=str(r.ccfg),controller_password=r.password,origin=r.origin,node_origin=r.node_origin,node=info,echo_port=echo.server_address[1],target_port=target_server.server_address[1],reality_port=r.reality.server_address[1],active={k:v for k,v in auth.active.items()if k not in ('process','request')},revoked={k:v for k,v in auth.revoked.items()if k not in ('process','request')},known_urls=r.urls,known_passwords=r.passwords,critical_files=evidence['critical_files']))
  phase='candidate_original_platform_verify'
  from candidate import probe
  evidence['candidate_probe']=probe(run,a.case,out)
  evidence['authorization_after_candidate_probe']=auth.assert_effective()
  result='pass';r.record('fresh_signed_old_service_initialized_checkpoint_live_and_revoked_native_baseline')
 except BaseException as exc:
  failure=dict(phase=phase,type=type(exc).__name__,message=str(exc)[:300]);save('private-traceback.txt',traceback.format_exc())
 finally:
  try:
   if(root/'etc/meshstrata-node/agent.json').exists():service('stop')
   r.close();evidence['own_fixture_and_service_stopped']=True
  except BaseException as exc:evidence['cleanup_error_type']=type(exc).__name__;result='fail'
  for server in servers:server.shutdown();server.server_close()
  evidence.update(result=result,failure=failure,seconds=round(time.monotonic()-started,3),phase=phase,case=a.case,private_evidence_root=str(out),scope='fresh own RC4/Q1B Node, fixed RC4 UI Controller fixture; no upgrade attempted',resources_after=resources(run))
  save('result.json',evidence);lib.write(run/(a.case+'-baseline-result.json'),evidence);print(json.dumps(dict(result=result,failure=failure,case=a.case)))
 return 0 if result=='pass'else 1
if __name__=='__main__':sys.exit(main())
