# 持续出口恢复修复：固定组合的本地服务增量

本增量复用已独立通过 [连续恢复专项](../../scripts/integration/coreegress/RETEST-RESULT.md)
的 Controller `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0`，
原 B16 Node/Recovery，以及 B17 的原服务模板。仅新建固定组合的服务适配工具和签名
索引，不重编 Controller、Agent、Mihomo 或 Recovery。当前是本地候选；正式服务
安装与该恢复 profile 的独立验收另列，不能用业务专项通过替代部署签收。

**已验证的部署与恢复范围（2026-12-02）**

- Ubuntu/systemd 已通过正式 both 安装、有效及已撤销订阅检查、综合冷备与空目标恢复。[首次独立交付报告](../../scripts/integration/coredeploy/RESULT.md)
- Alpine/OpenRC 在已安装的 both 实例上通过了 Controller 与 Node 独立启停、综合冷备与空目标恢复。恢复后以原 UID 运行普通 CLI，原节点重连，有效订阅可以转发，已撤销订阅被拒绝。[Alpine 增量验收报告](../../scripts/integration/coreopenrc/RESULT.md)
- Alpine/OpenRC 干净实例直接安装 both，首段按设计退出 3 并返回 `node_setup_required`。从正式页面取得节点输入后，续装退出 0，两服务健康，HTTPS 返回 200，页面显示 current ready。旧续装超时在这次运行中未重现。[干净首装报告](../../scripts/integration/coreopenrc/FIRST-INSTALL-RESULT.md)
- 已有节点更换计划时，先前的 `SETUP_LOCAL_MISMATCH` 已定位到验收工具丢失标准输入。冻结 Agent 在新建的本地节点上用原身份完成续认，过期计划和错误输入仍被拒绝。受管节点的操作步骤见[续认与分诊说明](NODE-SETUP-RENEW.md)。

## 取得三个完整输入并建立信任

1. 原 B16 `meshstrata-b16-local-rc1` 完整目录，原签名/清单不变。
2. `controller-egress-recovery-v1` 完整目录，归档 SHA256
   `79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee`，
   公钥文件 SHA256 `d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781`。
3. 本次 `egress-service-profile-v1` 小增量及其独立批准的公钥、入口与工具指纹。

本机确切路径和完整摘要在 `.local/core-egress-deploy-handoff.json`；不是公开下载。
当前根卷不足以再存全量包，新工具/小归档放在自有 `/tmp` 交付目录。移到批准的离线
介质再交付，保持三个输入的原字节与签名；不需要把大包复制进小增量目录。

当前小归档 SHA256 为 `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb`；
服务工具 SHA256 为 `83a82e2eff609dadb61858557081997512460145a6905fb85e0a813adbe6ac4b`，
新公钥文件 SHA256 为 `f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14`。
bootstrap 沿用 B17，SHA256 为 `9e507c13a1ac9f7dce3d76943611e0f1b65f2c71fe4ccbbf680b832d81efd543`。
这些是待独立认可的本地候选指纹，不宣称生产签名授权；认可后可直接用于以下命令。

新 bootstrap 沿用已验 B17 字节，先按独立认可的 SHA256 核对脚本；脚本检查批准的
服务工具与公钥摘要，工具校验新增量签名/载荷和编译模板，再分别校验原 B16 Node、
原 B16 Recovery 及补丁 Controller 的原签名、完整清单、角色和固定摘要。
Alpine 目标仍无需 Python、Go 或 OpenSSL CLI。

以离线介质上的实际路径定义普通管理员入口（只有路径和公开信任参数）：

```sh
B16=/media/meshstrata-b16-local-rc1
DELTA=/media/controller-egress-recovery-v1
ADDON=/media/egress-service-profile-v1
svc() {
  sh "$ADDON/controller-service.sh" \
    --trust-key /media/trusted/egress-deploy.pub \
    --trust-key-sha256 f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14 \
    --service-tool-sha256 83a82e2eff609dadb61858557081997512460145a6905fb85e0a813adbe6ac4b "$@" \
    --product-dir "$B16/roles/node" --product-trust-key "$B16/review-key.pub" \
    --product-trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678 \
    --controller-delta-dir "$DELTA" --controller-delta-trust-key "$DELTA/review-key.pub" \
    --controller-delta-trust-key-sha256 d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781 \
    --recovery-dir "$B16/roles/recovery" --recovery-trust-key "$B16/review-key.pub" \
    --recovery-trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678
}
svc verify
```

随包公钥不自证。先独立批准上面固定指纹及本次新工具/公钥的实际摘要，不从未验证
服务器取信任。工具没有任意 `--controller-sha256`、产品包放宽或覆盖既有实例入口。

## 干净 Controller-only / both 首装与生命周期

Ubuntu/systemd 和 Alpine/OpenRC 使用同一原生静态工具。正式服务必须在实际平台
安装；`check-input --platform` 只是无写入的公开策略检查。

```sh
svc check-input --platform systemd --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
svc install --role controller-only --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
svc status
svc health --component controller
svc stop --component controller
svc start --component controller
svc restart --component controller
```

管理员审批公开策略、隐藏输入初始口令；自动化可明确添加 `--approve-local-policy`
和 `--admin-input-stdin < /private/admin.input`，沿用受限的既有 username/password
输入，不把口令放 argv/env。普通用户不用手编产品配置 JSON。

本地 TLS 叶证书仅 24 小时，用于独立批准 CA 的本地验收；长期管理 HTTPS 应用
`--tls-mode import --tls-cert-file /private/web-chain.pem --tls-key-file /private/web-key.pem
--web-ca-file /private/web-ca.pem --web-ca-fingerprint APPROVED_WEB_CA_DER_SHA256`。
原 CA/SAN/链、私钥权限、隐藏口令、失败恢复和 renew-web-tls 语义均沿用
[B17 指南](B17-controller-service.md)。Web CA 与节点 mTLS 管理 CA 分别批准。

`both` 先把 role 改为 both；退出3、`node_setup_required` 仅表示 Controller 已装好。
普通登录页面取得本机节点的 plan/enrollment_token，再执行：

```sh
svc install --role both --node-input /private/node-setup.input --node-ca-file /private/control-ca.pem --node-ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_OR_MESH_IP:8444
svc health --component node
```

仍调用原签名 B16 Installer，不修改原节点包的旧 Controller 字节。节点身份、服务、
路径与控制端独立；报告接受后仍需页面明确 apply 才表示业务 ready。各自使用
`--component controller|node` 启停/重启。重复安装及中断续试须用本增量的原签名
清单和同一批准策略；新 addon 摘要写入安装意向，原 B17 意向不匹配会拒绝，不能
接管或原位升级旧 B17/健康服务，也不要求删旧实例来绕过。

控制服务路径仍为 `/opt/meshstrata-controller/meshstrata-controller`、
`/etc/meshstrata-controller/controller.json`、`/var/lib/meshstrata-controller`，
账号为 `meshstrata-controller`。配置/安装意向 root 所有，密钥及 state 按服务
UID/GID 分权。模板、Node 行为和日志限额沿用原 B17/B16。

## 精确版本冷备和空目标恢复

新增 profile 为 `b16-egress-controller-v1`：B16 原 Node 清单
`7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29`，
Controller 为补丁 `ec73363b…`，Recovery 为原 B16 `e3eeefac…`。
适配器向原 Recovery 固定传入 `-controller-binary` 及其批准摘要；不接受管理员自选
hash。B18 归档中的 ControllerSHA256、ReleaseSHA256、BuildCommit/AgentSHA256
必须与本 profile 同时匹配。旧 B16/RC4 备份仍用各自原入口/工具/profile 恢复；
不能为了接受它们而省略补丁 Controller 参数或重写旧 manifest。

```sh
mkdir -m 0700 /separate-recovery-keys /private-backups
svc recovery-keygen --output /separate-recovery-keys/profile.key
svc stop --component controller
# 本机 both 若同时备份节点，先按原工具 stop node，确保其 owned runtime 也已停止。
svc backup --key-file /separate-recovery-keys/profile.key --output /private-backups/controller.msb --ack-services-stopped
# 同一窗口的 both 组合归档：额外 --agent-config /etc/meshstrata-node/agent.json
```

备份只接受本适配器拥有且实际 Controller 字节吻合的已安装实例；未决配置先完成
原操作再备份。备份不会帮忙停服务，B18 继续取得 process.lock、拒绝存活 runtime，
并通过 SQLite VACUUM INTO 包含已提交 WAL。归档包含数据库、当前及历史主密钥、
Web TLS 和配置；管理 CA 私钥仍在数据库密文内，依赖主密钥。节点材料、墓碑、
checkpoint/outbox 边界及密钥分管见 [B18 指南](B18-recovery.md)。不包括服务安装
意向或日志，不把数据恢复伪装为已安装系统服务。

在独立空主机/隔离目标，预先按备份记录安排原服务 UID/GID 和可遍历的父目录：

```sh
svc restore --input /private-backups/controller.msb --key-file /separate-recovery-keys/profile.key --target /srv/recovered-controller --ack-snapshot-boundary
```

目标必须不存在；错密钥、损坏、错 profile/版本、已有目标或中断继续采用 B18 的
校验和原子 no-replace 发布，拒绝覆盖健康实例。恢复回执成功后先保持隔离，以原
服务 UID 使用**同一已验证补丁 Controller**运行：

```sh
su -s /bin/sh -c '/media/controller-egress-recovery-v1/meshstrata-controller run -config /srv/recovered-controller/controller/config.json' meshstrata-controller
```

这是明确的普通 CLI 恢复运行步骤，**不自动接线/认领为 B17 正式服务**，也不在
旧安装目录上恢复。恢复后的系统服务接线不在本增量支持范围。当前原服务 UID/GID、
CA/SNI、批准 URL/端口及私密路径必须可用；只在原实例已停止且恢复副本独占身份时
使用。恢复清空管理员 session，保留管理员密码，需正常 HTTPS 重新登录。

包括节点的归档还需 `--ack-original-node-paths`，遵循返回的 `node_views` 将恢复
image 仅在独立空节点映射到原逻辑 state 路径，再以原 UID 运行原 B16 Agent；
不能修改绝对路径/digest、复制身份给第二个在线节点或挂载遮蔽健康 state。
单独 B16 节点备份继续使用原 B16 恢复入口，不必强加本 Controller profile。

开放前核对最新撤销与凭据变更的独立记录。快照内墓碑/epoch 保留；快照之后的
撤销、口令/token 重置、节点移除和密钥变更不在旧快照中，必须重新执行正常撤销/
轮换并等待确认，不能把“恢复成功”当成当前授权安全。较新节点墓碑不得被旧副本
覆盖。检查管理员登录、原身份重连/拒绝、原线路与订阅读取及真实受控使用后才放行。

## 空间、运行与验收边界

生产入口要求三个完整输入可读。Controller 首装沿用 B17 的“Controller 字节数 +
48 MiB”磁盘检查；Node 安装另有原空间检查。新工具约 11 MiB，小包不含重复角色。
入口和恢复动作会在目标 `/tmp` 创建自有私密执行副本，Controller+Recovery 约
52 MiB，另加服务工具与 B18 校验暂存；应至少留 128 MiB 可用临时空间，小规模
演练建议 384 MiB 可用内存，实际备份体积另计。原 B18 有界归档上限不是这些小规模
资源数字的保证。

本地构建只编译服务适配器，固定生产源码/模板，旧缓存只读复用且新增缓存/输出
放自有 tmpfs，不触碰宿主账号、服务或旧包；没有重做全量平台/协议矩阵。
候选的具体轻量检查与独立部署/恢复验收状态以本机交接和后续报告为准。
