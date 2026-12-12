# Controller-only 升级只读预检

本入口用于普通本地管理员评估固定的两版 Linux amd64 开发介质及已安装 Controller。它只读文件、校验签名、查询本机服务状态并估算空间；不会安装、停启服务、持锁切换、制作备份、迁移数据库或恢复旧快照。原 [Node 升级入口](../../../documents/deployment/CORE-UPGRADE.md) 和 [schema15 首装入口](../../../documents/deployment/B16-schema15-first-install.md) 保持独立。

**当前这对版本尚不能准入升级，所有正常预检仍返回 `status: blocked`、`upgrade_allowed: false` 和退出码3。** 这不是要求管理员跳过检查：目标包的正式入口只支持首装，没有 Controller 升级事务和服务意向转换；12→15后也没有保持后续写入的降级机制。包验证通过、空目标数据恢复通过、同版重装均不等于 Controller 原位升级/回退。

## 固定版本与独立信任

| 项目 | 源版本 | 目标版本 |
| --- | --- | --- |
| profile | `b16-egress-observe-fix-v1` | `b16-schema15-install-dev1` |
| Controller SHA256 | `76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869` | `131c166c9a6d70a91385e440969abd1357d31e4e0fb8c30f8177744b5114d6df` |
| SQLite 支持版本 | 精确001–012 | 精确001–015 |
| Node 签名索引 | `7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29` | `34c28ea772faf981a1baba42322b77626d19cc32ad2519824f70653cc22693a1` |
| 服务签名索引 | `8dc2f57e0ceb074417a7318a9d94376d20b11b7c293b444b09fae06699eecb3b` | `0b6e18bec81867b2be544bbb1e0d58bc90895a7c474570804a3d0948bd19f9b2` |
| Recovery SHA256 | `e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21` | `a9b1ab4a944f6a1aaae60d4757ec0c8797fb6278f731180412f7052ddba600be` |

[profiles.json](profiles.json) 固定两版介质入口、传输索引、各角色公钥文件SHA256与签名索引。源包分别使用原 B16、Controller增量、service 的三份独立开发信任；目标使用新开发公钥文件 `d1b9b8c3c3aecb20174a91133abdd7c8cd673755ef90c2ddbd42862f78c4c6cc`。这些是本地开发认可范围，不是生产签名。

请从独立认可的仓库版本取得本目录全部源文件及摘要，再提供完整已解包介质。介质中的公钥或调用者任意填写的hash不能建立信任；工具不接受覆盖内置角色/索引指纹的参数。`.local`、`/tmp`路径只是本机文件位置，不是公开下载服务。没有联机下载或新监听端口。

校验采用现有发布流程的 SHA256/Ed25519、原生服务manifest角色绑定和连续migration检查，独立实现于本目录，没有修改 Node 预检。逐项验证两版各自的真实签名与全部索引文件，交叉核对 service→Product/Controller/Recovery；并流式校验源码，不解包到根卷。源 Controller 是合法的组合来源：原 B16完整源包 + `i03_gateway.sql.go` 的已签名后端补丁 + 209份前端源码 + 独立签名的编译资产。其 `source.tar.gz` 不是完整源树；检查器验证所有成员/摘要和完整清单可解析性，不以关闭路径或完整性校验解决布局差异。目标包为完整源归档；共同的001–012 SQL摘要必须完全一致。

## 管理员命令

依赖 Python3.11+（包括sqlite3模块）、OpenSSL（Ed25519）、Linux。本批是源码可执行的本地预检，**没有承诺最小 Alpine 已预装 Python/OpenSSL**；须由管理员通过可信离线方式准备这些依赖。安装/升级目标程序仍是既有静态Go产物。

先在维护机只核验包及结构性回退边界，正常退出3：

```sh
python3 -B scripts/release/controller-upgrade-preflight/main.py \
  --source-media .local/offline-media/linux-amd64-observe-fix-v1 \
  --target-media /tmp/b16-log-policy-schema15-media/media \
  --packages-only
```

在原版**独立 Controller**安装主机以本地root运行（路径替换为搬运后的完整包）：

```sh
sudo python3 -B scripts/release/controller-upgrade-preflight/main.py \
  --source-media /approved/media-observe-fix \
  --target-media /approved/media-schema15 \
  --work-dir /var/lib/meshstrata-controller-upgrade \
  --backup-parent /var/lib \
  --scratch-dir /tmp
```

`--work-dir`只是将来事务的不存在路径；本次不会创建。`--backup-parent`和`--scratch-dir`须是已有可信目录。JSON只写stdout；需要留证可由操作者重定向到自己的新文件，避免覆盖旧报告。不需要手编JSON、提供管理员口令或恢复秘密。退出2表示命令参数错误；退出3是阻断（包括介质/所有权不符），请读取 `blockers[].code`；本候选不会退出0宣告可升级。

默认检查本机 `/`。`--root /OWNED/OFFLINE-ROOT`仅检查自有离线安装根，不执行该根内的任何命令，不把宿主 `/proc` 或服务状态混入离线系统证据，并明确追加 `CU_LIVE_RUNTIME_NOT_OBSERVED`。不能仅替换root来声称通过真实systemd/OpenRC运行验收。

## 实际检查范围

- 精确原始B17安装意向、Product/Addon索引、初始化完成、无PendingConfig、各目录相同意向、UID/GID/主组、配置摘要和策略、原二进制、服务模板、TLS/CA/私钥匹配、主密钥/材料权限与摘要。Ubuntu仅对可信 `/etc/os-release` 标准符号链接支持已知路径；安装意向、受管文件、密钥、配置和源包不接受符号链接、FIFO、外部硬链接或可写路径替代。
- B17旧意向没有持久化请求时的Role。工具只确认“初始化完成且当前没有本机Node成员”的有效Controller-only布局；`NodeInstalled/NodeID`或本机Node安装目录/服务存在即拒绝。并不推断当初是否点过both，亦不领养其他独立Controller或恢复后的数据目录。
- 当前根为 `/` 时，systemd只调用一次只读 `systemctl show`，校验加载单元、无drop-in、启动命令、PID/实际可执行字节/UID。OpenRC 直接读取 started 链接和过渡状态，核对 PID 文件、监督进程和 Controller 子进程，避免运行服务脚本的状态钩子。HTTPS可用性本预检不请求，后续维护切换仍需真实health/登录/控制面确认。
- 数据库存在非空 WAL 时，预检返回 schema 未知及 `CU_WAL_COLD_VALIDATION_REQUIRED`，后续由原版本 Recovery 在停机持锁时生成一致快照。没有非空 WAL 时，预检用 `mode=ro&immutable=1` 只读核对迁移记录 001–012、quick_check 与外键。schema 字段对应迁移记录版本，业务表和凭据由恢复与迁移演练进一步核对。
- 按 `st_dev` 合并目标角色暂存、原程序保留、加密备份和空目标验证、B18快照/解密scratch、数据库迁移预留，分别比较实际目标设备可用字节。报告字节单位、估算项及范围；不会把另一个tmpfs的空闲量当作根卷空闲量。原介质的服务入口和恢复工具会将三个程序及数据副本暂存在 `/tmp`。即使指定其他 `--scratch-dir`，仍单独核算原实例的 `/tmp`。自定义目录用于估算迁移副本。停机持锁后须按实际快照与目标内容重新测算。

支持原服务安装器生成的 `keys/` 目录及续证后的 `web-<16位十六进制>/` 目录。每组证书、私钥、CA 必须在同一受管目录，已登记的历次材料均须通过归属、权限与摘要检查。当前证书可携带中间链，信任根取自登记的 Web CA。报告省略私钥、恢复秘密、bootstrap 数据和业务记录。包源内容/公钥/版本指纹属于公开交接；配置摘要、UID/GID及schema用于说明所属实例。

## 阻断和下一步应交付的机制

| code | 含义/处理 |
| --- | --- |
| `CU_UPGRADE_TRANSACTION_MISSING` | 目标首装器固定新Product/Addon，不能接管旧意向。需新的受签名固定版本映射与原所有权验证、持久事务阶段、服务/程序切换及resume入口；不能手改旧标记或绕过签名。 |
| `CU_SCHEMA_ROLLBACK_UNSUPPORTED` | 新Controller启动迁移12→15，旧版本检查会拒绝15。原B18按精确Node索引/BuildCommit/Controller/Agent绑定恢复，没有无损向下迁移。 |
| `CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED` | B18恢复的是空目标数据镜像，不保留/授予安装意向及正式服务接管；需原版本恢复后明确授权、核对身份/密钥/配置/UID/路径的服务恢复机制。 |
| `CU_SOURCE_NOT_MANAGED` / `CU_FOREIGN_INSTALL_INTENT` / `CU_*MISMATCH` | 未确认原版受管实例或材料/版本/模板发生变化；保留健康实例，修清真实来源，不将重复安装当升级。 |
| `CU_BOTH_ROLE_UNSUPPORTED` / `CU_LOCAL_NODE_UNSUPPORTED` | 本机存在Node成员或安装。整套both、B17固定Node成员及联动升级不在本入口范围。 |
| `CU_PENDING_CONFIGURATION` / `CU_INSTALL_INCOMPLETE` | 原安装或配置事务未完成；先通过原入口处理原事务，不以升级清除现场。 |
| `CU_WAL_COLD_VALIDATION_REQUIRED` | 需要后续停机、持锁、原profile B18一致冷备及空目标恢复验证；当前预检未执行。 |
| `CU_INSUFFICIENT_DISK` | 查看device合并预算，换有容量的正确卷/调整维护方案，不删除历史包或他人证据。 |

下一步应优先交付有维护写入隔离的 **12→15 Controller事务**：升级前用原版本锁定并正常停止原Controller，保存加密一致DB（含已提交WAL）、全部匹配的主密钥/管理与控制信任、原配置/身份/批准意向，并以原精确profile完成空目标恢复验证；再由有权限且可恢复的事务切换模板/程序、一次性迁移及健康验证。迁移期间冻结管理写入、审批/撤销及自动写入的后台worker，直到选择提交或原版本恢复。不能仅关闭页面就声称写入已冻结。

若新版已经接受真实写入/密码或凭据变更/撤销，初始快照已落后。此后回退必须有明确支持的逆向迁移/变化重放或前向修复方案；没有这种机制就继续阻断，不静默倒退快照。快照后远端已确认撤销仍需重新开放前对账并实际拒绝；保持节点已知撤销，不通过重入网或重建意向规避。普通Controller更新不得联动停止远端Agent/Mihomo。具体版本恢复说明继续按 [B18](../../../documents/deployment/B18-recovery.md) 与原版本/profile选择。

## 定向验证与证据

```sh
# 仅在自有可写临时卷生成夹具；root用于临时文件UID/GID，不创建系统账号。
sudo python3 -B scripts/release/controller-upgrade-preflight/test_preflight.py \
  --source-media "$PWD/.local/offline-media/linux-amd64-observe-fix-v1" \
  --target-media /tmp/b16-log-policy-schema15-media/media \
  --scratch /YOUR-PRIVATE-SCRATCH \
  --evidence /YOUR-PRIVATE-SCRATCH/NEW-EVIDENCE-DIR -v
```

测试以真实两版签名包为只读输入，用原001–012 SQL创建新DB、复制原Controller字节到自有安装布局，生成本轮TLS/主密钥材料；Ubuntu标准OS链接和Alpine自身主组成员记录分别执行完整CLI。比较前后文件内容、权限、归属及mtime，并确认无新事务目录/SQLite sidecar。随后清理本次生成的临时夹具；运行结果和公开报告保留在指定新目录。完整系统启动、真实运行中的init服务、实际12→15升级/回退不由这些布局测试代替。

反例覆盖：未知/外来意向、未完成/待配置、both/本机Node、私钥权限与材料变更、服务覆盖、符号链接/FIFO、schema15源库、WAL不可忽略且不触碰、设备空间合并/不足、真公钥下损坏签名/错pin、归档越界/重复/摘要，以及组合源无法解析到受信基线。只操作自有夹具，不修改QA运行实例、原包/私钥/既有ready，不重编角色、不push。

2026-12-12 复跑通过 14 项回归，包括续证目录和中间链、OpenRC 运行状态和按设备估算原版暂存空间。[独立拒绝用例与证据](../../integration/controllerupgrade/README.md)

另在 [Ubuntu 原生单 Controller 实例](../../integration/controllerupgrade/single/README.md)核对了运行中的服务归属和停机后的版本 12 迁移记录。对原版 Recovery 从冷备还原的独立数据库，可使用[离线副本演练](../controller-upgrade-rehearsal/README.md)验证版本 13–15 的迁移。即使演练成功，预检仍会阻断服务切换。
