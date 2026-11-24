#!/usr/bin/env python3
"""Write the factual R05 test report and append-only status updates; no remote work."""
import base64,collections,datetime,hashlib,json,pathlib,re,subprocess,sys
from preflight import ROOT,COMMIT,record_stage,write

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def main():
 evidence=ROOT/'documents/backend-delivery/T03-R05-evidence.json';value=read(evidence);phases=value['phases'];assert len(phases)==5
 a,b,c,d,e=phases;assert [p['result'] for p in phases]==['fail','pass','pass','fail','pass']
 first=pathlib.Path(a['privateEvidenceRoot']);prep=ROOT/'.local/t03-r05-tool-preparation';record_stage(first,'report.py')
 counts={k:sum(p['result']==k for p in phases) for k in ('pass','fail','blocked','not_run')}
 value.update(overall='partial:3 pass/2 fail; A fixture exits remained stopped before cleanup, D premature archive hit valid guard; no complete T03 acceptance',executionDate='2026-11-25',reportDate='2026-11-25',session='01a20f10-4e3b-7b82-bde7-9cfb43ff0fc8',sessionIDSource='CODEX_THREAD_ID and CODEX_SESSION_ID agree',caseCounts=counts,stage4Eligible=False,stage4Started=False,reportBaseCommit=COMMIT)
 value['scope']=dict(independentNewStates=5,productAttemptsPerState=1,serial=True,productEdits=False,productBuild=False,businessSQL=False,receiptOrObservationInjection=False,worktree=False,newChat=False,subagent=False,crossChatMessages=False,push=False)
 value['artifactVerification']=dict(beforeTransfer='Each case local9 SHA plus authorized3 binary digests, COMMIT and actual full dual-CLI version JSON',afterTransfer='Both hosts9 SHA and actual full dual-CLI commits plus fixed Mihomo version',beforeRemoval='Both hosts9 SHA, COMMIT and actual full dual-CLI versions; final local verification separate',seedCreated=False,rebuild=False)
 value['environment']=dict(A=dict(os='Ubuntu24.04.1 LTS',init='systemd',memoryKiB=4009844),B=dict(os='Alpine Linux v3.23',init='OpenRC',memoryKiB=445420),formalPlatforms=['Ubuntu','Alpine'],clientHost='A / Ubuntu',thirdNodeAlwaysUbuntu=True,atMostOneAlpineNodeKernel=True,alpineStateUnderRootNotTmpfs=True,hostNetworkDNSFirewallClockSSHChanged=False,persistentServicesInstalled=False)
 value['executionWindow']=dict(started=a['started'],ended=e['ended'],timestamps='UTC; execution/report date Asia/Shanghai')
 value['network']=dict(requiredProbes=sum(p['network']['probes'] for p in phases),perCase=[dict(case=p['phase'],probes=p['network']['probes'],result=p['network']['result']) for p in phases],retries=0,additionalPortRange=False)
 for p in phases:
  subs=p['safeFinalSubscriptions'];ops=[o for s in subs for o in s['operations']]
  p['actualFinalCounts']=dict(subscriptions=len(subs),revokedSubscriptions=sum(bool(s.get('revoked_at')) for s in subs),revokedEntries=sum(bool(x.get('revoked_at')) for s in subs for x in s['entries']),operations=len(ops),cleanupConfirmedOperations=sum(o['cleanup']=='confirmed' for o in ops),routeArchiveReceipts=len(p['routeArchiveReceipts']),taskStates=dict(collections.Counter(t.get('state') for t in p['safeFinalTasks'])))
  p['internalCleanupStages']=dict(collections.Counter(x['message'] for x in p['safeObservationTimeline'] if x['message'].startswith('Internal cleanup')))
  p['publicationRaceLimit']='Ordinary HTTP replays and a live production worker; exact overlap/first-lookup race was not deliberately scheduled. R06 deterministic component evidence remains separate.'
  if p['expiry']:
   sub=next(s for s in subs if s.get('expires_at')==p['expiry']['expires_at']);check=next(x for x in p['checks'] if x['id']=='delete-cleanup-'+sub['id'])
   p['offlineExpiryCleanup']=dict(subscriptionID=sub['id'],deleteCheck=check,otherIdentityRetainedStreamContinued=True,actualExpiresAt=p['expiry']['expires_at'],clockMeasurementLimit='Startup SSH RTT offset interval, no clock modification; no expiry+1 delay')
 a['dependentNotRun']=['remaining active SOCKS5 identity cleanup','all-route archive','full-history final three-node rebind','post-cleanup checkpoint/Agent restart']
 d['dependentNotRun']=['two-second held-port/stream assertion','normal entry recovery after pending DELETE','new-Pin physical release','one-identity protection after reference removal','last-reference full-pool rebind','post-cleanup Agent restart']
 for p in (b,c,e):p['dependentNotRun']=[]
 afailed=[t for t in a['safeFinalTasks'] if t.get('state')=='failed'];assert afailed
 droot=pathlib.Path(d['privateEvidenceRoot'])/d['phase'];error=read(droot/'error.txt');assert 'DEPENDENCY_IN_USE' in error and 'HTTP status 409' in error
 request=next(x for x in reversed(d['requestStarts']) if x['method']=='DELETE' and x['path'].startswith('/api/v1/routes/'))
 value['failureFacts']=[dict(case=a['phase'],id='T03-R05-H01',result='fail',stage='concentrated subscription cleanup after fixture exits permanently stopped',elapsedSeconds=next(x['elapsed_seconds'] for x in a['checks'] if x['result']=='fail'),boundSeconds=90,tasks=afailed,interpretation='Applied cleanup failed verification while selected auxiliary exits were left down; missing fixture recovery is a harness gap. No same-history recovered observation exists, so unique product root cause is not inferred.',productStageExecuted=True,productReplay=False),dict(case=d['phase'],id='T03-R05-H03',result='fail',stage='route archive before offline-entry DELETE cleanup confirmed',httpStatus=409,code='DEPENDENCY_IN_USE',requestStart=request,errorEvidence=dict(path=str(droot/'error.txt'),sha256=digest(droot/'error.txt')),responseLimit='Original HTTP helper raised before timeline response append; actual error/result preserved in private exception. No response timestamp reconstructed.',interpretation='Valid product reference guard; helper sequence violated cleanup precondition. Third subscription download/forwarding already succeeded.',productStageExecuted=True,productReplay=False)]
 value['deliveryScanScopeExtension']=dict(preliminaryPatterns=730,finalPatterns=1102,files=24,preliminarySource='Actual stage source snapshots retained',preliminaryResultLimit='Concise result retained in tool transcript; private preliminary output replaced by final scan, not reconstructed',productReplay=False)
 value['helperIssues']=[dict(id='T03-R05-H01',status='fail_preserved',correction='B/C restore identical fixture endpoint/auth and prove forwarding before concentrated cleanup; A not replayed'),dict(id='T03-R05-H02',status='descriptor_error_actual_original_pools_pass',correction='C raw descriptor retained; actualDeclaredNodePools derives real captured Agent configs/preparation,40 probes and socket facts'),dict(id='T03-R05-H03',status='fail_preserved_corrected_branch_not_remotely_retested',correction='Final ci0 code waits entry cleanup before archive; D not replayed. E ci1 valid ordering exercised.'),dict(id='offline-tool-preparation',status='corrected_before_affected_product_stage',items=['git ls-files Unicode quoting changed to NUL','selfcheck run-module alias fixed','sharing helper extra parenthesis rejected by AST and fixed']),dict(id='request-capture-limit',status='explicit_limit',detail='A/B preserve full Pin/expected_revision/start/result/exact replay but not random key raw values; C/D/E retain full private request bodies; E also stores raw HTTP responses before strict status rejection')]
 value['issueMapping']=[
 dict(id='R06-P01',status='positive_both_platforms_different_history_scope_full_forward_open',evidence=['B complete retained reverse history with Alpine middle siblings','C original-prefix Ubuntu middle siblings','E Alpine sender offline holds Ubuntu downstream, recovery17.144031s'],limit='A forward complete-history final release not reached; prefix/shared positive cannot replace it; local deterministic senders/Origin/sibling coverage remains R06'),
 dict(id='R06-P02',status='original_blocked_positions_reached_no_unexpected_publication409',evidence=['C fourth Hy2 admission and original same-number HTTP path','D/E new full policy Pin third subscription HTTPS download and actual forwarding','D/E explicit user edit old Pin409 then explicit new Pin publish','same request/task replay; B8/D1/E1 durable intents after Controller restart'],limit='Original r07/r10 unique retrospective cause remains unproven; exact HTTP/worker overlap not scheduled remotely; R06 deterministic race remains separate'),
 dict(id='R03-L01',status='core_both_directions_positive_full_acceptance_open',detail='A/B full lifecycle, exact original subscription task/digest, offline expiry and restored delete pass; B final release pass; A fixture-failure prevents uninterrupted forward final acceptance'),
 dict(id='T03-R03-F02',status='ubuntu_prefix_siblings_positive_original_full_history_not_closed',detail='C Ubuntu middle multiple internal siblings release live; A full forward final archive/rebind not_run'),
 dict(id='T03-R04-F01',status='current_reverse_full_history_pass_old_failure_preserved',detail='B all11 subscriptions/entries revoked,15 cleanup operations confirmed,8 archives and three live pool rebinds; Alpine middle waiting/admission/release logs'),
 dict(id='T03-R03-F01',status='current_original_admission_positions_pass_historical_unique_cause_open',detail='C original three-slot fourth Hy2 and D/E new-policy publication reached; deliberate old user Pin409 is distinct'),
 dict(id='R01-F02',status='current_original_same_number_prefix_pass_historical_unique_cause_open',detail='C SS TCP29443/Hy2 UDP29443 owned by same Unix-peer kernel, explicit SS udp=false, real forwarding; A later fixture-down RELEASE_FAILED is a different trigger/phase'),
 dict(id='T03-R02-N02',status='current_third_subscription_https_position_pass_original_reset_unlocated',detail='D/E third confirmed subscription download-link, ordinary complete HTTPS config download and real forwarding passed; no TLS or timeout change; old reset not uniquely attributed'),
 dict(id='T03-R03-N01',status='new_required_network_all_pass_old_timeout_unchanged',detail='45/45 both full histories,40/40 prefix,37/37 each sharing; no broad probes or port-opening request'),
 dict(id='T03-R02-N01',status='old_large_pool_not_retested',detail='Only original/five-slot/sharing minimal layouts; no28448+ or29446+ external probes'),
 dict(id='F01/R01-F01/R05-P01',status='current_cold_inventory_and_exact_target_positive_prior_deterministic_limits_retained',detail='All15 cold node inventories current within55s. Late/superseded/future-clock/missing/stale/wrong-DNS matrices not injected remotely; prior R04/R05 evidence unchanged'),
 dict(id='F02/F03/R02-r05',status='complete_history_target_positive_prior_focused_sequence_preserved',detail='A/B/C retained HTTP/SOCKS5 exact Pin/current/echo/negative auth, forwarding and selected-exit refusal; separate fresh correct-first and HTTP archived-then-SOCKS5 focused reruns not repeated'),
 dict(id='F04',status='both_controller_directions_exact_subscription_restart_positive',detail='A/B original taskID/target artifact digest/confirmed facts equal after normal Controller+Agent restart, retained and new TCP; confirmed_at may refresh'),
 dict(id='R05-P02',status='current_explicit_false_and_original_coexistence_positive',detail='C original same-number owning socket facts plus serialized SS false; Hy2 outer UDP does not establish business UDP')]
 value['notRun']=['A complete forward-history final archive/rebind/restart','D normal entry-offline recovery and subsequent cleanup/reference-removal/rebind','GUI/native URL import','real/default TUN forwarding','IPv6 forwarding','public/original-domain/three-layer DNS','specified interface binding','V2 business UDP','T07 formal systemd/OpenRC lifecycle']
 value['deferred']=['capacity/100+ backlog/full pagination','hardware power loss','host clock-change matrix','bad-key expanded matrix']
 value['sourceProvenance']=dict(actualStageSources='Private source bytes and SHA recorded before each stage, including first preflight; phase toolSHA256 binds executed version. Final toolSHA256 does not replace earlier versions.',preparation='Original invalid source/results preserved in .local/t03-r05-tool-preparation; no failed product replay',naturalTiming='B/C/E safe stage timelines expose actual sender waits/admission/releases; unobserved counterexample schedules use R06 deterministic component evidence only',originBoundary='No SQL, Origin/grant/receipt fabrication. Public API has no raw retiring-reference/Origin projection; task artifact digests and same checkpoint/owned runtime proofs are preserved; permanent tombstone/precise Origin deterministic coverage is R06.')
 value['preserved']=['All previous reports/helpers and formal migrations185 tracked SHA unchanged','T02 partial/interrupted and three protected untracked paths not read/run/deleted/staged','001–011 frozen,012–021 reserved; frontend remains demo','No product repair, product rebuild, Go/Node install, whole-repository Go/frontend rerun','No host route/DNS/firewall/clock/SSH changes, persistent init service, machine restart or broad kill','No new chat/subagent/worktree/cross-chat message/push/phase4']
 value['nextAction']=dict(stage4Eligible=False,minimum='A new user-directed dedicated test should complete the forward retained-history final cleanup with recovered fixtures; separately exercise corrected D entry-offline ordering. No product repair is justified solely by these two harness failures.',automaticContinuation=False)
 value['artifactSeedCreated']=False
 value['localValidation']=['17 new Python AST/import/composed-remote-source checks plus finite revoked-GET/exact-DELETE replay and strict HTTP404/409 response-capture selfchecks','Final local9 SHA/full dual CLI commit and locked Mihomo digests','185 protected tracked SHA and append-only status documents','Recorded secret/private material scans and exact delivery scan; no broad repository test/build']
 value['finalLocalArtifactVerification']=dict(path=str(first/'final-local-artifact-verification.json'),sha256=digest(first/'final-local-artifact-verification.json'))
 value['privatePermissionsAudit']=dict(path=str(first/'private-permissions-audit.json'),sha256=digest(first/'private-permissions-audit.json'))
 value['deliverySecretScan']=dict(path=str(first/'delivery-secret-scan.json'),scope='Exact final public files against recorded local+remote actual secrets/private materials, literal/JSON/base64/base64url/hex and actual host address/SSH identity',binding='Private fileSHA256 binds exact final public bytes; no recursive report digest',findings=[])
 # Preserve the original status documents before any append, and reject unrelated edits.
 state_paths=['documents/Meshstrata_剩余开发流程_v1.0.md','documents/Meshstrata_开发日志.md','documents/backend-delivery/会话登记.md','documents/backend-delivery/阶段3交接.md']
 originals_path=prep/'state-document-originals.json';old=read(originals_path) if originals_path.exists() else {s:base64.b64encode((ROOT/s).read_bytes()).decode() for s in state_paths}
 if not originals_path.exists():write(originals_path,old)
 summary='固定产品 `'+COMMIT+'`，5个独立新状态3pass/2fail/0blocked，均单次执行。B反向完整历史、C原三槽同号前缀、E反向共享全流程通过；A完整生命周期通过后因测试出口未恢复导致清理验证失败，D第三订阅下载转发通过后过早归档被合法DEPENDENCY_IN_USE拒绝，均保留fail且不重跑。'
 continuation='B三节点按最后归档回执重绑0.069/9.063/18.001s，C0.020/6.443/6.507s，E0.076/0.631/3.523s，均≤90且清理窗口kernel PID/start不变；普通Agent重启无复活。A/B离线到期4.230/4.702s、时钟保守上界5.103/4.931s≤12，恢复删除35.488/37.700s≤90；E中间发送者离线保持下游端口，恢复17.144s收敛。'
 gaps='P01双平台不同前置范围有阳性，但正向完整末段未闭合，R03-L01/完整T03仍未签收。P02原第四Hy2和新Pin第三HTTPS下载位置已到达，原409及HTTPS-reset的唯一事故归因仍未证明。没有产品修复依据时不自动修改产品；最小后续为专用会话补齐A完整末段及D修正后的离线顺序，当前不派发、不进入阶段四。'
 preservation='204/204必要网络预检通过；两机5个状态根全部精确删除，无seed，自有PID/socket清空，原监听PID/start/服务/路由/resolver/OOM保持。记录秘密/私有材料编码扫描及公开交付独立扫描；零匹配仅限记录模式。185个旧文件摘要、T02保护草稿、迁移冻结和前端demo保持。只本地报告提交、不push，交付后停止。'
 header='\n\n## 2026-11-25｜T03-R05 R06 固定产物独立双平台复验\n\n'
 blocks={}
 for s in state_paths:
  prefix='backend-delivery/' if '/backend-delivery/' not in s else ''
  body=header+summary+'\n\n'+continuation+'\n\n'+gaps+'\n\n'+preservation+'见[报告]('+prefix+'T03-R05.md)、[证据]('+prefix+'T03-R05-evidence.json)。\n'
  if s.endswith('会话登记.md'):
   body=header+'| 专用会话 | 实际会话ID | 固定产品 | 状态 | 交付 |\n| --- | --- | --- | --- | --- |\n| T03-R05 R06后Ubuntu/Alpine独立复验 | `01a20f10-4e3b-7b82-bde7-9cfb43ff0fc8`（环境两ID一致） | `'+COMMIT+'` | 3pass/2fail/0blocked；A出口恢复遗漏、D过早归档合法409保留；B/C/E通过，完整验收未闭合；扫描/精确收尾完成，只本地提交不push，停止 | [报告](T03-R05.md)、[证据](T03-R05-evidence.json) |\n'
  blocks[s]=body
 previous=read(prep/'state-document-appends.json') if (prep/'state-document-appends.json').exists() else {}
 append_proof=[]
 for s,body in blocks.items():
  raw=base64.b64decode(old[s]);current=(ROOT/s).read_bytes();assert current==raw or current==raw+previous.get(s,'').encode(),'unrelated state document edit'
  (ROOT/s).write_bytes(raw+body.encode());append_proof.append(dict(path=s,originalSHA256=hashlib.sha256(raw).hexdigest(),originalBytes=len(raw),appendedBytes=len(body.encode()),appendOnly=True))
 write(prep/'state-document-appends.json',blocks);value['stateDocumentAppendPreservation']=append_proof
 # Scan after preparation, failure, teardown, final selfcheck and report preparation exist.
 scan=subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('final_local_scan.py'))],capture_output=True)
 write(prep/'report-log-scan-result.json',dict(exit=scan.returncode,stdout=scan.stdout.decode(),stderr=scan.stderr.decode()));assert scan.returncode==0,'final local log scan failed'
 finalscan=read(first/'post-audit-local-log-scan.json');remote_logs=sum(row['log_files'] for p in phases for row in p['logScan'] if row['host'] in ('A','B'))
 value['logScan']=dict(remoteLogFiles=remote_logs,postAuditLocalLogFiles=finalscan['logFiles'],totalDistinctLogAndErrorFiles=remote_logs+finalscan['logFiles'],actualSecretPatterns=finalscan['secretPatterns'],preparationFiles=finalscan['preparationFiles'],findings=[],evidence=dict(path=str(first/'post-audit-local-log-scan.json'),sha256=digest(first/'post-audit-local-log-scan.json')),formats=['literal','JSON','base64','base64url padded/unpadded','hex','private material'],initialCookieAndCSRFRecorded=True,limit='Zero matches against recorded patterns is not exhaustive absence-of-disclosure proof; private raw requests/responses/configuration/URLs remain private.')
 value['finalToolSHA256']={str(p.relative_to(ROOT)):digest(p) for p in pathlib.Path(__file__).parent.iterdir() if p.is_file()}
 value['toolPreparationEvidenceIndex']=[dict(path=str(p),sha256=digest(p),bytes=p.stat().st_size) for p in sorted(prep.iterdir()) if p.is_file()]
 for p in phases:
  root=pathlib.Path(p['privateEvidenceRoot']);p['stageToolManifests']=[dict(stage=read(f)['stage'],utc=read(f)['utc'],path=str(f),sha256=digest(f)) for f in sorted((root/'stage-tool-sha256').glob('*.json'))]
 value['completedAt']=datetime.datetime.now(datetime.timezone.utc).isoformat();write(evidence,value)
 def rebind(p):return ' / '.join('%.3f'%r['secondsFromReceipt'] for r in p['archiveReceiptRebindMeasurement']['results'])
 table='\n'.join('| '+label+' | '+direction+' | '+status+' | '+detail+' |' for label,direction,status,detail in [
 ('A','Ubuntu Controller；Alpine→Ubuntu→extra Ubuntu','fail','四协议/两三跳/双出口与完整生命周期通过；出口保持停机后集中清理90.839s失败；归档/最终重绑not_run'),
 ('B','Alpine Controller；Ubuntu→Alpine→extra Ubuntu','pass','完整原历史；11订阅/入口revoked、15操作cleanup confirmed、8归档；真实三池重绑和普通重启无复活'),
 ('C','Ubuntu Controller；Alpine→Ubuntu→extra Ubuntu','pass','原三槽前缀及原顺序；第四Hy2接纳，HTTP SS TCP29443/Hy2 UDP29443同号，后续SOCKS5；8订阅清理/8归档'),
 ('D','Ubuntu Controller；extra Ubuntu→Alpine→Ubuntu','fail','共享/新Pin隔离/第三完整HTTPS下载转发/合法旧Pin409通过；未等入口清理确认就归档，合法409后停止'),
 ('E','Alpine Controller；extra Ubuntu→Alpine→Ubuntu','pass','同共享全流程；发送者短时离线保持下游，普通恢复17.144s；单身份保护、最后引用重绑和普通重启无复活')])
 status_labels=['双平台有阳性，正向完整末段待补','原阻断位置到达，历史归因仍开放','核心双向阳性，完整验收待补','Ubuntu前缀回收阳性，原完整历史未闭合','本轮反向完整回归通过，旧失败保留','本轮原接纳位置通过，原事故未唯一定位','原同号前缀本轮通过','第三HTTPS下载本轮通过，旧reset未定位','本轮必要路径全通过，旧超时保留','旧大池未复测','冷库存/精确target阳性，确定性矩阵沿用旧证据','完整历史出口阳性，focused顺序未重跑','双向原订阅任务重启阳性','显式false/同号事实阳性']
 issue_table='\n'.join('| '+x['id']+' | '+label+' | '+(x.get('detail') or x.get('limit',''))+' |' for x,label in zip(value['issueMapping'],status_labels))
 text=f'''# T03-R05 R06 后独立 Ubuntu / Alpine 多机复验

2026-11-25（Asia/Shanghai）；实际日志时间为 UTC。固定产品 `{COMMIT}`，同 checkout `/root/meshstrata`、分支 `codex/bootstrap-controller-agent`。本轮 **5 个新状态，3 pass / 2 fail / 0 blocked**；A/D 原失败保留，未重跑。**完整 T03 / R03-L01 未签收，不具备进入阶段四条件。**

报告提交与产品提交分开：本报告所在本地 Git commit、交付回复及私有 delivery binding 确定完整报告 commit；不 push。专用会话 `01a20f10-4e3b-7b82-bde7-9cfb43ff0fc8`，环境两 ID 一致。任务指定 GPT-6.1 Sol / High，未独立核验运行时模型标识。

## 固定产物、拓扑及实际步骤

| 产物 | SHA256 |
| --- | --- |
| Controller | `{value['artifactSHA256']['meshstrata-controller']}` |
| Agent | `{value['artifactSHA256']['meshstrata-agent']}` |
| Mihomo v1.19.33 | `{value['artifactSHA256']['mihomo']}` |

每例传前本地、传后两机及删除前两机均核验9项 SHA、COMMIT、实际双 CLI 完整 commit；本地最终再次核验。只使用固定静态产物，无重建或 Go/Node 安装，无 seed。A/B 普通 TCP28443–28447 / Hy2 UDP28446，extra TCP29444–29445 / Hy2 UDP29443。C 普通 TCP28443–28445 / Hy2 UDP28446，extra 原各协议29443–29445。D/E 普通三槽，extra 仅 SS TCP29443–29445。实际配置导出的完整协议/Pin/端口池逐节点见 JSON `actualDeclaredNodePools`。

A=Ubuntu24.04.1/systemd/4009844KiB，B=Alpine3.23/OpenRC/445420KiB；均重采 OS/init、内存/OOM、时钟、磁盘、PID/start/服务/监听/路由/resolver。第三节点始终 Ubuntu 独立 ID/state/socket/端口；客户端全在 Ubuntu，Alpine `/root` 非 tmpfs 且最多一个节点 kernel。每例串行，网络预检45/45、45/45、40/40、37/37、37/37，共204/204；没有28448+或29446+外部探针或泛开端口请求。

| 例 | Controller / 节点顺序 | 结果 | 实际步骤与停止点 |
| --- | --- | --- | --- |
{table}

A/B 保留四协议发布、两/三跳订阅和 HTTP/SOCKS5 历史后，实际完成 provider 获取/刷新、双身份、reset-token、renew、移除重加、规则采用、正常双端重启及离线到期/恢复删除。TLS/REALITY/wrongpin、完整 target Pin/current、独立回显和负认证、选定出口停机拒绝均取真实流量。A 后续遗漏出口恢复；B/C 已在同地址/端口/认证材料上普通恢复并证明转发，再集中清理。GUI URL 未验，客户端 TUN-off 与显式 test.local 映射；默认 TUN 只做 `-t` 语法检查。Hy2 外层 UDP 与业务 UDP 的证据分列。

## 预算、最终引用及恢复

原 cold55/review50/总 observation30/client24/task+cleanup90/expiry12 秒保持。仅已知 observation busy/backoff/unavailable 在原总预算内接纳重试；publish 无冲突刷新 Pin/新 task 无限重试。已 revoked 订阅 GET 确认并等真实 cleanup，只重放本例原 DELETE 请求/键；未知404仍拒绝。

A/B 相对真实 expires_at 的拒绝为 **{a['expiry']['latency_seconds']:.6f}/{b['expiry']['latency_seconds']:.6f}s**；计入各 Controller 启动时 SSH RTT 时钟偏差区间的保守上界 **{a['expiry']['conservative_latency_upper_seconds']:.6f}/{b['expiry']['conservative_latency_upper_seconds']:.6f}s ≤12**，无 expiry+1 延迟。两机每例时钟样本及 RTT 上下界保留，未改时钟。恢复后过期身份删除 cleanup **35.488/37.700s ≤90**，另一身份存量继续；原订阅 taskID/目标工件摘要/确认事实跨正常 Controller+Agent 重启相等，confirmed_at 可合法更新。

| 例 | 最后归档回执到各节点实际重绑（秒） | 从归档请求发出到最终重绑的更保守上界 | 后续普通 Agent 重启 |
| --- | --- | --- | --- |
| B | {rebind(b)} | {b['archiveReceiptRebindMeasurement']['results'][-1]['conservativeSecondsFromRequestStart']:.6f}s ≤90 | 无端口复活，历史保持 |
| C | {rebind(c)} | {c['archiveReceiptRebindMeasurement']['results'][-1]['conservativeSecondsFromRequestStart']:.6f}s ≤90 | 无端口复活，历史保持 |
| E | {rebind(e)} | {e['archiveReceiptRebindMeasurement']['results'][-1]['conservativeSecondsFromRequestStart']:.6f}s ≤90 | 无端口复活，历史保持 |

JSON `archiveReceiptRebindMeasurement` 保留最后 archive 请求/回执、首次/各节点/最终 rebind 时间。B 原工具在归档函数返回后设 timer，回执至该点约9.7ms；上述结论使用原请求起点的更保守18.057208s，不把采证开销延长为通过窗口。C/E deadline 直接取 HTTP response 收到时刻。TCP 实际 listen、UDP 独占 bind，前后 owned kernel PID/start 相等，Unix SO_PEERCRED PID、FD/inode 与监听事实一并留证；产品清理证明取得后才做普通 Agent 重启，最终 stop-runtime 单列为收尾。

C 同号证据：kernel PID130887/start39256235、Unix peer PID130887，同时持有 TCP6:29443 inode1255642 与 UDP6:29443 inode1254640；完整 FD 对应、声明和来源 SHA 见 `safeSameNumberCoexistence`。SS 声明显式 udp=false，三跳 Hy2 及 HTTP 实转发均已完成。原拓扑说明数组错误仍保留，实际三槽配置没有扩大。

E 第三身份清理后停止 Alpine 中间 Agent，观察两节点各保留28443/28444，新 Pin 下游未提前释放，旧身份存量继续，kernel PID/start 未变。普通恢复后 **17.144031s ≤90** 自动释放新 Pin，旧存量继续；移除一身份后另一身份存量继续，最后引用真实释放。D 的入口离线恢复分支没有到达，不用 E 反向结果代签。

## P01 / P02 与原问题映射

B/C/E 的安全 info 时间线分别记录内部 cleanup pending/admission/released **3/3/3、1/3/3、4/6/4** 条日志；admission 可同原 task 重放，条数不等于独立任务数。完整 link Pin、publication/task/节点、stage/code 与 artifact digest 见 JSON。B 的同节点兄弟退休与发送者等待实际自然出现；E 有真实短时离线窗口。未在真机自然触发的反例仍只引用 [R06 组件确定性证据](R06-evidence.json)，不伪造为本轮覆盖。

C 原第四 Hy2、D/E 新完整策略 Pin 均发布到原阻断点之后。D/E 第三订阅 confirmed、download-link、普通完整 HTTPS 下载及实际转发均通过；真实用户编辑后的旧 Pin 返回409，新明确 Pin 重新 review 后可发布。各发布相同请求重放保持原 task，B8/D1/E1 个意向在正常 Controller 重启后仍回原 task；没有制造新幂等意向替代。精确 HTTP/worker 首次 lookup 重叠未在真机定时注入，R06 的确定性 race 与本轮普通恢复分列。原两次409及旧 HTTPS-reset 仍没有唯一历史事故链，不宣称唯一根因已修。

| 原问题 | 当前状态 | 范围与边界 |
| --- | --- | --- |
{issue_table}

公开 route history 的 published 保留为历史投影；清理结果由真实 cleanup、阶段日志及物理重绑判定。原 task/artifact、Pin、永久墓碑与 Origin 约束未改或伪造，公开 API 不直接暴露完整退休引用/Origin；R06 的精确 Origin、迟到/重放与墓碑组件覆盖继续单列。

## 两个失败和助手取证边界

A：实际完成完整生命周期后，把两个测试出口保持停机再集中清理，遗漏普通恢复。最终10/11订阅 revoked、13/15操作 cleanup confirmed；清理 task `task_335bfad3080560b317c671d8a8d8c5c4` applied=true、verification=failed、cleanup=pending、RELEASE_FAILED，90.839s 停止。剩余一身份清理、所有路线归档、最终三池重绑和清理后恢复 not_run。该实际失败保留；缺少同历史出口恢复后的收敛证据，不能唯一归因为产品或追认为 pass。

D：第三下载/新 Pin listener 已通过后，Ubuntu 入口 Agent 离线，提交 DELETE 但尚未 cleanup confirmed 就归档新路线。原请求起点 UTC20:26:30.749739，route `route_74b1e867cc03b9b370098b403cb54db0` revision2，产品合法409 DEPENDENCY_IN_USE。原 HTTP helper 在附加 response 时间线前断言，原异常/结果和完整私有请求体保留，未补造 response 时间。后续恢复/新 Pin 回收/单身份移除/最后引用与重启 not_run。最终助手 ci0 顺序已修正，**该修正本轮未远端重跑**。

预执行的 Git Unicode 路径、模块别名、AST 多括号错误均保存原源/结果，证明受影响产品阶段未执行后修正；未重跑产品挑绿。C 原 topology 描述继承五槽数组，真实 Agent 配置/preparation/40预检及 socket 属原三槽；原元数据与错误单列。A/B 没有持久化随机幂等键原值，保留请求起点/结果/完整 Pin 和精确重放事实；C/D/E 完整私有请求体653/155/310份，E 还保存310份原始 response。最终 HTTP 取证先保存 response，再严格验证原 status 白名单，不忽略未知404/409；有限离线自检通过。

## 扫描、收尾与交付

{value['logScan']['remoteLogFiles']} 份远端日志、{value['logScan']['postAuditLocalLogFiles']} 份最终本地日志/错误文件，以及 {value['logScan']['preparationFiles']} 份准备源/结果，对 {value['logScan']['actualSecretPatterns']} 个记录秘密/私有材料编码模式零匹配；初始 cookie/CSRF 从首次登录捕获，准备/失败/收尾日志均纳入。远端实际 key/token/PEM 的模式编码只保存在私有目录，供本地及公开交付再次扫描。公开交付扫描在提交前补齐远端实际材料模式，从初步730个扩为最终1102个，24个文件零匹配；初步源码保存在stage快照，简要结果保存在实际工具记录，初步私有输出已被最终扫描替换，未重造。私有 `delivery-secret-scan.json` 绑定最终文件 SHA；零匹配只限记录模式，不是穷尽泄漏证明。

五个状态两端所有正常 stop-runtime 返回0，自有活动PID/socket/监听清空后才精确删除各自 root，无 seed。原 Ubuntu14/Alpine2 个监听、PID/start/EXE、服务、路由、resolver及 OOM0→0 保持；未改宿主时钟/DNS/TUN/防火墙/SSH，不装常驻 systemd/OpenRC 服务。私有证据保留0700目录/0600文件，最终本地9 SHA和实际fullcommit版本一致。

17个新增 Python AST、组合远端源码、导入和必要有限自检；不重跑全仓 Go/前端或构建产品。185个保护旧报告/证据/工具/迁移 SHA 不变，4个状态文档仅追加。T02 partial/interrupted 与三个保护未跟踪目录不读实现、不运行、不删除、不提交；001–011冻结、012–021预留，前端demo保持。

逐 case 实际步骤、平台/方向、阈值、实测、task/Pin/工件摘要、源版本、原始私有证据哈希、安全阶段时间线、pass/fail/not_run/deferred 见 [T03-R05-evidence.json](T03-R05-evidence.json)。GUI URL、真实默认 TUN、IPv6、公网/三层 DNS、指定接口、业务 UDP、T07，容量/100+积压、断电/改时钟/坏 key 扩展矩阵仍未验或延期。

最小后续动作是独立补齐出口已恢复的正向完整历史和 D 修正后的入口离线顺序；本轮两失败不足以支持额外产品修复。报告与工具仅本地精确提交、不 push；不派新会话/子代理/消息、不自动修复或启动阶段四，交付后停止。
'''
 (ROOT/'documents/backend-delivery/T03-R05.md').write_text(text)
 print(json.dumps(dict(cases=counts,reportWritten=True,stateDocumentsAppended=4,recordedPatternFindings=0,stage4Eligible=False)))
if __name__=='__main__':main()
