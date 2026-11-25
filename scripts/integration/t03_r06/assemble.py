#!/usr/bin/env python3
"""Finalize this bounded round and append only its four authorized status files."""
import collections,datetime,hashlib,json,os,pathlib,re,subprocess,sys
from preflight import ROOT,COMMIT,write,record_stage

os.umask(0o077)
here=pathlib.Path(__file__).parent
entries=json.loads((ROOT/'.local/t03-r06-index.json').read_text())
assert len(entries)==2 and all(e.get('cleanup')=='audited_and_removed' for e in entries)
first=pathlib.Path(entries[0]['root'])
prep=ROOT/'.local/t03-r06-tool-preparation'
record_stage(first,'assemble.py')
def run(name):
    p=subprocess.run([sys.executable,str(here/name)],capture_output=True)
    # Capture actual success/failure before checking the exit status.
    write(first/(name+'.assembly.log'),p.stdout+p.stderr)
    assert p.returncode==0,name+' failed; private diagnostics retained'
    return p

run('finalize.py');run('summarize.py');run('report.py')
path=ROOT/'documents/backend-delivery/T03-R06-evidence.json'
e=json.loads(path.read_text());phases=e['phases'];passed=all(p['result']=='pass' for p in phases)
assert all(all(a['owned_root_removed'] and a['run_executables_absent'] and a['run_sockets_absent'] and a['original_listeners_unchanged'] for a in p['hostAudit']) for p in phases)
e['reportBaseCommit']='5361b50f85a39bfc655533be56eefa6aa8aa970c'
e['overall']='Two missing foundation paths passed; scoped frontend implementation can proceed, but two-segment VLESS/REALITY and whole first-release delivery remain unaccepted.' if passed else 'Dependent branches stopped on recorded failures; no product repair or failed-case rerun.'
e['caseCounts']=dict(collections.Counter(p['result'] for p in phases))
e['failureFacts']=[dict(id='T03-R06-F01',phase=phases[1]['phase'],classification='Unclassified Unix peer identity evidence assertion; not a confirmed product defect or proven helper-only failure',stage='kernel_identities(after-offline-new-pin), Ubuntu terminal n1 runtime-proof',expectedKernelPID=149972,expectedKernelStart='42842088',actualPeerPID=None,actualPeerPIDRecorded=False,beforeAndDuringPeerPID=149972,finalProcessSnapshotSamePIDStart=True,APIPathInode='1349257',error='assert peer_pid==int(proc.name)',successfulSubphaseOfflineRecoverySeconds=24.486572,dependentNotRun=['old two retained streams recheck after recovery','one-identity cleanup while other stream stays live','last-reference cleanup','final three-pool rebind','ordinary Agent restart without resurrection'],nextMinimalDiagnostic='Persist actual peer pid/uid/gid plus expected PID/start, socket inode and owned FD binding before strict assertion. Preserve original RPC; do not weaken ownership verification. Inspect product ownership/rebind/recovery fence only if actual mismatch is evidenced.',productPatched=False,caseRerun=False)]
e['confirmedNewCoreProductDefect']=False
e['confirmedNewCoreProductDefectMeaning']='Insufficient evidence to uniquely classify F01; this is not a statement that the product is defect-free.'
e['nextAction']='Stop after report/local commit. Main coordinator may continue independent scope/UI planning; strict peer identity diagnosis, missing D suffix, sustained-exit same-intent recovery and two-segment VLESS/REALITY acceptance remain separately pending. No automatic retest or product patch.'
e['network']=dict(requiredProbes=sum(p['network']['probes'] for p in phases),passed=sum(p['network']['probes']-len(p['network']['failures']) for p in phases),additionalBroadProbes=False)
e['artifactVerification']=dict(localBeforeEach=True,remoteAfterTransferEach=True,remoteBeforeRemovalEach=True,localFinal=json.loads((first/'final-local-artifact-verification.json').read_text()),seedCreated=False,productRebuilt=False)
e['privatePermissionsAudit']=json.loads((first/'private-permissions-audit.json').read_text())
e['preparationFailure']=json.loads((prep/'helper-preparation.json').read_text())
e['preparationRuns']=json.loads((prep/'preparation-runs.json').read_text())
e['preparationRunsSnapshotLimit']='Early preparation snapshot, before A product execution; final per-case phases/results are authoritative. The two SSH255 roots contain local preparation evidence only and never created remote roots.'
e['localValidation']=dict(onlyHelperASTComposedWorkerAndFiniteSelfcheck=True,fullRepoGoFrontendChecksRun=False,selfcheckLogSHA256=hashlib.sha256((first/'final-selfcheck.log').read_bytes()).hexdigest())
runtime_paths=[str((here/name).relative_to(ROOT)) for name in ('run.py','base.py','remote.py','preflight.py')]+['scripts/integration/t03/worker.py','scripts/integration/t03/transport.py','scripts/integration/i03c/local.py']
runtime_hashes={p:phases[0]['toolSHA256'][p] for p in runtime_paths}
assert all(p['toolSHA256'][name]==digest for p in phases for name,digest in runtime_hashes.items())
e['runtimeHelperIdentity']=dict(unchangedAcrossBothCases=True,sha256=runtime_hashes,boundary='Late edits were report assembly/read-only host audit only; per-stage actual bytes and hashes retained. Product binaries were never edited or rebuilt.')
e['notRunOrDeferred']=['Consecutive two-segment VLESS/REALITY/Vision complete first-release path','Same-original-failed-delete/task convergence after sustained exit outage','Precise remote HTTP/worker race or late receipt/Origin injection','GUI full URL/default TUN/IPv6/public-layer3 DNS/interface/business UDP/T07','Capacity/100+ backlog/power-loss/clock-change/bad-key expanded fault matrices','Original large port pool repeat; retrospective unique attribution of old409 and HTTPS-reset']
e['executionWindow']=dict(started=entries[0]['started'],ended=entries[-1]['ended'],timezone='UTC')
e['hostServiceDrift']=[]
for entry in entries:
    root=pathlib.Path(entry['root'])
    for i in range(2):
        before=json.loads((root/('host-state-before-'+str(i)+'.json')).read_text())
        after=json.loads((root/('host-state-after-'+str(i)+'.json')).read_text())
        initial=sorted(re.findall(r'^\s*([^\s]+\.service)\s+loaded\s+', (root/('host'+str(i)+'-before.txt')).read_text(),re.M))
        e['hostServiceDrift'].append(dict(phase=entry['phase'],host='AB'[i],beforeSHA256=before['services_sha256'],afterSHA256=after['services_sha256'],unchanged=before['services_sha256']==after['services_sha256'],initialUnits=initial,afterUnits=after.get('service_units'),boundary='A initial final-state collector retained digest only. D preflight has PackageKit running and D before-state digest equals A after-state digest; activation cause uncollected. No test command starts/stops host services.'))
e['hostPreservationQualification']='Ubuntu running-service digest changed during A: subsequent D baseline adds packagekit.service and its digest equals A final digest. D final running list lacks fwupd/packagekit relative to D baseline; activation/exit causes are unproven. No all-services-unchanged claim. Original listener PID/start/EXE, routes/resolver and OOM remain separately audited. SSH listener command-title SHA changed with same PID/start/EXE; raw hashes retained.'

def upper(p):
    return max((r['conservativeSecondsFromRequestStart'] for r in (p.get('archiveReceiptRebindMeasurement') or {}).get('results',[])),default=None)
a,d=phases
def time_label(p):
    value=upper(p)
    return str(value)+'秒' if value is not None else 'not_run（身份取证中断，未到最终归档）'
expiry=(a.get('expiry') or {}).get('conservative_latency_upper_seconds')
offline=(d.get('shortOfflineNewPin') or {}).get('elapsed_seconds')
counts=' / '.join('%s=%s'%(label,p['result']) for label,p in zip(('A','D'),phases))
conclusion='支持主协调安排快速配置代理核心前端实现；未启动开发，前端仍demo，首版整体未签收' if passed else '受影响核心路径不得签收；未改产品或重跑失败分支'
append=f'''

## 2026-11-25｜T03-R06 两项缺失路径补验

固定产品 `{COMMIT}`，两个独立新状态，各产品只执行一次：{counts}。A保留四协议、多跳/双出口及provider/reset/renew/重加/规则/原task-artifact双端重启/离线到期删除完整历史；同地址/端口/认证材料普通恢复测试出口，并由独立认证回显和原客户端实转发证明后才集中清理。D入口Agent离线原DELETE pending、下游依赖与未撤销存量流保护通过；仅一次预期DEPENDENCY_IN_USE409，普通恢复后原删除cleanup confirmed，原body/key重放后才归档，新Pin端口回收通过。随后Ubuntu终端Unix peer PID相等断言失败（T03-R06-F01），实际peer PID未落盘；既不能定为纯助手错误，也不能确认产品缺陷。原kernel PID/start在失败后快照仍相同，但不替代Unix身份校验。恢复后旧流再次检查、单身份删除、最后引用与最终重绑/普通恢复防复活均not_run，D整例fail，未重跑。

A最后归档请求起点至最终实际三池重绑保守上界为 {time_label(a)}（原90秒），清理窗口kernel PID/start/Unix peer保持，随后普通Agent恢复无端口复活；D最终三池为 {time_label(d)}。A离线到期拒绝时钟保守上界 {expiry} 秒≤12；D离线至新Pin回收 {offline} 秒≤90仅为已完成子阶段。必要网络预检 {e['network']['passed']}/{e['network']['requiredProbes']}，旧R05 B/C/E成功及A/D失败报告均保持、不重跑或追认。

{conclusion}。用户首版目标收敛为“客户端→国内中转机→境外出口机”的两段加密代理，VLESS/REALITY/Vision优先；连续两段VLESS/REALITY完整流程仍需后续专项验收。本轮只证明相应清理/恢复底座，不证明真实国内环境抗识别或全首版可交付。旧A持续出口故障后的同一持久删除/task恢复收敛仍缺证，授权隔离/撤销/恢复清理不得作为非核心删减；精确race/Origin/迟到receipt沿用R06组件证据。GUI URL、默认TUN、IPv6、三层DNS、指定接口、业务UDP、T07、容量与扩展故障矩阵可后延，完整原v1未签收。

两例已扫描归档并正常stop-runtime，自有PID/socket/监听清空后精确删除远端root，无seed；原监听PID/start/EXE、路由/resolver及OOM保持。Ubuntu A服务列表摘要变化，D初始基线新增packagekit.service且摘要与A最终相等；D结束列表较开始少fwupd/packagekit。服务激活/退出原因未采证，本轮没有启停宿主服务，不声称服务列表完全不变。SSH监听进程命令摘要变化但PID/start/EXE保持，原值留证。准备阶段SSH socket被沙箱禁止，留证并经正常审批后才执行产品。初始cookie/CSRF、实际私钥及记录秘密编码扫描和最终精确交付扫描见证据；零匹配仅限记录模式。{len(e['originalReportsSHA256'])}个保护旧文件摘要保持，T02保护草稿/迁移冻结保持。并行I04-P0三个规划文档与本轮独立，未改动/暂存/提交。只本地精确提交、不push、不派聊天/子代理或发消息，不自动扩大回归/修产品/进入开发，交付后停止。见[报告](T03-R06.md)、[证据](T03-R06-evidence.json)。
'''
prefixes=json.loads((prep/'state-prefixes.json').read_text());rows=[]
for relative,meta in prefixes.items():
    p=ROOT/relative;original=(prep/p.name).read_bytes();current=p.read_bytes()
    assert len(original)==meta['bytes'] and hashlib.sha256(original).hexdigest()==meta['sha256']
    assert current.startswith(original),'another writer changed a protected status prefix'
    content=append
    if p.parent==ROOT/'documents':
        content=content.replace('(T03-R06.md)','(backend-delivery/T03-R06.md)').replace('(T03-R06-evidence.json)','(backend-delivery/T03-R06-evidence.json)')
    suffix=content.encode()
    assert current==original or current==original+suffix,'unexpected status suffix'
    if current==original:p.write_bytes(original+suffix)
    rows.append(dict(path=relative,originalBytes=len(original),originalSHA256=meta['sha256'],prefixUnchanged=True,appendedBytes=len(suffix)))
e['stateDocumentAppendPreservation']=rows
e['finalToolSHA256']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in here.iterdir() if p.is_file()}
write(path,e)
run('scan_delivery.py')
delivery=json.loads((first/'delivery-secret-scan.json').read_text())
# Final scan is deliberately not redirected to a file that would hash itself.
p=subprocess.run([sys.executable,str(here/'final_local_scan.py')],capture_output=True)
assert p.returncode==0,'final helper log scan failed'
scan=json.loads((first/'post-audit-local-log-scan.json').read_text())
e['logScan']=dict(remoteLogFiles=sum(r['log_files'] for p in phases for r in p['logScan'] if r['host'] in ('A','B')),finalLocalLogFiles=scan['logFiles'],preparationFiles=scan['preparationFiles'],finalRecordedPatterns=scan['secretPatterns'],findings=scan['findings'],scope=scan['scope'])
e['toolPreparationEvidenceIndex']=[dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in sorted(prep.iterdir()) if p.is_file()]
write(path,e)
e['deliverySecretScan']={k:delivery[k] for k in ('files','secretPatterns','privateKeyFiles','findings','scope')}
write(path,e)
# JSON changed only to include the summary; bind final bytes in a fresh exact scan.
p=subprocess.run([sys.executable,str(here/'scan_delivery.py')],capture_output=True)
assert p.returncode==0,'final exact delivery scan failed'
protected=json.loads((ROOT/'.local/t03-r06-original-sha256.json').read_text())
assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==v for p,v in protected.items())
print(json.dumps(dict(cases=e['caseCounts'],network=e['network'],ARequestToRebindUpper=upper(a),DRequestToRebindUpper=upper(d),expiryUpper=expiry,DOfflineRecovery=offline,logScan=e['logScan'],deliverySecretScan=e['deliverySecretScan'],protectedFiles=len(protected),statusPrefixesPreserved=len(rows),productUnchanged=True,fullFirstReleaseAccepted=False)))
