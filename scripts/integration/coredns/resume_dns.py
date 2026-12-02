#!/usr/bin/env python3
"""Reuse authenticated creation/download prefix; no new node/control lifecycle test."""
import argparse,contextlib,json,os,secrets,socket,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,budget
from fixtures import Recorder,Zone,start
from journey import Run,Owned,certs,cmd,lib,PKG,PINS,sha
p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run,ram=owned(a.run);source=a.source.resolve();out=a.output.resolve();assert source.parent==ram and out.parent==ram and not out.exists();os.umask(0o077);out.mkdir(mode=0o700);prefix=json.loads((source/'result.json').read_text());assert prefix['pins']==PINS and prefix['proof']['subscription_download']['http']==200;assert sha(source/'full-subscription.json')==prefix['proof']['subscription_download']['full_sha256'];pid,_=target(run,'server');assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net');tag=prefix['tag'];zone=Zone(tag,Recorder(out/'resolver-observations.jsonl'));record=zone.record;r=Run(source,run,zone);servers=[];events=[];proof={'original_prefix':str(source/'result.json'),'original_full_sha256':sha(source/'full-subscription.json'),'doh_hostname_input':prefix['proof']['doh_hostname_input']};started=time.monotonic();phase='fixture_ca_fix';result='fail';failure=None

def event(step,**kw):events.append(dict(step=step,seconds=round(time.monotonic()-started,3),**kw));lib.write(out/'events.json',events);print(step,flush=True)
def observed(name,role):return[x for x in record.items if x['kind']=='dns'and x['qname']==name and x['resolver']==role]
def probe(name,label,udp=False,dns_only=False):
 path=out/(label+'.json');argv=['python3','-B',str(Path(__file__).with_name('client_probe.py')),name,'--ca',str(out/'certs/good-ca.pem'),'--tag',tag,'--output',str(path)]+(['--udp']if udp else[])+(['--dns-only','--qtype','16']if dns_only else[]);v=subprocess.run(cmd(run,'client',*argv),capture_output=True,timeout=45);lib.write(out/(label+'.stderr'),v.stderr);assert path.exists(),'application result absent';return json.loads(path.read_text())
try:
 budget(run);contexts=certs(out/'certs');proof['test_ca_sha256']=sha(out/'certs/good-ca.pem');servers=start(zone,contexts,record);cover=lib.TCP(('10.86.10.90',443),lib.Reality);cover.context=contexts['good'];echo=lib.TCP(('10.86.10.80',9001),lib.Echo)
 for s in(cover,echo):threading.Thread(target=s.serve_forever,daemon=True).start();servers.append(s)
 phase='same_ordinary_controller_agents';r.ccfg=source/'controller.json';cfg=json.loads(r.ccfg.read_text());r.origin=cfg['secure']['public_origin'];r.node_origin=cfg['secure']['controller_url'];r.http=lib.HTTP(r.origin,source/'controller-keys/web-ca.pem');r.cp=r.launch(r.controller,r.ccfg,'controller-dns-resume-'+str(time.time_ns()));lib.wait_for(lambda:r.http.api('GET','/readyz'),45)
 for index in(0,1):
  path=source/('a'+str(index))/'agent.json';cfg=json.loads(path.read_text());process=r.launch(r.agent,path,'agent-dns-resume-'+str(index)+'-'+str(time.time_ns()));r.agents.append(dict(id=cfg['control']['node_id'],path=path,cfg=cfg,process=process))
  def healthy():
   q=subprocess.run(cmd(run,'server',r.agent,'healthcheck','-config',path),capture_output=True,timeout=12);return q.returncode==0
  lib.wait_for(healthy,45)
 event('same_signed_controller_two_agents_and_downloaded_config_reused_without_new_identity')
 phase='actual_original_full_configuration';folder=out/'native';folder.mkdir(mode=0o700);env={k:v for k,v in os.environ.items()if'proxy'not in k.lower()};env['SSL_CERT_FILE']=str(out/'certs/good-ca.pem');client=Owned(cmd(run,'client',r.mihomo,'-d',folder,'-f',source/'full-subscription.json'),out/'native.log',env=env);r.processes.append(client)
 def ready():
  if client.p.poll()is not None:raise RuntimeError('original native kernel config exited')
  q=subprocess.run(command(run,'client','ip','-j','link','show'),capture_output=True,timeout=5);return any(x['ifname']not in('lo','dns-c0')for x in json.loads(q.stdout))
 lib.wait_for(ready,25);event('original_full_default_TUN_loaded_file_unchanged')
 phase='normal_domain_dns_https';name='ok2-'+tag+'.business.core.test';data=probe(name,'normal-dns-https');proof['normal']=data;assert data['status']=='https_expected_response','real DNS/HTTPS did not complete';assert observed(zone.proxy,'bootstrap');assert observed(name,'business-doh')or observed(name,'exit-dns');assert not observed(name,'bootstrap');origins=[x for x in record.items if x['kind']=='https_origin'and x['host']==name];assert origins and all(x['peer']!='10.86.10.10'for x in origins);proof['normal_resolution_sources']={role:len(observed(name,role))for role in('bootstrap','business-doh','exit-dns','ingress-dns')};event('normal_proxy_bootstrap_and_exit_resolved_business_HTTPS',sources=proof['normal_resolution_sources'])
 phase='encrypted_dns_actual_path';txt='txt2-'+tag+'.business.core.test';data=probe(txt,'encrypted-dns-txt',dns_only=True);proof['encrypted_dns']=data;assert data['status']=='dns_expected_response'and observed(txt,'business-doh');assert all(x['peer']!='10.86.10.10'for x in observed(txt,'business-doh'));assert not observed(txt,'bootstrap');event('native_business_DoH_query_through_exit_verified',peers=sorted({x['peer']for x in observed(txt,'business-doh')}))
 phase='exit_DNS_failure_no_fallback';bad='fail2-'+tag+'.business.core.test';zone.fail_names.add(bad);data=probe(bad,'exit-servfail');proof['exit_servfail']=data;assert data['status']=='fail'and observed(bad,'exit-dns');assert not observed(bad,'bootstrap')and not any(x['kind']=='https_origin'and x['host']==bad for x in record.items);control='afterfail2-'+tag+'.business.core.test';assert probe(control,'after-exit-servfail')['status']=='https_expected_response';event('exit_DNS_SERVFAIL_fails_business_HTTPS_without_bootstrap_fallback_then_recovers')
 phase='encrypted_DNS_SERVFAIL';bad='txtfail2-'+tag+'.business.core.test';zone.fail_names.add(bad);data=probe(bad,'doh-servfail',dns_only=True);proof['doh_servfail']=data;assert data['status']=='fail'and observed(bad,'business-doh')and not observed(bad,'bootstrap');event('native_DoH_SERVFAIL_denied_without_plaintext_fallback')
 phase='encrypted_DNS_certificate_failure';doh=next(x for x in servers if getattr(x,'role',None)=='business-doh');doh.cert_mode='bad';bad='badca2-'+tag+'.business.core.test';data=probe(bad,'wrong-dns-ca',dns_only=True);proof['wrong_dns_ca']=data;assert data['status']=='fail';assert any(x['kind']=='tls_accept'and x['role']=='business-doh'and x['cert_mode']=='bad'for x in record.items);assert not observed(bad,'bootstrap');doh.cert_mode='good';control='afterca2-'+tag+'.business.core.test';data=probe(control,'after-doh-ca-restored',dns_only=True);assert data['status']=='dns_expected_response';proof['ca_restored']=data;assert probe('final2-'+tag+'.business.core.test','final-https')['status']=='https_expected_response';event('untrusted_DoH_CA_rejected_good_CA_recovery_config_file_unchanged')
 phase='default_business_UDP';data=probe(name,'default-udp',udp=True);proof['default_udp']=data;lines=(out/'native.log').read_text(errors='replace').splitlines();denied=any('UDP'in x and'REJECT'in x and'9000'in x for x in lines);proof['default_udp']['policy_log_observed']=denied;proof['default_udp']['classification']='explicit_policy_rejection'if data['status']=='udp_no_response'and denied else'pending_attribution';event('default_business_UDP_observed',classification=proof['default_udp']['classification'])
 assert sha(source/'full-subscription.json')==proof['original_full_sha256'];proof['config_file_unchanged']=True;result='pass_supported_DNS_paths_with_DoH_hostname_input_boundary';phase='complete'
except BaseException as exc:failure=dict(phase=phase,type=type(exc).__name__,message=str(exc)[:240]);lib.write(out/'private-traceback.txt',traceback.format_exc())
finally:
 try:r.close();proof['own_product_processes_stopped']=True
 except BaseException as exc:proof['cleanup_error_type']=type(exc).__name__;result='fail'
 for s in servers:s.shutdown();s.server_close()
 data=dict(result=result,phase=phase,failure=failure,proof=proof,events=events,pins=PINS,tag=tag,private_output=str(out),seconds=round(time.monotonic()-started,3),budget=budget(run));lib.write(out/'result.json',data);lib.write(run/(out.name+'-result.json'),data);print(json.dumps(dict(result=result,phase=phase,failure=failure)))
sys.exit(0 if result!='fail'else 1)
