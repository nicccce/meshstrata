# 持续出口故障后的原 cleanup 意向恢复：本地修复候选

本轮针对固定 B16 RC1，保持 [D07](D07.md)、[T03-R05](T03-R05.md) 和原始失败证据不变。
这是 Controller 小型本地测试候选，不是完整发布、安装器升级包或生产签名。

**当前状态（2026-12-02）：** [独立连续恢复专项](../../scripts/integration/coreegress/RETEST-RESULT.md)
已通过：固定新 Controller 与原 B16 Agent/Mihomo，仅恢复原出口后 22.826580 秒内
原 cleanup 意向 confirmed、预留 released 且实际可重绑，撤销/幸存身份及最终引用回收
通过。原 B16 失败保持。[固定组合的部署与版本恢复入口](../deployment/CORE-EGRESS-DEPLOY.md)
已形成 `egress-service-profile-v1` 小型签名候选，公开入口轻量检查通过；
[独立交付结果](../../scripts/integration/coredeploy/RESULT.md)中 Ubuntu 安装与综合
冷备/空目标恢复通过，Alpine OpenRC 服务状态分歧仍阻塞整体部署签收。恢复后为同
UID 普通 CLI，未接线为系统服务。

独立实测在同一进程、同一原始 DELETE 下取得了真实终态：`applied=true`、
`verification=failed`、`rollback=failed`、`cleanup=pending`、`RELEASE_FAILED`。
只恢复同地址、端口及凭据的出口后观察 90 秒，原意向仍 pending；撤销身份被拒、
另一原身份恢复真实转发，但原入口的资源预留没有释放。较早恢复出口的另一案例
正常完成，但没有进入上述失败分支，不能替代它。

只读核对已停止的独立现场发现：Agent 已提交原 grant Origin 绑定的认证 restriction
confirmed 回执，Controller 的基线与 Hello 也已 matched；旧失败任务的较新 revision
却始终被 `I03BaseUsable` 拒绝。因此 cleanup generation 已推进，仍无法建立后继任务。
现场数据库、原报告、脚本和实例均未修改。

## 最小修复与安全门槛

只修改 `controller/internal/storage/queries/i03_gateway.sql` 的基线查询及 sqlc 生成文件。
没有修改 Agent、身份、端口归属、配置、schema、重试频率或认证协议。

只有下列证据齐全时，已知旧基线可以再次用于正常编排：

- 较新的阻塞任务确为原 B08 cleanup 的 applied/failed/rollback failed 终态，
  操作、入口、身份、listener、generation 和 grant 一致，原意向已撤销。
- grant 存在原 Origin 绑定的持久认证 confirmed restriction，当前有效摘要也有
  无错误 confirmed restriction；恢复的 Hello 与已确认 artifact 匹配。
- 当前证明的 Controller 接收时间严格晚于该失败任务的所有已存回执。
  重放旧回执不刷新接收时间；新失败或旧证明继续保守阻塞。
- 没有较新的 queued/running 阻塞任务。NodeSnapshot 仍要求当前 inventory、
  epoch、可信 artifact、所有 restriction 已确认，以及正常所有权/计划校验。

这只恢复编排资格；不把失败任务改成成功，也不直接写 cleanup confirmed。
原有 worker 按相同 cleanup operation 的持久 generation 创建后继任务，取得正常
cleanup 确认才释放引用和资源。失败任务、审批配置及原身份历史保留。

## 定向检查与复验条件

`TestI03AppliedCleanupFailureRecoversFromRestriction` 使用真实服务、SQLite、
加密 artifact 与原持久意向，仅模拟认证 Agent 的网络边界。固定 B16 生产源码下
阳性分支在 `GRANT_ORIGIN_UNCERTAIN` 处失败；仅叠加生成查询的修复后通过。
覆盖 pending restriction、缺失/错误 Hello、错误 grant Origin、unapplied failure、
pending rollback、旧证明重放和 queued 后继任务仍被拒绝，且后续正常撤销另一原
身份可完成。原终态 cleanup 恢复、迟到回执、离线 restriction 和续期历史三项现有
回归一起通过。测试不等于真实网络/系统服务验收。

固定源码来自 B16 的签名 source inventory；Go overlay 只替换修复文件并加载明确的
测试文件，不从移动工作树构建其他产品改动。项目 Go/mod 锁、B16 UI 字节与 Mihomo
保持原值。候选提供精确 source inventory、增量源码、构建参数、签名校验清单和
本地审核公钥；构建脚本为 `scripts/release/package-egress-recovery.py`。

本机产物、独立认可的完整指纹、实际 argv、日志及重跑条件记录在
`.local/core-egress-recovery-handoff.json`；该路径是本机交接索引，不是公开下载。
先独立认可公钥 SHA256，再用系统 OpenSSL 验签 `SHA256SUMS`，最后核验各文件；
不能仅因随包公钥存在就信任候选。验收者应在自己的新隔离实例使用新 Controller
和原签名 B16 Agent/Mihomo，以同一持续故障条件重跑：先保存原失败终态，再只恢复
原出口，观察原意向的自动收敛、原身份不复活、存活身份真实转发及最终实际端口回收。
不重启进程、不重放 DELETE、不新建授权、不改 SQL 或 validation target 刷新结果。

真实候选的上述独立复验已通过，见顶部当前状态；不追认历史失败为通过，也不代替外部 T04。
B16/B17 与各自 B18 manifest 的原绑定保持不变。新的服务适配器用独立索引绑定
已验补丁 Controller 与原 Node/Recovery，提供精确 profile 的冷备和空目标恢复入口；
不接管旧 B17，不将数据恢复冒称已安装系统服务，也不支持旧备份跨版本/profile 恢复。
不能替换冻结包文件后声称原签名/恢复绑定仍成立。
