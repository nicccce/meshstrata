#!/usr/bin/env python3
"""Offline whitelisted evidence export; raw DTO/RPC/configuration stays private."""
import collections,datetime,hashlib,json,pathlib,re,subprocess
from preflight import ROOT,COMMIT,ART,write
ARTIFACT={name:hashlib.sha256((ART/name).read_bytes()).hexdigest() for name in ('meshstrata-controller','meshstrata-agent','mihomo')}
def read(p,default=None):return json.loads(p.read_text()) if p.exists() else default
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def issue(v):
 if not isinstance(v,dict):return None
 return {k:x for k,x in v.items() if k=='code' and isinstance(x,str) and re.fullmatch('[A-Z][A-Z_0-9]{1,63}',x)}
def task(v):
 out={k:v[k] for k in ('id','kind','state','deadline','created_at') if k in v}
 out['nodes']=[]
 for n in v.get('nodes',[]):
  row={k:n[k] for k in ('node_id','target_revision','target_digest','applied','verification','rollback','cleanup','confirmed_at') if k in n};row['issue']=issue(n.get('issue'));out['nodes'].append(row)
 return out
def subscription(v):
 out={k:v[k] for k in ('id','revision','sync','deleted_at','expires_at') if k in v}
 out['operations']=[]
 for op in v.get('operations',[]):
  row={k:op[k] for k in ('id','node_id','task_id','cleanup_task_id','state','cleanup') if k in op};row['issue']=issue(op.get('issue'));out['operations'].append(row)
 return out
addenda=read(ROOT/'.local/t03-r02-report-addenda.json',{})
phases=[]
for entry in read(ROOT/'.local/t03-r02-index.json',[]):
 root=pathlib.Path(entry['root']);folder=root/entry['phase'];result=read(folder/'result.json',{});network=read(root/'network.json',{})
 item={k:entry[k] for k in ('phase','controller','scenario','result','started','ended','cleanup') if k in entry}
 item.update(productCommit=COMMIT,artifactSHA256=ARTIFACT,firstNode='B' if entry['controller']=='A' else 'A',platforms={'A':'Ubuntu 24.04.1 LTS','B':'Alpine 3.23.7'},layout=result.get('layout',network.get('layout',entry['layout'])),rawRunnerResult=result.get('result','not_run'),privateEvidenceRoot=str(root),toolSHA256=result.get('tool_sha256',{}),checks=result.get('checks',[]),events=read(folder/'events.json',[]))
 override=addenda.get('acceptancePhaseClassifications',{}).get(entry['phase'],{})
 if override:item['result']=override['status'];item['classificationReason']=override['reason']
 item['exceptionType']=result.get('error_type')
 item['network']=dict(result=network.get('result'),probes=sum(len(r['probes']) for r in network.get('rows',[])),failures=[dict(source=r['source'],destination=r['destination'],transport=p['transport'],port=p['port'],error=p.get('error')) for r in network.get('rows',[]) for p in r['probes'] if not p['pass_']])
 item['observations']=[]
 for p in folder.glob('*-current.json'):
  value=read(p);detail=value['detail'];obs=detail['observation'];item['observations'].append(dict(kind=p.name.removesuffix('-current.json'),elapsedSeconds=value['elapsed_seconds'],boundSeconds=30,targetPin=detail['pin'],nodeID=detail['node_id'],observation={k:obs[k] for k in ('scope','business_udp','node_revision','dns','target','observed_at','expires_at','current') if k in obs},independentCanary=value['canary'],authenticationCounters={'before':value['before'],'after':value['after']}))
 item['safeObservationTimeline']=read(folder/'observation-safe-timeline.json',[])
 item['safeFinalTasks']=[task(read(p)) for p in folder.glob('task-final-*.json')]
 item['safeFinalSubscriptions']=[subscription(read(p)) for p in folder.glob('subscription-final-*.json')]
 item['safeFinalTargets']=[{k:v[k] for k in ('pin','node_id','verification') if k in v}|{'type':v.get('target',{}).get('type'),'observation':{k:x for k,x in (v.get('observation') or {}).items() if k in ('node_revision','dns','target','observed_at','expires_at','current','business_udp')}} for v in [read(p) for p in folder.glob('target-final-*.json')]]
 item['safeFinalPreparations']=[{k:v[k] for k in ('node_id','revision','prepared_revision') if k in v}|{'dnsPin':v.get('dns',{}).get('pin'),'observation':{k:x for k,x in (v.get('observation') or {}).items() if k in ('revision','observed_at','expires_at','current')}} for v in [read(p) for p in folder.glob('preparation-final-node_*.json')]]
 item['safeAPITimeline']=[]
 if item['rawRunnerResult']=='fail':
  for event in read(folder/'api-timeline.json',[]):
   v=event.get('value') or {};row={k:event[k] for k in ('started','ended','method','path','status','request_binding') if k in event}
   if isinstance(v,dict):
    row['response']={k:v[k] for k in ('id','node_id','task_id','pin','sync','state','verification','deleted_at') if k in v}
    row['error']=issue(v.get('error'))
   item['safeAPITimeline'].append(row)

 item['reconnect']={name:{k:v for k,v in read(folder/('reconnect-'+name+'.json'),{}).items() if k in ('revision','observed_at','expires_at','current')} for name in ('before','after')}
 item['restartImmutableFacts']={name:read(folder/('immutable-task-'+name+'.json')) for name in ('before','after')}
 item['sequenceCandidateProof']=read(folder/'sequence-candidate-pins.json')
 item['oldRouteHistoryUnchangedProof']=dict(path=str(folder/'old-route-history-unchanged.json'),sha256=digest(folder/'old-route-history-unchanged.json')) if (folder/'old-route-history-unchanged.json').exists() else None
 item['sharingProof']=read(folder/'sharing-summary.json')
 item['expiry']=read(folder/'expiry.json')
 item['logScan']=read(root/'final-log-scan.json',[]);item['hostAudit']=read(root/'final-audit.json',[])
 item['hostPreservation']=read(root/'host-preservation.json',[])
 item['listenerIdentityComparison']=[]
 for i in range(2):
  a=read(root/('host-state-before-'+str(i)+'.json'),{});b=read(root/('host-state-after-'+str(i)+'.json'),{})
  select=lambda v:{pid:{k:p[k] for k in ('start','exe')} for pid,p in v.get('processes',{}).items()}
  item['listenerIdentityComparison'].append(dict(host='AB'[i],samePIDStartExecutable=select(a)==select(b),changedCommandSHA256PIDs=[pid for pid in a.get('processes',{}).keys()&b.get('processes',{}).keys() if a['processes'][pid]['command_sha256']!=b['processes'][pid]['command_sha256']]))
 item['stageToolManifests']=[dict(stage=read(p)['stage'],utc=read(p)['utc'],path=str(p),sha256=digest(p)) for p in sorted((root/'stage-tool-sha256').glob('*.json'))]
 indexed=[p for p in root.rglob('*') if p.is_file() and (p.name in ('result.json','error.txt','api-timeline.json','checks.json','events.json','expiry.json','sharing-summary.json','last-review.json','network.json','final-audit.json','final-log-scan.json','host-preservation.json','generated-session-secrets.json','tool-pre-execution-port-review.json') or p.name.startswith(('task-final-','subscription-final-','reconnect-','immutable-task-','cleanup-','observation-safe-','artifact-','seed-')))]
 item['privateEvidenceIndex']=[dict(path=str(p),sha256=digest(p),bytes=p.stat().st_size) for p in sorted(indexed)]
 phases.append(item)
counts=collections.Counter(p['result'] for p in phases)
originals={name:digest(ROOT/'documents/backend-delivery'/name) for name in ('T03.md','T03-evidence.json','R03.md','R03-evidence.json','T03-R01.md','T03-R01-evidence.json','R04.md','R04-evidence.json')}
expected=read(ROOT/'documents/backend-delivery/R04-evidence.json')['originalReportsSHA256'];assert all(originals[k]==v for k,v in expected.items())
value=dict(schemaVersion=1,date='2026-11-23',timezone='Asia/Shanghai',session='01a2073e-898c-7140-ad3f-4cbe9e65c272',requestedModel='GPT-6.1 Sol / High; no independent runtime model inspection available',productCommit=COMMIT,reportCommitBinding='The Git commit containing this report, final reply, and private delivery.json; separate from product commit; retained locally without push',branch='codex/bootstrap-controller-agent',phaseCounts=dict(counts),rawRunnerCounts=dict(collections.Counter(p['rawRunnerResult'] for p in phases)),artifactSHA256=ARTIFACT,limitsSeconds=dict(coldInventory=55,reconnectInventory=55,routeReview=50,observationTotal=30,clientTCP=24,publicationConfirmationCleanup=90,offlineExpiryRefusal=12),layouts=dict(sharing='ordinary TCP28443-28445 / Hy2 UDP28446; extra Ubuntu only SS2022 declared, TCP29443-29445; two internal ports per regular node and three ingress identities suffice',focused='ordinary TCP28443-28445 / Hy2 UDP28446; one node per case',original='ordinary TCP28443-28445 / Hy2 UDP28446; extra Ubuntu all protocols29443-29445; original R01 r09 order',expanded='ordinary TCP28447-28455 / dedicated Hy2 UDP28446; extra Ubuntu TCP29444-29452 / dedicated Hy2 UDP29443; nine TCP slots each'),phases=phases,originalReportsSHA256=originals,finalToolSHA256={str(p.relative_to(ROOT)):digest(p) for p in pathlib.Path(__file__).parent.glob('*') if p.is_file()},artifactSeed=read(ROOT/'.local/t03-r02-artifact-seed.json'),initialSandboxPreflight=dict(privateRoot=str(ROOT/'.local/meshstrata-t03-r02-20261123-071342'),result='local socket permission denied; neither host contacted; authorized escalation used fresh root'),completedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
value['globalHostPreservation']=[]
if phases:
 first=pathlib.Path(phases[0]['privateEvidenceRoot']);last=pathlib.Path(phases[-1]['privateEvidenceRoot'])
 for i in range(2):
  a=read(first/('host-state-before-'+str(i)+'.json'),{});b=read(last/('host-state-after-'+str(i)+'.json'),{})
  identities=lambda v:{pid:{k:p[k] for k in ('start','exe')} for pid,p in v.get('processes',{}).items()}
  value['globalHostPreservation'].append(dict(host='AB'[i],listenerPIDStartExecutableUnchanged=identities(a)==identities(b),routeUnchanged=a.get('route_sha256')==b.get('route_sha256'),resolverUnchanged=a.get('resolver_sha256')==b.get('resolver_sha256'),runningServicesUnchanged=a.get('services_sha256')==b.get('services_sha256'),originalListenerCount=phases[0]['hostAudit'][i]['before_listener_count'] if phases[0]['hostAudit'] else None,finalListenerCount=phases[-1]['hostAudit'][i]['after_listener_count'] if phases[-1]['hostAudit'] else None,oomKillBefore=phases[0]['hostAudit'][i]['oom_kill_before'] if phases[0]['hostAudit'] else None,oomKillAfter=phases[-1]['hostAudit'][i]['oom_kill_after'] if phases[-1]['hostAudit'] else None))
value.update(read(ROOT/'.local/t03-r02-report-addenda.json',{}))
write(ROOT/'documents/backend-delivery/T03-R02-evidence.json',value)
print(json.dumps(dict(phases=len(phases),counts=dict(counts),originalReportsUnchanged=True)))
