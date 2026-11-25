#!/usr/bin/env python3
"""Render only this round's two whitelisted results; old reports stay immutable."""
import collections,hashlib,json,pathlib
from preflight import ROOT,COMMIT,write

path=ROOT/'documents/backend-delivery/T03-R06-evidence.json'
e=json.loads(path.read_text());phases=e['phases'];assert len(phases)==2
passed=all(p['result']=='pass' for p in phases)
def duration(p):
    v=p.get('archiveReceiptRebindMeasurement') or {}
    rows=v.get('results',[])
    return ' / '.join('%.6f'%r['secondsFromReceipt'] for r in rows) if rows else 'not_run'
def upper(p):
    rows=(p.get('archiveReceiptRebindMeasurement') or {}).get('results',[])
    return '%.6fs'%max(r['conservativeSecondsFromRequestStart'] for r in rows) if rows else 'not_run'
def cleanup_counts(p):
    v=p.get('finalStageEvidence',{}).get('before-archive',{})
    subs=list(v.get('subscriptions',{}).values())
    ops=[o for s in subs for o in s['operations']]
    return dict(subscriptions=len(subs),revoked=sum(bool(s.get('revoked_at')) for s in subs),entries=sum(len(s['entries']) for s in subs),revokedEntries=sum(bool(x.get('revoked_at')) for s in subs for x in s['entries']),operations=len(ops),confirmed=sum(o.get('cleanup')=='confirmed' for o in ops))
e['cleanupCounts']={p['phase']:cleanup_counts(p) for p in phases}
e['scope']='Only new A complete forward history and D forward sharing with entry offline DELETE; old B/C/E accepted cases were not rerun. Fixed product unchanged.'
e['coreFrontendImplementationEligible']=passed
e['coreFrontendEligibilityMeaning']='Full core runtime chain is not signed off because D identity evidence and suffix are incomplete; independent scope/UI planning can continue. Two-segment VLESS/REALITY and whole first-release delivery remain pending.'
e['coreFrontendStarted']=False
e['fullOriginalV1Accepted']=False
e['firstReleaseGoal']='Quick proxy setup: client -> domestic relay -> overseas exit, encrypted protocol on both segments; VLESS/REALITY/Vision first. This round validates cleanup/recovery foundations only.'
e['twoConsecutiveVLESSRealityAcceptance']='Not executed in this round; requires subsequent focused end-to-end acceptance. No real-domestic-network traffic-analysis resistance or full first-release deliverability claim.'
e['parallelPlanning']='Independent I04-P0 source-read-only planning; its three designated documents are outside this delivery and are not staged.'
e['outageCleanupBoundary']='A restores fixtures before concentrated cleanup. If no natural cleanup-pending occurred while exits were down, R05-A remains the only remote sustained-exit-outage cleanup failure; this round does not prove same-original-failed-task convergence after exit restoration.'
e['exactRaceBoundary']='No new remote precise HTTP/worker race, late receipt or Origin counterexample injection. R06 deterministic local evidence remains separate; old original409 and HTTPS-reset unique retrospective causes remain unproven.'
a,d=phases
expiry=a.get('expiry') or {}
expiry_ids={s['id'] for s in a.get('safeFinalSubscriptions',[]) if s.get('expires_at')==expiry.get('expires_at')}
expiry_checks=[c for c in a['checks'] if c['id'] in {'delete-cleanup-'+key for key in expiry_ids}]
e['expiryDeleteCleanup']=expiry_checks
write(path,e)
offline=d.get('shortOfflineNewPin') or {}
status='两项底座补验通过，可推进快速配置代理前端实现；连续两段VLESS/REALITY仍待专项验收，首版整体和完整原v1均未签收，前端仍demo。' if passed else '补验存在未通过项，受影响核心路径不得签收；不修改产品，失败依赖分支已停止。'
def count_label(p):
    c=cleanup_counts(p)
    if not c['subscriptions']:
        subs=p.get('safeFinalSubscriptions',[])
        return '最终集中清理not_run；现场%d/%d订阅撤销'%(sum(bool(s.get('revoked_at')) for s in subs),len(subs))
    return '%d/%d订阅撤销；%d/%d入口撤销；%d/%d操作确认'%(c['revoked'],c['subscriptions'],c['revokedEntries'],c['entries'],c['confirmed'],c['operations'])
rows='\n'.join('| %s | %s | %s | %s | %s |'%(label,p['result'],duration(p),upper(p),count_label(p)) for label,p in zip(('A 正向完整历史','D 正向共享/入口离线'),phases))
text=f'''# T03-R06 固定产品两项缺失路径补验

2026-11-25（Asia/Shanghai）；实际时间线为 UTC。固定产品 `{COMMIT}`，报告基线 `5361b50f85a39bfc655533be56eefa6aa8aa970c`，分支 `codex/bootstrap-controller-agent`。本轮两个新状态：{dict(collections.Counter(p['result'] for p in phases))}，各产品状态只执行一次。**{status}**

本轮只新增专用测试工具、报告与四个状态文档；产品、原 R06 产物、旧报告/证据/工具均保持。报告提交与产品提交分列，本报告所在 Git commit、交付回复和私有 delivery binding 绑定完整报告提交；只本地交付、不 push。任务指定 GPT-6.1 Sol / High，无独立运行时型号核验；会话标识见 JSON。

## 固定产物与实际前提

Controller SHA256 `2c7def912c8d2858d47f4f89cc83e95a8de53ef9836f63b6205770572aa15e2d`；Agent `2c024d31a75ed8a066a3532f322f53b1c031b3c2989b52a5b7bc5b8026497dae`；Mihomo v1.19.33 `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。两例均传前/传后/收尾核验9项摘要、COMMIT及实际双 CLI 完整 commit，仅静态产物和 info 日志；未安装 Go/Node或构建产品。

A：Ubuntu Controller，Alpine→Ubuntu→额外 Ubuntu；普通 TCP28443–28447 / Hy2 UDP28446，extra TCP29444–29445 / Hy2 UDP29443。D：Ubuntu Controller，额外 Ubuntu→Alpine→Ubuntu；普通 TCP28443–28445 / Hy2 UDP28446，extra 仅 SS TCP29443–29445。客户端与额外节点均 Ubuntu；Alpine /root 非 tmpfs，最多一个节点 kernel。每例重新只读采 OS/init、时钟 RTT 区间、RAM/OOM、磁盘、原监听/PID/start/服务/路由/resolver。必要精确网络预检及实际声明池见 JSON；不探28448+或29446+。

## 两项实际结果

| 路径 | 结果 | 最后归档回执至三节点真实重绑（秒） | 最后请求起点至最终重绑保守上界 | 归档前清理计数 |
| --- | --- | --- | --- | --- |
{rows}

A 保留四协议发布/wrong-pin、两三跳、HTTP/SOCKS5、provider刷新、双身份、reset-token、续期、移除重加、规则采用、正常 Controller/Agent重启、离线到期及恢复删除的完整历史。选定出口停机拒绝且独立回显继续后，在同地址/端口/认证材料上普通恢复；显式 fixture 状态、认证后的独立 HTTP/echo和原下载客户端实转发共同证明恢复，再推进集中清理。每次依赖发布、生命周期与集中清理前都有实际就绪检查，进程存在不作就绪证明。相对实际 expires_at 的拒绝 {expiry.get('latency_seconds','not_run')}s，加入 Controller 时钟偏差上界后 {expiry.get('conservative_latency_upper_seconds','not_run')}s，原门槛12s；恢复后过期身份删除与真实cleanup {expiry_checks[0]['elapsed_seconds'] if expiry_checks else 'not_run'}s≤90。原订阅 task/工件摘要/确认事实重启比较见 JSON。

D 从同完整尾段双身份共享一个 listener，进入新完整策略 Pin独立 listener；真实用户编辑的旧 Pin合法409，新 Pin重新review发布，第三订阅 confirmed、download-link、完整HTTPS下载及真实转发。入口 Agent短时离线时提交原 DELETE，链接失效但 cleanup pending，下游两个 Pin listener保持，未撤销两身份存量流继续且 kernel PID/start不变。仅一次显式归档请求取得预期 DEPENDENCY_IN_USE409并先保存响应。恢复原 Agent后等待原删除真实 cleanup confirmed，再以原 body/key重放、核对任务，才归档新路线。离线起点到新 Pin端口回收 {offline.get('elapsed_seconds','not_run')}s≤90；该JSON子阶段pass不代表D整例pass。随后读取Ubuntu终端节点Unix API身份时，`peer_pid == owned PID`断言失败，停止后续依赖步骤。恢复后旧两流继续的再次检查、单身份删除、最后引用释放/最终三池重绑和普通恢复防复活均not_run。离线时尚未分配的cleanup_task_id正常分配，原安装任务及分配后的清理任务重放保持。

A最终实绑使用TCP listen与UDP独占bind，所有节点共用从最后归档回执开始的90秒窗口；同时列出请求起点保守上界。前后kernel PID/start与Unix SO_PEERCRED一致，FD/inode/owned socket事实留证。A取得产品释放事实后才做普通Agent恢复，端口不复活、路线历史不变。D没有到最终释放，不能用收尾停核释放端口代签；两例最终stop-runtime均只作宿主收尾。

## D中断：T03-R06-F01，身份取证断言未归因

06:14:45.467135入口Agent离线；原DELETE于06:14:45.756476发出、06:14:46.460486收到202，公开身份revoked、链接404、cleanup pending。06:14:50.762289收到预期归档409；06:14:51.758856下游两listener及旧身份流保持、三kernel身份与离线前相同。06:14:57.886778观察原删除cleanup confirmed并重放；06:15:05.278961收到新Pin归档202；06:15:09.953650新Pin下游真实重绑完成（24.486572s）。

紧接着Ubuntu终端n1的`runtime-proof` RPC失败，远端日志明确停在`assert peer_pid==int(proc.name)`，不是HTTP/业务409。该终端原kernel PID149972/start42842088，离线前及离线中Unix peer也为149972；失败后的owned进程快照仍有同PID/start，原API路径Unix inode1349257仍被记录。Alpine恢复后身份证明已成功；Ubuntu终端失败使额外Ubuntu入口的恢复后身份证明尚未执行。

原助手在断言前没有保存这次实际SO_PEERCRED pid/uid/gid，因此**不能把失败唯一归为助手bug，也不能证明API被其他进程接管或判产品绝无问题**。现场进程未更换不等于Unix peer验证通过。原源码/RPC失败响应/远端断言日志/最后快照完整保留，D整例保持fail，未更换任务、换Pin或重跑产品。快照中的剩余旧端口仍有两个有效身份引用，不记为最终释放失败。

最小后续诊断应在保持严格断言的前提下，先私有记录expected PID/start、实际peer pid/uid/gid、API路径inode与owned FD对应、原RPC和时间，再断言；若peer确与owned实例不同，检查真实Unix API所有权、重绑定与恢复fence，不放宽校验。当前没有唯一因果证据支持产品补丁。本轮状态已按约定正常收尾并删除，不能在同一状态继续；不另建替代状态挑绿。

## 旧问题映射与证据边界

R05 的 B反向完整历史、C原同号前缀、E反向共享保持原通过报告，未重跑。其最后请求起点保守上界分别18.057208/6.807731/3.577773秒；不将本轮称为修复这些成功项。R05 A、D原失败、源字节及停止点保持，不追认旧轮pass。

| 原问题 | 本轮对应事实与限制 |
| --- | --- |
| R06-P01 / T03-R03-F02 / T03-R04-F01 | A完整正向最后引用通过，结合R05 B补正常完整历史双向阳性；D入口删除/新Pin回收通过但后续身份取证失败，完整共享末段不签；原失败记录不改。 |
| R03-L01 / F04 | A保留完整生命周期与精确原task/artifact重启、离线到期/删除和最终引用；双向旧阳性保持。 |
| R06-P02 / T03-R03-F01 | D再次到达新策略Pin和第三完整下载位置，旧Pin409仍合法；不宣称自然调度证明精确HTTP/worker race或唯一旧事故根因。 |
| T03-R02-N02 | D完整普通HTTPS下载/真实转发取阳性；原HTTPS-reset未唯一归因，不改TLS/超时。 |
| R01-F02 / R05-P02 | 原同号SS TCP29443/Hy2 UDP29443与显式false沿用R05 C证据，本轮不重复。 |
| T03-R03-N01 / T03-R02-N01 | 本轮只必要路径预检；旧单次超时与未测大池保持历史状态。 |

**出口故障清理边界保留：**本轮A正常恢复出口后才集中清理；若故障时没有自然进入 cleanup pending，不额外制造第二完整故障场景。R05 A出口持续不可用时 applied=true/verification=failed/cleanup=pending/RELEASE_FAILED及90.839秒失败仍是真实事实。本轮不证明那个原持久删除/task在同历史恢复后的有界自动收敛，不能据助手遗漏断言产品绝无问题。最小后续应只针对同一意向的出口中断→授权/链接失效→pending→普通恢复收敛，禁止新operation、写SQL或强制放端口；授权隔离/撤销及恢复清理不能作为范围缩减而删去。{'本轮未新增可确认的核心产品缺陷；这一故障恢复属于待补证边界，不能写成已修复或已排除的缺陷。' if passed else '当前失败最小因果时间线和处理建议见证据补记，不擅自修复产品。'}

精确迟到receipt/Origin/永久墓碑及HTTP/worker精确重叠沿用[R06组件证据](R06-evidence.json)，与真机自然调度分列；本轮未额外注入复杂反例。公开历史published为历史投影，实际清理由真实确认及物理重绑判断。

## 扫描、收尾和当前交付范围

准备阶段沙箱禁止SSH socket，保留准备失败，审批后才执行远端；准备失败没有运行产品或创建远端状态。助手AST/组合worker与有限离线顺序、响应先记录、严格404/409、原DELETE重放自检见证据。所有阶段保存实际源字节/hash。原55/50/30/90、客户端24和expiry12秒不变；仅已知观察busy/backoff/unavailable按原总预算有限重试，无换Pin或任意publish重试。

初始cookie/CSRF纳入记录秘密；准备/产品/失败/收尾/最终本地日志及精确公开交付按literal/JSON/base64/base64url/hex与实际私钥材料扫描。扫描文件数、模式数、结果和SHA绑定见JSON及私有delivery扫描；零匹配仅限记录模式。两例正常stop-runtime后确认自有PID/socket/监听清空才精确删除远端root，无seed；原宿主监听PID/start/服务/路由/resolver/OOM比较单列。**宿主例外：Ubuntu A前后运行服务摘要变化，D初始服务列表新增packagekit.service，D开始摘要与A结束相等；D结束较开始少fwupd/packagekit，激活/退出原因未采证，本轮未启停宿主服务，不声称服务列表完全不变。**原监听PID/start/EXE、路由/resolver和OOM另有保持证据；SSH监听进程命令摘要变化但PID/start/EXE相等，原差异保留。D最终服务名称采集为只读审计增强，不重跑产品。私有材料保留0700目录/0600文件，主机地址/SSH身份/配置/RPC/原请求键不公开。

{len(e['originalReportsSHA256'])}个旧报告/证据/工具/迁移摘要保持，四状态文档仅追加。T02 partial/interrupted及三条未跟踪保护目录不读实现、不运行、不删除、不提交；001–011冻结、012–021保留。并行I04-P0只写其三个规划文档，与本轮独立，本轮不改动/暂存/提交它们。

{'底座证据支持推进快速配置代理的核心前端实现，但本轮没有启动开发或启用live前端。' if passed else 'A正常完整历史底座可签对应实测路径；D身份取证失败及共享末段缺证仍开放，完整核心运行链暂不签收。I04-P0的独立范围规划和界面准备可继续，本轮不启动live接线或擅改产品。'}用户首版目标已收敛为快速配置代理，重点是“客户端→国内中转机→境外出口机”，两段均支持注重流量特征的加密协议，VLESS/REALITY/Vision优先。本轮只证明相应已到达的清理/恢复底座；**连续两段VLESS/REALITY完整流程须后续专项验收**，不追加本轮远端组合，不声称真实国内环境抗识别或首版整体可交付。核心保留普通HTTPS/CSRF/mTLS、精确Pin/授权身份隔离、真实转发、撤销/到期与清理恢复、防复活。可缩减或后延GUI完整URL导入、真实默认TUN、IPv6、公网/三层DNS、指定接口、业务UDP、T07、容量/100+积压及断电/改时钟/坏key扩展矩阵；这些未验功能不算原完整v1已交付。出口持续故障后的同意向恢复边界仍需明确登记，不能用非核心删减掩盖。

交付后停止，不开聊天/子代理、不发跨会话消息、不push、不自动扩大回归、修产品或进入开发阶段。逐步骤、预算、原task/Pin/工件摘要、原始私有证据hash、公开白名单阶段日志和主机收尾见[T03-R06-evidence.json](T03-R06-evidence.json)。
'''
(ROOT/'documents/backend-delivery/T03-R06.md').write_text(text)
print(json.dumps(dict(phases=len(phases),counts=dict(collections.Counter(p['result'] for p in phases)),coreFrontendImplementationEligible=passed,fullOriginalV1Accepted=False)))
