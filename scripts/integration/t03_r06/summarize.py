#!/usr/bin/env python3
"""Offline whitelisted evidence export; raw DTO/RPC/configuration stays private."""
import base64,collections,datetime,hashlib,json,os,pathlib,re,subprocess
from preflight import ROOT,COMMIT,ART,write,record_stage
ARTIFACT={name:hashlib.sha256((ART/name).read_bytes()).hexdigest() for name in ('meshstrata-controller','meshstrata-agent','mihomo')}
def read(p,default=None):return json.loads(p.read_text()) if p.exists() else default
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def issue(v):
 if not isinstance(v,dict):return None
 return {k:x for k,x in v.items() if (k=='code' and isinstance(x,str) and re.fullmatch('[A-Z][A-Z_0-9]{1,63}',x)) or (k=='path' and isinstance(x,str) and re.fullmatch(r'/[A-Za-z0-9_/-]{0,255}',x))}
def task(v):
 out={k:v[k] for k in ('id','kind','state','deadline','created_at') if k in v}
 out['nodes']=[]
 for n in v.get('nodes',[]):
  row={k:n[k] for k in ('node_id','target_revision','target_digest','applied','verification','rollback','cleanup','confirmed_at') if k in n};row['issue']=issue(n.get('issue'));out['nodes'].append(row)
 return out
def subscription(v):
 out={k:v[k] for k in ('id','revision','sync','revoked_at','expires_at','desired_revision','confirmed_revision') if k in v}
 out['entries']=[{k:e[k] for k in ('id','identity_id','generation','route','port','protocol','expires_at','revoked_at','sync','cleanup') if k in e} for e in v.get('entries',[])]
 out['operations']=[]
 for op in v.get('operations',[]):
  row={k:op[k] for k in ('id','node_id','task_id','cleanup_task_id','state','cleanup') if k in op};row['issue']=issue(op.get('issue'));out['operations'].append(row)
 return out
def runtime(proof):
 out=dict(active=[],ownedSockets=[],evidence_error=proof.get('evidence_error'))
 for proc in proof.get('active',[]):
  out['active'].append({k:proc[k] for k in ('pid','start','api_peer_pid','socket_fd_inodes','live_egress_names','path','sha256') if k in proc})
 pids={p['pid'] for p in out['active']}
 for proc in proof.get('owned_socket_snapshot',{}).get('managed_processes',[]):
  if proc['pid'] not in pids:continue
  out['ownedSockets'].append(dict(pid=proc['pid'],start=proc['start'],sockets=[dict(transport=x['transport'],port=int(x['local'].split(':')[1],16),state=x['state'],inode=x['inode']) for x in proc['sockets'] if x['state']=='0A' or x['transport'].startswith('udp')]))
 return out
def final_state(value):
 return dict(started=value['started'],ended=value['ended'],routes={k:{f:v[f] for f in ('pin','published','evidence_error') if f in v} for k,v in value['routes'].items()},routeHistory={k:dict(items=[{f:x[f] for f in ('draft','published','state','task_id') if f in x} for x in v.get('items',[])],hasMore=bool(v.get('next_cursor')),evidence_error=v.get('evidence_error')) for k,v in value.get('route_history',{}).items()},subscriptions={k:subscription(v) for k,v in value['subscriptions'].items()},tasks={k:task(v) for k,v in value['tasks'].items()},runtime={k:runtime(v) for k,v in value['runtime'].items()},limits='Only normal public route/history/subscription/task DTOs and owned Unix /proxies PID/FD/inode. Public API has no retiring-link reference projection; no SQL used. Startup configuration only provenance.')
addenda=read(ROOT/'.local/t03-r06-report-addenda.json',{})
phases=[]
entries=read(ROOT/'.local/t03-r06-index.json',[]);assert entries;record_stage(pathlib.Path(entries[0]['root']),'summarize.py')
for entry in entries:
 root=pathlib.Path(entry['root']);folder=root/entry['phase'];result=read(folder/'result.json',{});network=read(root/'network.json',{})
 item={k:entry[k] for k in ('phase','controller','scenario','result','started','ended','cleanup') if k in entry}
 item.update(productCommit=COMMIT,artifactSHA256=ARTIFACT,firstNode='B' if entry['controller']=='A' else 'A',platforms={x['host']:x['os'] for x in read(root/'preflight.json',[]) if 'os' in x},layout=result.get('layout',network.get('layout',entry['layout'])),rawRunnerResult=result.get('result','not_run'),privateEvidenceRoot=str(root),toolSHA256=result.get('tool_sha256',{}),checks=result.get('checks',[]),events=read(folder/'events.json',[]))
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
 item['finalStageEvidence']={p.stem.removeprefix('final-state-'):final_state(read(p)) for p in folder.glob('final-state-*.json')}
 item['topology']=read(folder/'topology.json')
 item['actualDeclaredNodePools']=[]
 for rpc in sorted(folder.glob('rpc-*-input.json')):
  raw=read(rpc)
  if raw.get('op')!='file' or not raw.get('path','').endswith('/agent.json'):continue
  cfg=json.loads(base64.b64decode(raw['data']));item['actualDeclaredNodePools'].append(dict(node=cfg['control']['node_id'],host='AB'[int(rpc.name.split('-')[1])],state=cfg['state_dir'],sockets=[dict(protocol=x['protocol'],transport=x['spec']['transport'],poolFirst=x['pool_first'],poolLast=x['pool_last'],pin=x['pin']) for x in cfg['runtime']['provisioning']['sockets']]))
 item['rawRequestBodyEvidenceIndex']=[dict(path=str(p),sha256=digest(p),bytes=p.stat().st_size) for p in sorted((folder/'http-private-requests').glob('*.json'))]
 item['rawResponseBodyEvidenceIndex']=[dict(path=str(p),sha256=digest(p),bytes=p.stat().st_size) for p in sorted((folder/'http-private-responses').glob('*.json'))]
 item['rawRequestBodyLimit']='Both new cases save complete private request bodies with actual idempotency keys and response bytes before strict assertions; public export contains only whitelist fields and file hashes.'
 if entry['scenario']=='history-prefix':item['topologyDescriptorLimit']='Raw topology.json inherited five-slot descriptor arrays; actualDeclaredNodePools and original40-probe network/owned socket evidence are authoritative. Actual product pools were original3 slots; raw descriptor retained.'
 item['safeSameNumberCoexistence']=[]
 for proof_path in folder.glob('original-prefix-runtime-*.json'):
  proof=read(proof_path);active={x['pid']:x for x in proof['active']}
  for proc in proof['owned_socket_snapshot']['managed_processes']:
   if proc['pid'] not in active:continue
   sockets=[dict(transport=x['transport'],port=29443,state=x['state'],inode=x['inode'],fd=[fd for fd,inode in active[proc['pid']]['socket_fd_inodes'].items() if inode==x['inode']]) for x in proc['sockets'] if int(x['local'].split(':')[1],16)==29443 and (x['state']=='0A' or x['transport'].startswith('udp'))]
   if not any(x['transport'].startswith('tcp') for x in sockets) or not any(x['transport'].startswith('udp') for x in sockets):continue
   declarations=[x for f in proof['files'] for x in f.get('ss_declarations',[])];assert declarations and all(x['udp'] is False for x in declarations)
   item['safeSameNumberCoexistence'].append(dict(pid=proc['pid'],start=proc['start'],apiPeerPID=active[proc['pid']]['api_peer_pid'],sockets=sockets,serializedSSDeclarationsAllExplicitUDPFalse=True,serializedSSDeclarationCount=len(declarations),provenanceOnly='Serialized files establish declarations; live forwarding plus owned PID/FD/inode and Unix peer establish actual transport/socket facts.',sourceSHA256=digest(proof_path)))

 item['routeArchiveReceipts']=[dict(started=x['started'],ended=x['ended'],status=x['status'],response={k:x['value'][k] for k in ('id','archived','cleanup') if k in x['value']}) for x in read(folder/'api-timeline.json',[]) if x['method']=='DELETE' and x['path'].startswith('/api/v1/routes/') and isinstance(x.get('value'),dict)]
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
 if item['sequenceCandidateProof']:item['sequenceCandidateProof'].pop('owned_socket_snapshot',None)
 item['runtimeSocketProofs']=[]
 for proof_path in sorted(list(folder.glob('*-active-runtime.json'))+list(folder.glob('original-prefix-runtime-*.json'))):
  proof=read(proof_path);active=proof.get('active',[]);pids={p['pid'] for p in active}
  sockets=[]
  for proc in proof.get('owned_socket_snapshot',{}).get('managed_processes',[]):
   if proc['pid'] not in pids:continue
   sockets.append(dict(pid=proc['pid'],start=proc['start'],sockets=[dict(transport=x['transport'],port=int(x['local'].split(':')[1],16),state=x['state'],inode=x['inode']) for x in proc['sockets'] if x['state']=='0A' or x['transport'].startswith('udp')]))
  item['runtimeSocketProofs'].append(dict(path=str(proof_path),sha256=digest(proof_path),liveUnixPeerProof=active,ownedSockets=sockets,serializedSSFiles=[dict(path=x['path'],sha256=x['sha256'],declarations=x['ss_declarations']) for x in proof['files'] if x.get('ss_declarations')],binding='Serialized files retain candidate/history provenance; live /proxies uses Unix SO_PEERCRED PID, sockets use that PID FD/inode. Startup -f is not a current-config assertion.'))
 item['oldRouteHistoryUnchangedProof']=dict(path=str(folder/'old-route-history-unchanged.json'),sha256=digest(folder/'old-route-history-unchanged.json')) if (folder/'old-route-history-unchanged.json').exists() else None
 item['sharingProof']=read(folder/'sharing-summary.json')
 item['fixtureReadiness']=[dict(label=p.stem,evidence=read(p),sha256=digest(p)) for p in sorted(folder.glob('fixture-*.json'))]
 item['offlinePendingSubscription']=subscription(read(folder/'offline-pending-subscription.json')) if (folder/'offline-pending-subscription.json').exists() else None
 restored=read(folder/'offline-restored-delete.json')
 item['offlineRestoredDelete']=dict(confirmed=subscription(restored['confirmed']),originalIntentStable=restored['original_task_identity_unchanged']) if restored else None
 if entry['scenario']=='sharing':item['firstNode']='A';item['firstNodeRole']='extra Ubuntu entry; ordinary Alpine middle; ordinary Ubuntu terminal'

 item['expiry']=read(folder/'expiry.json')
 item['releaseTimeline']=read(folder/'release-timeline.json')
 archive_events=[e for e in read(folder/'api-timeline.json',[]) if e['method']=='DELETE' and e['path'].startswith('/api/v1/routes/')]
 if archive_events and item['releaseTimeline']:
  event=archive_events[-1];release=item['releaseTimeline'];parse=lambda t:datetime.datetime.fromisoformat(t.replace('Z','+00:00'))
  receipt=event.get('response_received_at',event['ended'])
  item['archiveReceiptRebindMeasurement']=dict(lastArchiveRequestStarted=event['started'],lastArchiveResponseReceived=receipt,lastArchiveTraceEnded=event['ended'],firstRebindStarted=release.get('first_rebind_started'),boundSeconds=90,results=[dict(node=r['node'],host=r['host'],ports=r['ports'],reboundAt=r['rebound_at'],secondsFromReceipt=(parse(r['rebound_at'])-parse(receipt)).total_seconds(),conservativeSecondsFromRequestStart=(parse(r['rebound_at'])-parse(event['started'])).total_seconds()) for r in release['results']])
  assert all(r['conservativeSecondsFromRequestStart']<=90 for r in item['archiveReceiptRebindMeasurement']['results']),'conservative original budget exceeded'

 item['publicationReplays']=read(folder/'publication-replays.json',[])
 item['publicationRestartReplays']=read(folder/'publication-restart-replays.json',[])
 item['shortOfflineNewPin']=read(folder/'offline-new-pin.json')
 item['legitimateOldPinConflict']=read(folder/'legitimate-old-pin-conflict.json')
 item['clockSkew']=read(root/'clock-skew.json',[])
 item['kernelIdentityProofs']={label:read(folder/(label+'-identities.json')) for label in ('before-last-archive','after-rebind')}
 item['clientPlacement']=read(folder/'client-placement.json')
 item['lastReview']={k:v for k,v in read(folder/'last-review.json',{}).items() if k in ('pin',)}|{'blocking':[issue(x) for x in read(folder/'last-review.json',{}).get('blocking',[])]}
 item['lastRequestStart']=read(folder/'last-request-start.json')
 item['requestStarts']=read(folder/'request-starts.json')
 item['logScan']=read(root/'final-log-scan.json',[]);item['hostAudit']=read(root/'final-audit.json',[])
 item['finalOwnedPoolSockets']=[]
 for host_index in range(2):
  snapshot=read(folder/('snapshot-final-'+str(host_index)+'.json'),{})
  for proc in snapshot.get('managed_processes',[]):
   sockets=[dict(transport=x['transport'],port=int(x['local'].split(':')[1],16),state=x['state'],inode=x['inode']) for x in proc['sockets'] if (x['state']=='0A' or x['transport'].startswith('udp')) and int(x['local'].split(':')[1],16) in {28443,28444,28445,28446,28447,29443,29444,29445}]
   if sockets:item['finalOwnedPoolSockets'].append(dict(host='AB'[host_index],pid=proc['pid'],start=proc['start'],startupConfig=[a for a in proc['argv'] if a.endswith('.json')],sockets=sockets))
 item['hostPreservation']=read(root/'host-preservation.json',[])
 item['listenerIdentityComparison']=[]
 for i in range(2):
  a=read(root/('host-state-before-'+str(i)+'.json'),{});b=read(root/('host-state-after-'+str(i)+'.json'),{})
  select=lambda v:{pid:{k:p[k] for k in ('start','exe')} for pid,p in v.get('processes',{}).items()}
  item['listenerIdentityComparison'].append(dict(host='AB'[i],samePIDStartExecutable=select(a)==select(b),changedCommandSHA256PIDs=[pid for pid in a.get('processes',{}).keys()&b.get('processes',{}).keys() if a['processes'][pid]['command_sha256']!=b['processes'][pid]['command_sha256']]))
 item['stageToolManifests']=[dict(stage=read(p)['stage'],utc=read(p)['utc'],path=str(p),sha256=digest(p)) for p in sorted((root/'stage-tool-sha256').glob('*.json'))]
 indexed=[p for p in root.rglob('*') if p.is_file() and (p.name in ('result.json','error.txt','api-timeline.json','checks.json','events.json','expiry.json','sharing-summary.json','last-review.json','network.json','final-audit.json','final-log-scan.json','host-preservation.json','generated-session-secrets.json','tool-pre-execution-port-review.json','last-request-start.json','request-starts.json','client-placement.json') or p.name.startswith(('task-final-','subscription-final-','reconnect-','immutable-task-','cleanup-','observation-safe-','artifact-','seed-','original-prefix-','fixture-','offline-','http-active-','socks5-active-','final-state-')))]
 item['privateEvidenceIndex']=[dict(path=str(p),sha256=digest(p),bytes=p.stat().st_size) for p in sorted(indexed)]
 phases.append(item)
counts=collections.Counter(p['result'] for p in phases)
originals=read(ROOT/'.local/t03-r06-original-sha256.json');assert all(digest(ROOT/k)==v for k,v in originals.items())
value=dict(schemaVersion=1,date='2026-11-25',timezone='Asia/Shanghai',session=os.environ.get('CODEX_THREAD_ID',os.environ.get('CODEX_SESSION_ID','not independently available')),requestedModel='GPT-6.1 Sol / High; no independent runtime model inspection available',productCommit=COMMIT,reportCommitBinding='The Git commit containing this report, final reply, and private delivery.json; separate from product commit; retained locally without push',branch='codex/bootstrap-controller-agent',phaseCounts=dict(counts),rawRunnerCounts=dict(collections.Counter(p['rawRunnerResult'] for p in phases)),artifactSHA256=ARTIFACT,limitsSeconds=dict(coldInventory=55,reconnectInventory=55,routeReview=50,observationTotal=30,clientTCP=24,publicationConfirmationCleanup=90,offlineExpiryRefusal=12),layouts=dict(sharing='ordinary TCP28443-28445 / Hy2 UDP28446; extra Ubuntu only SS2022 declared, TCP29443-29445; two internal ports per regular node and three ingress identities suffice',focused='ordinary TCP28443-28445 / Hy2 UDP28446; one node per case',original='ordinary TCP28443-28445 / Hy2 UDP28446; extra Ubuntu all protocols29443-29445; original R01 r09 order',five_slot='ordinary TCP28443-28447 / dedicated Hy2 UDP28446; extra Ubuntu TCP29444-29445 / dedicated Hy2 UDP29443; five regular TCP slots and two extra TCP slots'),phases=phases,originalReportsSHA256=originals,finalToolSHA256={str(p.relative_to(ROOT)):digest(p) for p in pathlib.Path(__file__).parent.glob('*') if p.is_file()},artifactSeed=read(ROOT/'.local/t03-r06-artifact-seed.json'),completedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
value['globalHostPreservation']=[]
if phases:
 first=pathlib.Path(phases[0]['privateEvidenceRoot']);last=pathlib.Path(phases[-1]['privateEvidenceRoot'])
 for i in range(2):
  a=read(first/('host-state-before-'+str(i)+'.json'),{});b=read(last/('host-state-after-'+str(i)+'.json'),{})
  identities=lambda v:{pid:{k:p[k] for k in ('start','exe')} for pid,p in v.get('processes',{}).items()}
  value['globalHostPreservation'].append(dict(host='AB'[i],listenerPIDStartExecutableUnchanged=identities(a)==identities(b),routeUnchanged=a.get('route_sha256')==b.get('route_sha256'),resolverUnchanged=a.get('resolver_sha256')==b.get('resolver_sha256'),runningServicesUnchanged=a.get('services_sha256')==b.get('services_sha256'),originalListenerCount=phases[0]['hostAudit'][i]['before_listener_count'] if phases[0]['hostAudit'] else None,finalListenerCount=phases[-1]['hostAudit'][i]['after_listener_count'] if phases[-1]['hostAudit'] else None,oomKillBefore=phases[0]['hostAudit'][i]['oom_kill_before'] if phases[0]['hostAudit'] else None,oomKillAfter=phases[-1]['hostAudit'][i]['oom_kill_after'] if phases[-1]['hostAudit'] else None))
value.update(read(ROOT/'.local/t03-r06-report-addenda.json',{}))
write(ROOT/'documents/backend-delivery/T03-R06-evidence.json',value)
print(json.dumps(dict(phases=len(phases),counts=dict(counts),originalReportsUnchanged=True)))
