#!/usr/bin/env python3
"""Recreate only the original approved loopback verification endpoints."""
import argparse,contextlib,json,os,socketserver,ssl,subprocess,sys,threading
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,target,command
p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');a=p.parse_args();run=a.run.resolve();pid,root,meta=target(run,a.case)
assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net'),'own network namespace required'
cfg=json.loads((root/'etc/meshstrata-node/agent.json').read_text());choices=cfg['runtime']['setup']['choices'];canary=choices['canary'];dest_host,dest_port=choices['reality_destination'].rsplit(':',1);assert canary['host']==dest_host=='127.0.0.1'
folder=run/(a.case+'-loopback-canary');assert not folder.exists();folder.mkdir(mode=0o700)
subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',str(folder/'key.pem'),'-out',str(folder/'cert.pem'),'-days','1','-subj','/CN=test.local','-addext','basicConstraints=critical,CA:FALSE','-addext','subjectAltName=DNS:test.local'],capture_output=True,check=True,timeout=20)
class TCP(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True
class Echo(socketserver.BaseRequestHandler):
 def handle(self):
  self.request.settimeout(8)
  with contextlib.suppress(OSError):
   while b:=self.request.recv(512):self.request.sendall(b)
class Reality(socketserver.BaseRequestHandler):
 def handle(self):
  self.request.settimeout(3)
  with contextlib.suppress(OSError,ssl.SSLError):
   with self.server.context.wrap_socket(self.request,server_side=True):pass
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(folder/'cert.pem',folder/'key.pem')
echo=TCP(('127.0.0.1',canary['port']),Echo);reality=TCP((dest_host,int(dest_port)),Reality);reality.context=ctx
for s in [echo,reality]:threading.Thread(target=s.serve_forever,daemon=True).start()
try:
 # Cleanup uses the same Node user as the genuine OpenRC stop_post, after the
 # explicit bounded diagnostic. No managed config or account file is edited.
 q=subprocess.run(command(run,a.case,'su','-s','/bin/sh','meshstrata-node','-c','exec /opt/meshstrata-node/meshstrata-agent stop-runtime -config /etc/meshstrata-node/agent.json'),capture_output=True,timeout=30)
 (folder/'cleanup.stdout').write_bytes(q.stdout);(folder/'cleanup.stderr').write_bytes(q.stderr)
 p=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('probe.py')),str(run),a.case,'--label','probe-with-canaries'],timeout=220)
 (folder/'scope.json').write_text(json.dumps(dict(original_approved_canary=canary,original_approved_reality_destination=choices['reality_destination'],original_managed_configuration_unmodified=True,only_new_loopback_network=True,no_controller_or_external_business_claim=True,old_runtime_cleanup_exit=q.returncode,probe_exit=p.returncode),indent=2));sys.exit(p.returncode)
finally:
 for s in [echo,reality]:s.shutdown();s.server_close()
