# Schema15 冷备恢复独立验收｜2026-12-09

**本轮真实普通 CLI 全部通过。** 保留的schema15冷基线`seed1`、真实旧格式归档`legacy1`均直接复用；完整执行索引`.local/b16restore/run1`，24.42秒，无产品断点或夹具失败。精简证据见[evidence.json](evidence.json)，命令见[README.md](README.md)。

## 候选与信任

| 实际输入 | SHA256 |
| --- | --- |
| Recovery | `aa7ada1f25d6018b772e96d94030d9e3de063e5406478e182e371b7c3195875a` |
| Controller | `9e6b5fa31ea9f0228fddebb2edce9327670af5c716cefce322a038a013a3d36d` |
| Agent | `0c6e2d4e436bfa8f16bb9b51090eff1b79038d8c9ffa541a7e86465b73ffb59e` |
| 新开发公钥文件 | `e4b544d929fd8de4e97831fee53c224f605a4f269238d8a1e5ce50609d461cb9` |
| schema15 Node签名索引 | `c9d37a1dbb90374b35c3e03da48cdc68c49e5c30e06127cdfa112ae7af82910d` |
| Recovery签名索引 | `59535535e12031e36ac5e2b672e9041bc5fb78f9fd412028ead7c6c7c9451c49` |
| 原schema12 Node签名索引 | `7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29` |

从本轮发布交接取得独立公开pin，重算公钥/完整索引/所有payload、验Ed25519签名、验证Node和Recovery的源码归档与inventory逐项一致、精确001–015/旧001–012，另验profile签名和角色绑定。新公钥**只在这套本地隔离开发恢复QA中认可，不建立生产信任**。完整profile和工具manifest摘要保存在机器证据。

Recovery实际版本`b16-schema15-recovery-dev1`，commit `5cf41e3388b0e157867ef76399113be0da96754b+working-tree.67195b8f6f23edf4`。Controller/Agent沿用真正的`dev/unknown/unknown`字节，未借新外层manifest冒称已重新编译。普通启动进程逐一核对`/proc/PID/exe`，运行结束再次核对角色文件摘要。

## 实际路径和结果

- **旧归档兼容：** 新Recovery读取原工具在真实schema12 Controller上生成的加密旧归档，正常restore至不存在的新目标；数据库仍为001–012，原Controller普通HTTPS密码登录成功。不是新工具自己造一个“旧格式”再自证兼容。
- **两类schema15冷备：** 对已停Controller、Agent及其自有Mihomo的seed1，执行正常keygen与Agent-only/Controller+Agent各一次backup。新恢复秘密和归档分离保管，源库及源管理策略未改。
- **先验真实文件：** 两类归档分别普通restore到新空目标。启动任何恢复服务前，逐字节核对管理策略文件，包括authority、高水位revision3、info/2048B/3份/6144B/120秒限额、原绝对/boot截止及`consumed=true`。组合库的configured、修订、截止与两条幂等记录保持；logs仅恢复控制文件，不含旧流、锁或tmp文件。
- **Agent-only离线启动：** 按正常node_views合同把恢复镜像映射至独立空的原逻辑state路径；原冷源仅移至自有保留路径，没有原进程运行。普通Agent在Controller离线时真实报告management revision3 / expired / info，原私钥身份hash不变。未删高水位、改checkpoint摘要、重新入网或重算租期。
- **组合恢复：** 原管理员会话被拒，备份点密码正常登录；原Node身份重连并确认同一管理策略。重放备份前的原debug请求/原幂等键，返回replayed/expired，截止与修订均不延长。
- **再次正常重启：** 还原后的Controller和Agent再次停启，仍为expired/info、原截止、revision3，并收到当前确认，没有续开debug。
- **精确拒绝：** schema12归档配15 profile、15归档配12 profile、旧12工具处理15 profile均返回`BACKUP_VERSION_OR_RELEASE_MISMATCH`，最终目标均不存在；没有隐式schema/profile迁移或覆盖旧输出。

两次backup约2.66秒；Agent-only/组合restore分别1.84/1.95秒；真实旧归档新工具restore2.27秒。包含正常签名包检查，不能把小样本耗时当作通用RTO。

## 收尾和边界

Linux x86_64、原UID0，独占mount/net namespace和512MiB cgroup，未使用或修改宿主服务/DNS/TUN。恢复工具解密scratch在自有RAM目录，全部命令走真正`meshstrata-recovery`公开CLI，没有调用测试专用preverified管线。

注册进程和自有runtime已正常停机，私有映射解除，**原冷源路径/字节归还且未变**；cgroup和RAM scratch移除，没有强杀/空间中止或父进程补救。内存峰值370,905,088B；最低可用根卷37,117,952B、/tmp58,109,952B、RAM卷874,889,216B。原始归档/独立恢复秘密/数据库/日志和私有回执保留，不入公开结果。没有重建角色、生成签名、复制大型包、修改产品或Git写入。

证据分层：源码会话交接记录中的16项组件检查属于单包/管线证明；本报告增加了**已签角色包+真实普通CLI**证明；尚不是完整离线介质搬移、Installer/服务安装或双平台发布验收。未独立实测跨boot、存活未消费debug冷备、壁钟回拨、较新的在线Agent高水位冲突/换authority、B13/定位密文数据、业务订阅转发或外部T04，不从本轮成功推定这些已通过。
