# B16 schema 15 冷备恢复增量（2026-12-09）

本批仅修改恢复代码和测试，未签包、未构建 Controller/Agent/Installer、未部署、未执行 Git 写入。新增能力尚须由新发布 profile 固定实际角色摘要后做独立安装/恢复验收，不能直接换入旧签名介质。

## 行为与兼容边界

公开 `Backup`/`Restore` 继续先验证可信 Node 包、公钥文件指纹、正式签名和精确文件索引。ReleaseSHA256、BuildCommit、ControllerSHA256（含显式 composite Controller）、AgentSHA256 的归档绑定保持。恢复仍是冷状态、一致 WAL 快照、独立空目标原子发布，不迁移旧备份、不倒退现有 Agent 状态、不接管系统服务。

恢复工具现在明确接受两组已签源清单：连续 001–012，或连续 001–015；后者还要求名称为 `013_b13_node_metadata.sql`、`014_b13_location.sql`、`015_b16_log_policy.sql`。13、14、16、缺号或替换未知迁移名均拒绝。数据库版本必须与选择的签名 profile 一致，不会通过 `storage.Open` 隐式迁移备份或恢复数据。

schema 12 继续输出原 `meshstrata.recovery.v1` 字段集合：新增的可选字段不写入旧归档，旧备份无需添加标记。若用旧 profile 收到新的持久管理控制记录，会明确拒绝，避免静默丢状态。schema 15 在认证加密的 manifest 中新增 `release_schema:15`，并对每个组件写明 `log_policy.present`，存在时同时记录文件 SHA256。缺失标记、缺失预期文件或摘要不匹配均拒绝。旧工具不应接受 schema15 归档；旧精确 profile 仍由旧介质独立使用。

## 管理策略控制文件

只额外收取 Controller/Agent 各自的 `state/logs/.managed-policy.json`。其他日志条目、日志锁、`.managed-policy.json.tmp` 均不读取或收集；恢复布局也拒绝这些条目。控制目录须为原状态 UID 所有的 0700 真实目录，文件须为同 UID、0600、单链接普通文件，最大4096字节；symlink、hardlink、FIFO、宽权限和格式错误拒绝。

恢复投影严格校验全部必填字段、重复/未知/null 字段、管理基础级别及限额、authority、修订、boot ID、boot 截止、consumed/restart_ended 组合。Controller 控制记录的 authority 还须匹配其一致数据库中的 instance ID。Agent 独立恢复不猜测另一 Controller 的 authority；保留收到的原值与高水位，原管理器继续拒绝较低修订或不同来源。schema15 数据库额外校验基础日志策略、激活与截止，并核对定位凭据引用目的/撤销状态；既有凭据解密验证覆盖 `location_api`，不调用外部 provider。

控制文件在备份、验证暂存和恢复发布期间保持原始字节，不调用管理器重写源文件，也不重算 UTC/boot 截止。同 boot 的有效租约只保留原截止；到期、boot 截止已过、跨 boot 或已消费的租约由现有管理器安全恢复基础级别并持久化消费状态。恢复不能把已消费记录变成新 debug 操作。缺少控制文件明确表示该组件没有已接受的持久管理记录，不制造“已确认”报告；尚未接受的更高全局期望仍由普通认证控制流程处理。

数据库中 B13 手填/显式清空/监管/标签、定位配置及密文，和 B16 configured、debug_until、幂等回执随同一致快照原样保留。若恢复的 Controller 期望落后于仍运行 Agent 的高水位，仍须人工协调最新期望，不能删除控制文件/更换 instance ID 来绕过冲突。快照之后的撤销、口令或密钥变化仍需要原有隔离核对。

## 验证结果与限制

同批日志：`/root/meshstrata/.local/b16-recovery-schema15/targeted-final.log` 和 `vet.log`；交接索引为 `/root/meshstrata/.local/b16-recovery-schema15/ready.json`。

16 个顶层测试（另含 schema12/15 和四个租约分支子用例）通过，`go vet` 三个限定包通过：

- 原 B16 **真实签名 Node 包**、独立固定公钥 hash，经公开 `Backup`/`Restore` 入口，对测试自建 Controller 数据完成冷备和空目标恢复；旧 profile 拒绝 schema15 库且不发布归档。
- schema12/15 使用小型“角色已验证”fixture 进入同一私有数据流水线，执行真实 SQLite/凭据校验、AEAD、归档、暂存、原子空目标恢复及会话清除。新 schema 的 B13 清空/标签/监管、定位密文与 B16 回执均保持。
- 精确 Product/Commit/Controller/Agent/schema 不匹配全部拒绝，失败目标不存在；已存在目标由公开入口拒绝。
- 只收控制文件、存在性/authority 绑定、格式/权限/链接/FIFO 拒绝；真实管理器加载恢复文件，验证 cross_boot、UTC过期、boot过期、consumed 不重开、低修订/不同authority拒绝，以及同boot有效租约/原请求重放不改原截止。

没有生成或签署新的 schema15 产品包，所以 schema15 的新签名/新 profile 公开验证入口须留到发布批次；本批没有读取历史用户备份私钥。schema15 流水线的角色字节为测试 fixture，不能算正式二进制、平台服务、完整 Agent V2 冷备或浏览器验收。Agent 控制文件经过采集/格式校验与真实管理器恢复测试，完整身份/checkpoint/原路径镜像仍沿用现有 native validator，需在新签包独立验证一个实际 Agent-only 冷备恢复及 Controller+Agent 组合。宿主时钟/boot 没有修改，过期和跨boot分支使用明确构造的持久记录。

## 资源与复跑

所有 Go cache/scratch/test TMPDIR 使用已有独立 tmpfs 下本批专属目录：`/tmp/meshstrata-logpolicy-final/b16-recovery-schema15-check/{cache,scratch,runtime}`。没有使用 QA 正在运行的父 `/tmp` 做编译暂存，没有清除其他会话缓存/产物。恢复实现中的暂存路径现在遵循标准 `TMPDIR`（默认仍为系统临时目录），目标发布阶段继续在目标父目录内原子 no-replace。

在仓库根目录、专属目录仍存在时复跑：

```sh
export GOCACHE=/tmp/meshstrata-logpolicy-final/b16-recovery-schema15-check/cache
export GOTMPDIR=/tmp/meshstrata-logpolicy-final/b16-recovery-schema15-check/scratch
export TMPDIR=/tmp/meshstrata-logpolicy-final/b16-recovery-schema15-check/runtime
export CGO_ENABLED=0 GOMAXPROCS=1 GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off
MESHSTRATA_RECOVERY_LEGACY_RELEASE="$PWD/.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node" flock -w 120 .local/cache/backend-check.lock go test -mod=readonly -p 1 -vet=off -ldflags='-s -w' ./agent/backup ./controller/internal/backup ./controller/cmd/recovery -count=1 -v
flock -w 120 .local/cache/backend-check.lock go vet -mod=readonly -p 1 ./agent/backup ./controller/internal/backup ./controller/cmd/recovery
```

未提供 `MESHSTRATA_RECOVERY_LEGACY_RELEASE` 时，仅可选的原签名包公开入口测试跳过，其他用例仍执行。该环境值只指定只读原签名包，测试使用内置独立认可 hash，不从待验包自证。实际恢复 CLI 可设置由管理员认可、容量充足的私有 `TMPDIR`；保留原 `--ack-services-stopped`、`--ack-snapshot-boundary`、Node 原路径确认及密钥分管要求，所有 key/配置路径仍走原受限文件输入。

## 本批精确改动路径（独立审核，不混入 Logs 功能提交）

```text
agent/backup/validate.go
agent/backup/log_policy.go
agent/backup/log_policy_test.go
controller/internal/backup/archive.go
controller/internal/backup/database.go
controller/internal/backup/recovery.go
controller/internal/backup/log_policy.go
controller/internal/backup/log_policy_test.go
controller/internal/backup/schema15_test.go
documents/backend-delivery/B16-schema15-recovery.md
```

`controller/cmd/recovery` 已参与编译/检查，CLI 参数无需新增，源码未改。没有修改安装器、升级器、迁移、日志管理器、Agent/Controller 运行接线或前端。本地 ready/日志不作为源码提交；主协调统一审核合入。
