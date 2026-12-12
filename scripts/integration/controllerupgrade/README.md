# Controller-only 升级只读预检：独立检查

2026-12-12，本组在已停止的真实安装产物上核对六项拒绝条件。全部通过，预检按预期阻止升级。

正式入口为 `scripts/release/controller-upgrade-preflight/main.py`，实跑摘要 `7106537c89469454df11dd7fb0a37c41851b6544826866d51f6064e6b433bb31`；固定 profiles 摘要 `57b51f08044c5d16b612ad6194cf38e91efd70f0177a26c613d0ed9ece66b31a`。执行各用例前后均核对同一入口/配置字节。精简实测见 [evidence.json](evidence.json)，复跑程序见 [qa.py](qa.py)；私有索引 `.local/controllerupgrade/run4`，共享交接 `.local/controller-upgrade-qa.json`。

## 已有真实证据

固定签名介质为 `b16-egress-observe-fix-v1` → `b16-schema15-install-dev1`：Controller `76405fe7…` → `131c166c…`，schema12 → schema15。正式只读入口实际核对两包签名、角色与 Recovery/service 绑定、源包组合源码和迁移前缀。没有启动目标 Controller、执行迁移或把旧快照回放当回退。

| 实际输入 | 出口码 | 结果 |
|---|---|---|
| 正确两个介质，packages-only | 3 | 包检查 verified，安装目标未检查 |
| 原 Ubuntu 正式 both 安装产物 | 3 | `CU_BOTH_ROLE_UNSUPPORTED` |
| 原 Alpine 正式 both 安装产物 | 3 | `CU_BOTH_ROLE_UNSUPPORTED` |
| schema15 已安装产物作为原版本来源 | 3 | `CU_FOREIGN_INSTALL_INTENT` |
| 自有空目录及带秘密哨兵的 OS 标识 | 3 | `CU_SOURCE_NOT_MANAGED` |
| 把目标介质传作源介质 | 3 | `CU_MEDIA_PIN_MISMATCH`，未声称源包已验证 |

每次输出都为 `upgrade_allowed=false`、`read_only=true`、`writes_performed=false`。正确包对还明确列出实际尚缺的三个能力：`CU_UPGRADE_TRANSACTION_MISSING`、`CU_SCHEMA_ROLLBACK_UNSUPPORTED`、`CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED`。这是预检的安全阻断，不能把“包已验签”或出口3当成可升级、可无损回退。

两份原版本 both 产物是此前正常正式安装所得；本次没有删掉 Node、修改 install-state 或重写安装意向来伪造 controller-only。旧轮次已收尾移除了部分程序副本；本次断在明确的角色拒绝，未用这些产物证明完整二进制/材料所有权检查。

## 不变性、输出与隔离

预检运行于维护机 Python/OpenSSL。真实 Ubuntu/Alpine 产物以自有私有 mount namespace 中的只读视图提供，仅把原自有只读 OS 的 `/usr` 接回以解析薄根的 OS 标识；没有在两系统本机执行 Python、安装 OpenSSL，或启动 native manager。因此不把本次写成无 OpenSSL Alpine 本机 CLI 通过。

三个实际安装产物共320个选定条目，包括系统账户、Controller/Node 配置、材料、程序目录、unit/init/runlevel、Controller 数据库及存在的附属文件。执行前后内容 SHA256、mode、UID/GID、inode/link、mtime/ctime 快照一致；访问时间因只读访问可能变化，明确不参与比较。真实产物保护为只读，未执行服务生命周期或数据库写操作。各拒绝均发生在 CLI 的 DB 检查之前，**这里的 DB 不变证明来自前后快照，不是 schema/SQL 适用性通过**。

捕获的 stdout/stderr 只留私有目录；检查真实私钥原始字节、PEM主体、编码形式及自有秘密哨兵未出现在输出。公开证据仅保留代码、计数、摘要和布尔值。用例共约60.54秒，私有只读挂载已卸载；没有新服务、安装、升级、备份或恢复操作，未改旧状态、产品、Git。

本组覆盖的两个旧实例均已安装 Controller 和 Agent，角色检查会在数据库读取前终止。单独安装 Controller 时，需要继续检查服务、数据库和存储空间。

## 复跑

前提是两个原介质、已有自有平台产物及只读 OS 基线仍存在，并使用全新私有索引。正常工具审批后执行：

```sh
unshare --mount --propagation private python3 -B scripts/integration/controllerupgrade/qa.py \
  --run .local/controllerupgrade/run5
```

该程序只读执行正式预检，所有产物视图均为只读，不启动服务；缺输入、入口字节在测试期间变化或首个拒绝不同均单列，不能作为产品升级失败。正式安装的独立 Controller 在运行中和停机后的检查见 [Ubuntu 单角色验收](single/README.md)。
