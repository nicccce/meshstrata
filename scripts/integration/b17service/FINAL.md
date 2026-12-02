# B17 本地正式平台验收：controller-only / both 通过

2026-12-01，Asia/Shanghai。Ubuntu/systemd 与无 OpenSSL 的 Alpine/OpenRC 均通过
本次 controller-only 和受支持的两段式 both 验收。**未发现确定产品断点。**
机器证据：[evidence.json](evidence.json)；准备阶段 [RESULT.md](RESULT.md) 和失败
原件保持原样。最终交接为 `/root/meshstrata/.local/b17-service-acceptance.json`。

本次使用归档 `controller-service-v1.tar.gz`，SHA256
`4f9179499b4180b58c2e01a6619efaeb212488da7af546ce4a6c7bb35264afe1`。
最终 handoff 与 REVIEW-PINS 原字节一致，状态为
`candidate_ready_for_independent_platform_acceptance`，没有沿用旧的空摘要。
先核对已认可的归档、bootstrap、服务工具、公钥、manifest 与模板指纹，再由
正式入口验证 addon 与固定 B16 Node 包全部签名和载荷；每个平台内再次 verify。

| 绑定对象 | SHA256 |
| --- | --- |
| addon 独立公钥文件 | `2e496228d5a143837372f4685004062601a0a9e82d75f7f582f4b80f14f5c1e8` |
| 服务工具 | `34fcbcb44a0f845686b847df928df46959cfe2b3f55f7cacf5a47cf39df8e7a0` |
| 固定 Controller | `50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa` |
| 固定 Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| Controller systemd 模板 | `64b31f0067d24072e41fc40b2193ff29889bc313cc00d1d81f4dbc365d4ed029` |
| Controller OpenRC 模板 | `4257f3c71d9282f55671ea06783a5de112ece41046567e4acac08f01ad136bed` |

addon manifest SHA256 为 `d69578f7…`，源码摘要 `09ad559d…`；机器证据给出完整值。
底层仍是已锁定的 B16 local RC1 归档 `48b58d2e…`，Node SHA256SUMS `7babec43…`，
独立 B16 key `9f76c35d…`。实际安装意向分别绑定这份 Product digest 和 addon
SHA256SUMS `d4cc7447…`；不是将 archive hash、清单 hash 或旧 RC4 混成同一种指纹。
Controller/Agent 沿用固定 B16 字节及其 `i04-b16-local-rc1` 版本；服务增量没有重建它们。
本轮实际运行进程 `/proc/PID/exe` 与上述完整指纹对应，原 Node 模板也与签名包匹配。

| 实测项 | Ubuntu24.04.3 / systemd255.4 | Alpine3.22.2 / OpenRC0.62.6 |
| --- | --- | --- |
| controller-only 正式安装 | 原意向在夹具权限修正后续装通过 | 干净首装通过，始终无 OpenSSL |
| 实际 Controller 专用 UID | 997，meshstrata-controller | 100，meshstrata-controller |
| HTTPS 正常管理员登录与健康 | 正常 CA/SAN 验证、登录成功、ready | 同左 |
| 重启保持状态 | 普通节点目录记录、管理员、配置及 CA/主密钥/叶密钥保持 | 同左 |
| 重复安装 | 不提供旧口令也成功；不重置管理员/轮换密钥 | 同左 |
| both 首段 | 正式 --role both 无节点输入退出3，node_setup_required；Node尚未安装 | 同左 |
| 正式受限节点输入 | 实际生产 UI 新建节点、明确认可计划/信任并下载；0600原字节转移与消费 | 同左 |
| both 续装与真实 ready | 冻结 B16 Installer 真实服务/report；显式apply/current observation | 同左 |
| 实际 Agent 专用 UID | 996，与Controller不同 | 101，与Controller不同 |
| 无输入重复 both | 不再提供管理员/节点输入，原 Agent PID 和身份保持 | 同左 |
| 独立停止 Controller | Controller退出，原Agent PID/本地健康保持；恢复后原身份认证重连 | 同左 |
| 独立停止 Agent | Agent退出，原Controller PID/HTTPS登录/健康保持；随后节点恢复 | 同左 |

both 节点阶段复用本平台已验的同一 Controller 安装前缀，先实跑退出3，再运行正常
受限输入的续装；没有把它说成另一轮全新冷装或升级。该重入路径由正式安装器支持。
两份服务没有实际相互停止依赖；原PID保持与各自健康均由已安装服务/进程确认，
不是只检查模板存在或启动开发二进制。

节点输入确实来自正常正式页面，不手编计划 JSON：已安装服务提供页面，正常 UI
登录、Nodes 入口、新建节点、明确公开准备策略及本机信任，然后下载既有 setup.v1。
浏览器保存输入、传入本机受限0600文件、签名 addon 转交冻结 Installer 的字节 hash
一致。两个浏览器共50次静态资源响应全部200且实际字节匹配固定 B16 manifest，
pageerror=0。管理 control CA 由正常受信管理员节点流程获得、独立重算 DER 指纹；
未将 Web CA 冒充控制 CA。Web TLS 使用文档支持的 import 参数和自有 P256 测试CA，
正常 API 验证 CA/SAN，浏览器对该自有证书使用已批准 SPKI 固定信任。

服务健康、控制连通和业务转发明确分开。B17返回 both_installed 只证明安装/健康，
Node报告接受后本轮还显式apply并取得当前观察；独立启停期间检查本地健康与认证
重连。**本轮没有发布新线路或用客户端执行新的业务转发**，也未重跑备份、四协议、
远端T04、正常外部DNS、公网/NAT、OS TUN或整机冷启动矩阵。node-only原证据单独
引用已接受的 B16 结果，没有把旧转发当成本轮证明。

首个运行断点保留为 `ubuntu-probe1`：正式入口退出1/
`B17_CONTROLLER_CONFIG_INVALID`。核对后证实夹具 umask 将公开 `/opt` 建为0700，
导致专用 UID 无法执行同一合法二进制。只读 version/check-config 两项在修改前均
失败，将**仅自有薄根**的公开/opt恢复0755后均成功，配置hash和角色字节未变。
`ubuntu-probe2` 使用原 CA、策略、管理员输入和安装意向续试通过；没有手修产品
配置、重生成密钥、换CAS或删除原失败。Alpine先修正同一未使用薄根问题再实跑。

| 分段自动化计时 | 秒 |
| --- | ---: |
| Ubuntu 初次夹具断点 | 6.459 |
| Ubuntu 控制端前缀成功续试 | 34.407 |
| Alpine 控制端前缀成功 | 34.881 |
| Ubuntu 正式页面输入、both与独立生命周期 | 86.392 |
| Alpine 正式页面输入、both与独立生命周期 | 196.840 |

这些是独立段的实测墙钟，含验签、服务操作、浏览器及恢复，不拼成一次顺利冷装，
不作人类安装时长或RTO承诺。所有失败/前缀/续跑均绑定同一 addon 与固定 B16 角色。

环境沿用已准备的薄根：原已停止 B16 用户空间的usr/bin/sbin/lib在新namespace只读
共享，仅新增约8MiB可写etc/var和独立opt。PID/mount/net/cgroup/UTS/IPC均自有，
两平台严格串行，共享宿主内核；没有在宿主或历史远端安装。当前 source B16 配置、
身份、材料及原二进制指纹再次核对未变，RC4归档/manifest也保持原指纹。

磁盘按本轮实际重新核算。开始约433MiB，两平台完整安装后最低约141MiB，保持了
128MiB预留，没有填满宿主。全部服务正常停止、init退出、专属cgroup移除后，逐项
验签/哈希并回收了本轮8个可从固定包精确重建的安装二进制副本，共293564444B
（约280MiB），余量恢复约420MiB。**75份配置、数据库、身份、密钥、所有权标记、
模板与全部结果均保留并逐文件比对未变。** 清理收据给出每份源/目标及hash；冷证据
根在再次启动前须先执行：

```sh
python3 scripts/integration/b17service/binaries.py restore .local/b17service/run1
```

恢复仅从重新验签的同一冻结包重建相同0755/root二进制，不改用户状态；不是产品
升级/恢复工具。已有旧B16根与发布包没有被清理。各运行敏感值扫描、最终40份私有
日志/81种已知秘密变体扫描无命中；公开交付也按已知秘密值检查。全部自有进程、
监听和cgroup已收尾，私有证据在 `.local/b17service/run1/` 的0700目录保留。

可签收的组合是**该B17签名服务增量 + 精确固定B16 local RC1** 的本地
controller-only及受支持的两段both行为。原B16/RC4归档不会因此自动多出安装角色，
也不扩展到原位升级、未知目录领养、既有恢复目录的服务重接线、长效证书自动续期
或生产签名授权。这些适用界限继续遵守原交接。没有产品修改、暂存、提交或push。
