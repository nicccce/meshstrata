# Meshstrata

Meshstrata is a distributed proxy management project with a Go Controller and
Agent, SQLite state, an embedded Vue management UI, authenticated node enrollment
and mTLS control. The v0.1.0 Linux amd64 Quickstart supports reviewed node setup, route
publication, complete HTTPS subscriptions, native Mihomo forwarding and revocation.

## 快速部署

**v0.1.0 正式版 · Linux amd64**　[下载快速部署包](v0.1.0/meshstrata-quickstart-v0.1.0-linux-amd64.tar.gz) · [SHA-256 校验文件](v0.1.0/meshstrata-quickstart-v0.1.0-linux-amd64.tar.gz.sha256) · [更新说明](v0.1.0/RELEASE-NOTES.md)

部署包提供 Controller HTTPS 首装、直连子机的安装命令，以及直连和组合连接的 Mihomo 配置及 HTTPS 订阅链接。升级前请停服备份完整数据目录。此版首次启动会将数据库迁移至 021。

在解压目录运行 `./quick-controller.py setup`。向导推荐使用 Nginx 在 HTTPS 443 端口提供管理页面，节点控制连接直达 8444 端口。新版签名包默认通过 TCP 8445 提供节点连通性检测和独立的 TLS 目标。参阅[快速部署指南](documents/deployment/QUICKSTART.md)和[节点卸载指南](documents/deployment/NODE-UNINSTALL.md)。

v0.1.0 增加 TUIC v5、AnyTLS 和按线路、订阅选择的业务 UDP。已有配置保持关闭。升级、节点证书、端口及验证步骤见[协议与 UDP 转发指南](documents/deployment/PROTOCOLS-UDP.md)。

在「客户端配置 → 订阅」创建配置，选择已发布线路即可生成 Mihomo 订阅。默认提供自动选择、故障转移、手动线路和 DIRECT，支持按域名、IP 和端口分流。参阅[分流规则和 DNS 设置](documents/deployment/QUICKSTART.md#编辑分流和-dns)。

在「节点 → 节点详情 → 月流量监测」指定公网网卡、计费方向、每月额度和重置日，即可[按节点监测月流量](documents/deployment/QUICKSTART.md#监测节点月流量)。节点列表展示用量进度和预警。可用运营商当前读数校准，超额后转发继续运行。

在「运行记录 → 定时脚本」可上传 Python 或 Shell 脚本，按间隔查询运营商、检查服务，在 Controller 查看 JSON 指标、趋势、表格和日志。可选用运营商读数校准流量。执行和联网默认关闭，见[启用定时脚本](documents/deployment/QUICKSTART.md#启用定时脚本)。

## 历史本地候选版交付入口

以下记录适用于 **Linux amd64 本地 RC**。管理员按目标选择入口。
`run` 前台进程不等于安装了正式系统服务。以下组合已在 Ubuntu/systemd 与
Alpine/OpenRC 的共享内核隔离系统内验收；本批候选的待验状态单列。普通服务运行无需
Go、Node.js、Python 或 OpenSSL CLI。

| 管理员操作 | 固定版本/组合 | 操作说明与实际证据 |
| --- | --- | --- |
| 新装独立节点 | B16 `meshstrata-b16-local-rc1` | [Node 安装、独立信任、页面 setup 输入与恢复](documents/deployment/B16-RC.md)；[两平台正式 Node 服务结果](scripts/integration/b16service/RESULT.md) |
| 新装 Controller-only / both | B17 `controller-service-v1` 增量 + 固定 B16 RC1 | [Controller/both 正式服务安装与独立生命周期](documents/deployment/B17-controller-service.md)；[两平台最终结果](scripts/integration/b17service/FINAL.md)。both 须完成 Controller 与 Node 两步，缺节点输入的退出3尚未完成 |
| 新装含持续出口恢复修复的 Controller / both | `egress-service-profile-v1` + 补丁 Controller + 原 B16 Node/Recovery | Ubuntu/systemd 与 Alpine/OpenRC 均已验证 both 分步安装、冷备和空目标恢复。旧 B17 原位升级仍超出此入口范围。[安装与恢复指南](documents/deployment/CORE-EGRESS-DEPLOY.md) |
| 使用能在同页等待节点 ready 的 Controller | `b16-egress-observe-fix-v1` + 原 B16 Node/Recovery | Ubuntu/systemd 与 Alpine/OpenRC 均已验证从介质顶层分步首装同机 Controller 和 Node，并在正式页面确认新节点 current ready。备份恢复时使用该版本的介质。[新版介质指南](documents/deployment/OFFLINE-MEDIA-OBSERVE-FIX.md) · [Ubuntu 首装](scripts/integration/coremedia/BOTH-INSTALL.md) · [Alpine 首装](scripts/integration/coremedia/ALPINE-BOTH-INSTALL.md) · [独立 Node 页面验收](scripts/integration/coremedia/OBSERVE-FIX.md) |
| 原安装器受管的独立 RC4/Q1B Node 升级至 B16、按事务回退 | `node-rc4-b16-static-v6-r1` + 原 RC4 与 B16 完整目录 | [离线升级、冷备、resume/rollback 与信任指纹](documents/deployment/CORE-UPGRADE.md)；[独立最终结果](scripts/integration/coreupgrade/STATIC-V6-R1-RESULT.md) |
| 加密冷备与空目标恢复 | B18 工具按归档的原版本/profile 使用 | [恢复范围与密钥分管](documents/deployment/B18-recovery.md)、[B16 与 RC4 两条恢复路径](documents/deployment/B16-RC.md)、[RC4 组合说明](documents/deployment/LOCAL-RC.md)。不能换清单/工具把旧快照当新版本恢复 |

新装节点的报告接受和 health 成功后，还须在页面明确 apply 并取得当前 ready；本地健康、
控制连通与真实业务转发分别核对。

v6-r1 的两平台都完成真实 **upgrade、服务重启、rollback**，原身份/批准配置/已发布线路
保留，初始备份之后新撤销的身份在回退后仍被拒绝。**只有 Alpine** 做过真实部分切换
SIGKILL 后的正式 `resume --finish new`；没有把它写成 Ubuntu 也跑过的中断矩阵。
升级范围不包括 Controller、整套 both、B17 固定节点成员、跨 schema/runtime 迁移或
无本次事务的任意降级。包内存在 Controller CLI 不会扩大该范围。

### 本机离线产物与核验

**节点观测修复版 `b16-egress-observe-fix-v1`。** 维护机使用 `scripts/release/prepare-observe-fix-media.py` 准备介质，本机已准备的目录是 `.local/offline-media/linux-amd64-observe-fix-v1`。将整个目录复制到目标机，从独立认可的仓库版本取得以下指纹，在介质根目录核验。[准备命令和三个归档的版本要求](documents/deployment/OFFLINE-MEDIA-OBSERVE-FIX.md)

```sh
printf '%s  %s\n' \
  fdf6d265006d5ccb1d0a91ea715b56469881bade7e767d577de52f3566047eb5 media.sh \
  edf13637dae24487ec75baf89f8d54e78172a75a97bdc237c804371def0c3c12 SHA256SUMS | sha256sum -c - &&
  sh ./media.sh verify
```

**上一版 `b16-egress-controller-v1`。** 要把带有持续出口恢复修复的固定组合交给另一台 Linux amd64 机器，请在维护机上用
`scripts/release/prepare-offline-media.py` 将三份已审核归档准备到一个新目录。
复制整个目录后，在目标机的介质根目录执行以下命令。请从独立认可的仓库版本取得本候选的入口和文件清单指纹。准备命令、原包信任指纹和空间要求见[离线介质指南](documents/deployment/OFFLINE-MEDIA.md)。

```sh
printf '%s  %s\n' \
  baffa2123172e3804853721d5945e4e652dd2c9fd21cfb0a461efe954c684dc1 media.sh \
  921744e7f21a4ab4050f1fe6135039f2df63034abd6ec4e6b0770dd7ea1ed149 SHA256SUMS | sha256sum -c - &&
  sh ./media.sh verify
```

**从节点页面复制命令安装独立 Node。** 上一步通过后，在节点机器上从介质根目录运行：

```sh
cd releases/meshstrata-b16-local-rc1/roles/node
pwd -P
```

在页面的安装公钥路径中填写上面输出的绝对目录加 `/review-key.pub`。本候选的公钥文件 SHA256 为 `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`，安装器二进制 `meshstrata-installer` 的 SHA256 为 `dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad`。控制端 CA 的路径和指纹由本次部署提供。

将页面下载的节点输入放到节点机器上填写的私有输入路径，在上述目录直接运行页面复制的 `./install.sh` 命令。安装器退出 0 后，回到同一节点页面，点击「从 Controller 刷新」，核对并认可报告，再点击「应用已检查的报告」。进入 observing 后，点击「观察当前节点（最多 60 秒）」，确认该节点显示 ready 且观测仍在有效期内。[独立节点安装说明](documents/deployment/B16-RC.md)

若返回 `409 OBSERVATION_BUSY`，表示该节点已有观测正在处理。修复版页面会继续自动读取同一计划的状态，看到有效的「当前 ready」后即可继续。上一版请等待片刻，从节点列表重新进入同一节点，点击「从 Controller 刷新」，核对当前修订号和观测有效期。[修复版验收记录](scripts/integration/coremedia/OBSERVE-FIX.md) · [上一版验收记录](scripts/integration/coremedia/NODE-HANDOFF-RESULT.md)

以下 `.local/` 位置是本工作机的离线交付缓存，Git 忽略这些产物；不是公开下载链接。
通过批准的离线介质取得相同归档，先从独立审核渠道认可摘要、公钥和入口，再在管理员
独占的新版本目录解包。不要覆盖健康实例或替换原冻结目录中的文件。

| 本机归档（相对仓库根） | SHA256 |
| --- | --- |
| `.local/b16rc-delivery/meshstrata-b16-local-rc1.tar.gz` | `48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e` |
| `.local/b17-release/controller-service-v1.tar.gz` | `4f9179499b4180b58c2e01a6619efaeb212488da7af546ce4a6c7bb35264afe1` |
| `.local/core-upgrade-release/node-rc4-b16-static-v6-r1.tar.gz` | `b1eb8db22b06e35f29809f226878085bbc803d12dc827bcd030b81592ede3dbf` |
| `.local/localrc-delivery/meshstrata-local-rc4.tar.gz`（旧安装/旧恢复及升级输入） | `d7c93de8ee4231bf7a61e903c570ac861a35280f2fd0d60402d58f956211e597` |

从本机仓库根运行 `sha256sum` 核对上表对应归档。摘要核对后还须执行原入口验签；
例如已解包 B16 的只读核验（公钥/入口指纹须先独立认可）：

```sh
B16="$PWD/.local/b16rc-delivery/meshstrata-b16-local-rc1"
printf '%s  %s\n' d46d52d449ec2036b2a97fcf8cf66f81cb20f63a66820617b75319c426b98efc "$B16/rc.sh" | sha256sum -c -
sh "$B16/rc.sh" --trust-key "$B16/review-key.pub" \
  --trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678 \
  --verifier-sha256 01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2 verify
```

本机完整公开参数与 argv 索引分别是 `.local/b16-rc-handoff.json`、
`.local/b17-controller-service-handoff.json`、`.local/core-upgrade-handoff.json`；它们用于
查路径和指纹，验收状态以上面链接的独立最终报告为准。
其余入口/角色和恢复绑定按上表指南执行。随包公钥不能建立自身信任；本地审核签名
也不等于生产签名授权。冻结包内说明记录打包时状态，当前签收结论以相应独立最终结果
为准，包及旧报告不重写。

本批小增量在本机 `/tmp/meshstrata-egress-deploy-delivery/egress-service-profile-v1.tar.gz`，
SHA256 为 `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb`；
实际公开 argv、三方签名与恢复 profile 在 `.local/core-egress-deploy-handoff.json`。
使用时须同时提供原 B16 包和补丁 Controller。空目标恢复后，以原服务 UID 运行普通 CLI。

### 已验范围与外部待验

当前证据使用真实 Controller/Agent、SQLite、系统服务、锁定 Mihomo v1.19.33 和正常
HTTPS/mTLS API；[正式 UI 双节点旅程](scripts/integration/i04journey/FINAL.md)、升级结果
与 [DNS 专项结果](scripts/integration/coredns/RESULT.md)分别记录各自实际步骤。此前 UI/
升级客户端采用 TUN off 和独占 hosts 映射；新增 DNS 专项在本地受控隔离网络中实际
加载**未改写的完整原订阅默认 TUN**，验证代理域名 bootstrap、fake-IP 业务 HTTPS 经
出口 Target DNS 解析、数值 IPv4 HTTPS DoH 的 TXT 查询、SERVFAIL/TLS 失败无明文回落，
以及默认业务 UDP 被拒绝。它不等于业务 UDP 传输能力通过。

**域名形式业务 DoH 上游在正式订阅输入阶段即被拒绝**，未生成配置或运行其引导阶段；
这符合 [B07 既定数值 DNS/HTTPS 上游约束](documents/backend-delivery/B07.md)，不新增
域名 DoH 能力。已验仍为单宿主共享内核的自有隔离系统；独立主机 T04、实际国内/
公网/NAT、正常外部 DNS 路径以及更广 OS/客户端 TUN、IPv6、业务 UDP 覆盖仍需另验。
Node 升级回退与最新撤销保留通过，也不代替持续出口故障后的原删除/cleanup 意向恢复
门槛；本轮 B16 定向实测确认已 applied 失败后仅恢复出口仍有 cleanup 卡点，
[Controller 最小修复候选](documents/backend-delivery/CORE-EGRESS-RECOVERY.md)已完成组件回归及
[独立连续恢复专项](scripts/integration/coreegress/RETEST-RESULT.md)：仅恢复原出口后
22.826580 秒内原意向确认并实际释放端口。该修复候选的部署证据分别见
[Ubuntu 安装与恢复](scripts/integration/coredeploy/RESULT.md)、
[Alpine 干净首装](scripts/integration/coreopenrc/FIRST-INSTALL-RESULT.md)和
[Alpine 服务与恢复](scripts/integration/coreopenrc/RESULT.md)。
历史未闭合项继续按 [D07](documents/backend-delivery/D07.md)、
[T03-R06](documents/backend-delivery/T03-R06.md)及
[范围与历史待验项](documents/backend-delivery/v1-core范围建议.md)保留，旧 fail 不追认 pass。
以下继续保留源码构建、开发和手工 CLI 用法；历史阶段章节会标明其时点。

## Requirements

- Linux; the Agent uses Unix sockets and both processes use advisory file locks.
- Go 1.27.3, Node.js 26.13.0 with npm, and GNU Make.
- sqlc 1.31.1 for generation/checks; Python 3 for generation checks and smoke tests.

Frontend and Go dependency versions are pinned in the manifests and lock files.
SQLite uses `modernc.org/sqlite` without CGO. No running database service, Mihomo,
or systemd service is needed for these development commands.

## Build and run

From the repository root:

```sh
make build
./bin/meshstrata-controller run -config controller/configs/controller.dev.json
```

Open <http://127.0.0.1:8443>. In a separate terminal:

```sh
./bin/meshstrata-agent run -config agent/configs/agent.dev.json
./bin/meshstrata-agent healthcheck -config agent/configs/agent.dev.json
```

`make build` installs locked frontend dependencies with `npm ci`, type-checks and
builds the frontend, and creates `bin/meshstrata-controller` and
`bin/meshstrata-agent` with `CGO_ENABLED=0`. Builds use two Go workers by default.
Override `VERSION`, `GO_PARALLEL`, or `GOMAXPROCS` when needed:

```sh
make build VERSION=0.1.0
```

Each binary can run outside this checkout. Copy it and provide a JSON configuration
with an absolute `state_dir` path. Controller serves its embedded frontend without
Node.js or the source files. Agent does not link Controller's frontend or SQLite.

Both programs default to `run` when no subcommand is supplied. Use `version` for
JSON build information, `check-config -config FILE` to validate configuration
without creating state, or `-h` for help. Exit codes are 0 for success, 1 for a
runtime/health failure, and 2 for invalid command arguments or configuration.
SIGINT and SIGTERM trigger graceful shutdown; each process stops independently.

## Development

Run these targets in separate terminals:

```sh
make dev-controller
make dev-agent
make dev-web
```

The Vite server at <http://127.0.0.1:5173> supports frontend hot reload and proxies
`/api`, `/healthz`, and `/readyz` to Controller at `127.0.0.1:8443`.
If the Controller address changes, update the Vite proxy accordingly.

The normal frontend opens the live session/login flow and uses authenticated APIs
for the delivered node, route, subscription and activity workflows. A user can
explicitly enter the separate **Prototype · Demo data** workspace from login;
Demo data and simulations do not become live resources. The loopback HTTP
configuration above is a development example: management workflows need the
secure HTTPS/admin setup described in the deployment guides.

For frontend-only work (Controller optional):

```sh
npm --prefix controller/web ci
npm --prefix controller/web run dev
bash controller/web/scripts/check-pages.sh
```

Open `http://127.0.0.1:5173/#/overview`. After explicitly entering Demo, the footer
Demo Controls provide six
repeatable scenarios and Reset Demo. The route wizard leads through exit, paths,
options and release review; subscriptions can visit the rule editor and return
with their draft intact. Explicitly saved drafts survive refresh; secrets stay
in memory. English and Simplified Chinese resources live in each feature's
`locales/en.ts` and `locales/zh-CN.ts`. Choose **English / 简体中文** under
**Settings → General → Interface language**; it applies immediately and survives
refresh and Reset Demo. Without a saved choice, the browser language is used.
See the [frontend contract](controller/web/FRONTEND_CONTRACT.md) and
[integration acceptance record](documents/frontend-delivery/集成验收.md) for the
original prototype contract and its delivery history; current live delivery is linked above.

## Configuration and local state

Configuration is a single JSON object. Omitted fields retain defaults; unknown
fields and malformed files are rejected. If `-config` is omitted, all defaults
apply. Relative paths resolve against the process working directory, including
paths inside a configuration file.

| Field | Controller default | Agent default |
| --- | --- | --- |
| `state_dir` | `.local/controller` | `.local/agent` |
| `log_level` | `warn` | `warn` |
| `listen_address` | `127.0.0.1:8443` | Not supported |

Log levels use Go slog syntax (`debug`, `info`, `warn`, `error`, optionally with a
numeric offset). Ordinary Controller/Agent run writes English JSON to the private
`<state_dir>/logs` stream. B16 defaults per component are 5 MiB/file, 4 files,
20 MiB total and 7 days; startup/CLI diagnostics can still use stderr. The development
examples use `info`. See [bounded logging](documents/deployment/B16-logging.md)
for policy fields, rotation and degraded/dropped status.

Without `secure`, Controller supports HTTP on literal loopback IPs only and
exposes no authentication/node write routes or 9443. Explicit secure mode below
enables HTTPS management and an independent node TLS listener.

State directories have mode `0700`. Controller stores `controller.db` using WAL,
foreign keys, a 5-second busy timeout, and one SQL connection. Versioned embedded
migrations run transactionally before HTTP starts. Migration 001 retains instance
metadata; migrations 002–012 add authentication, node identity, approved preparation,
routes/rules, subscriptions, credential references, task/evidence and durable business
intent. The instance ID persists with its state directory across restarts; this is
not a Controller/schema upgrade guarantee. Credential encryption/authentication
and the delivered V2 business workflows require explicit secure mode.

Agent serves health only on `<state_dir>/health.sock` with mode `0600`.
Advisory locks prevent duplicate processes using the same component state. Agent
recovers stale sockets after a crash, refuses to replace non-socket files, and
removes its socket after graceful shutdown. Its health status does not imply
Controller connectivity, enrollment, or Mihomo availability.

`.local/`, `bin/`, frontend dependencies, and generated frontend assets are ignored
by Git. Make places writable Go/npm caches and Go compilation temporary files
under `.local/cache/` by default, avoiding large builds in a small `/tmp` tmpfs.

## HTTP interfaces

| Endpoint | Behavior |
| --- | --- |
| Controller `GET /healthz` | Process liveness; independent of database readiness. |
| Controller `GET /readyz` | Database reachable and migration history current; otherwise HTTP 503 with `STORAGE_NOT_READY`. |
| Controller `GET /api/v1/system` | `component`, `version`, `commit`, `build_time`, and persistent `instance_id`. |
| Agent Unix socket `GET /healthz` | `status` and Agent build information. |

Unknown Controller API paths return HTTP 404 with
`{"error":{"code":"NOT_FOUND"}}`. Unsupported methods on known endpoints return
HTTP 405 with `METHOD_NOT_ALLOWED`. Endpoints also accept HEAD. Missing static
files return HTTP 404; frontend routes use hash history and do not require a server fallback.

Build information defaults to `dev`/`unknown` when using Go directly. Make injects
the version, source commit, and UTC build time. The frontend formats dates using
the active locale.

## Checks and generation

```sh
make check
```

This checks sqlc output consistency without rewriting source files, runs Go tests
and vet, type-checks/builds the frontend, builds both binaries without CGO, and
runs isolated smoke tests. Smoke tests start only the new project binaries on a
temporary loopback port and Unix socket, from outside the source checkout. They
check embedded assets, database integrity and persistence, duplicate startup,
independent lifecycle behavior, health checks, and socket cleanup.

```sh
make generate       # Regenerate committed SQL access code after changing SQL
make test           # Go tests and vet; frontend tooling is not required
make smoke          # Build and exercise standalone binaries
```

Migration files are ordered `NNN_description.sql` starting at 001. Applied
migrations must remain immutable; add a new file for schema changes. Generation
requires the pinned sqlc version for reproducible output.

A clean checkout can compile and test Go code before building the frontend, using
the tracked embed placeholder. Running Controller without embedded `index.html`
fails with `WEB_ASSETS_MISSING`; use `make build` or `make dev-controller` first.

## Design references

- [Product design](documents/Meshstrata_产品设计_v1.0.md) (v1.0).
- [Frontend pages and interaction design](documents/Meshstrata_前端交互设计_v1.0.md).
- [Frontend implementation tasks](documents/Meshstrata_前端实施任务_v1.0.md).
- [Development log and technical decisions](documents/Meshstrata_开发日志.md).

## Historical B00 contracts and delivery boundary

The [v1 contract](controller/api/CONTRACT.md), [OpenAPI](controller/api/openapi.json),
[control message schema](controller/api/control.schema.json) and shared Go types in
`internal/domain`, `internal/control` and `internal/platform` record the contract
foundation. At B00, the frontend adapters were inert and
business operations were reserved; current live workflows and supported deployment
roles are described at the top of this README. Deliberately deferred capabilities
remain outside the local RC acceptance scope.

The formal deployment target includes Ubuntu/systemd and Alpine/OpenRC for all
three roles and optional independent frps/frpc. B00 itself did not implement service
adapters or installers. The current B16 Node
and B17 Controller/both entries have since passed the local two-platform checks
linked above, with precompiled binaries and the fixed Mihomo. Optional frp and the
complete external T07/platform matrix are not implied by that local acceptance.
See the [complete stage plan](documents/Meshstrata_剩余开发流程_v1.0.md) and
[B00 evidence](documents/backend-delivery/B00.md).

## Historical Stage 1 secure runtime (I01): manual control-only setup

Authentication, encrypted Controller credentials/CA, node enrollment, renewal and
mTLS WebSocket control were introduced in **explicit secure mode** at I01. The
following manual control-only CLI example remains useful for development and
protocol checks. I01's prototype-only/publication-not-yet-implemented boundary is
historical; current publication, subscriptions and installation are linked above.
Reverse/frp and other deferred capabilities are not enabled by these examples.

Prepare a Controller JSON with an absolute `state_dir`, `listen_address`, and:

```json
{"secure":{
  "tls_cert_file":"/absolute/private/web-cert.pem",
  "tls_key_file":"/absolute/private/web-key.pem",
  "web_ca_file":"/absolute/private/web-ca.pem",
  "allowed_origins":["https://127.0.0.1:8443"],
  "current_key_id":"v1",
  "key_files":{"v1":"/absolute/private/master.key"},
  "bootstrap_file":"/absolute/private/bootstrap.json",
  "control_listen_address":"127.0.0.1:9443",
  "controller_url":"https://127.0.0.1:9443",
  "server_names":["127.0.0.1"]
}}
```

All sensitive inputs use owned 0600 files with immediate 0700 parent; no symlink
components. Ordinary JSON contains paths/versions/public metadata only. For local
trust testing, `meshstrata-controller prepare-local -config FILE` creates the new
private directory and the exact canonical files above, plus `bootstrap-proof`.
Its web leaf lasts 24 hours, proof 30 minutes; it never replaces existing files.
Configure imported HTTPS certificate/key paths for durable deployment. Include all
web/control hostnames in `server_names` when using prepare-local. Keep historical
master key versions available; never regenerate missing keys against an existing DB.

Start `meshstrata-controller run -config FILE`, then run
`meshstrata-controller initialize-admin -config FILE` with stdin JSON
`{"username":"admin","password":"a private password of at least 12 bytes"}`.
Supply real input through a private file/stdin, not argv or shell history. The CLI
verifies HTTPS with `web_ca_file` and sends the local bootstrap proof. After success,
remove the proof file and omit `bootstrap_file` for ordinary restarts. Expired proof
files disable initialization, preserving existing authentication.

Login using `POST /api/v1/auth/login` with Origin and JSON credentials. Read
`GET /api/v1/auth/session` for CSRF; node writes require cookie, matching Origin and
`X-CSRF-Token`. `POST /api/v1/nodes` returns sensitive one-time materials: node_id,
controller_url, CA PEM, optional fingerprint and token. See OpenAPI for exact inputs.
Store returned CA/token in private files, transfer via a trusted channel, then use:

```json
{"state_dir":"/absolute/agent","control":{
  "mode":"control_only","controller_url":"https://controller.example:9443",
  "ca_file":"/absolute/private/ca.pem","node_id":"node_REPLACE",
  "token_file":"/absolute/private/token"
}}
```

Run `meshstrata-agent enroll -config FILE`, then `meshstrata-agent run -config FILE`.
Remove `token_file` and its contents after successful enrollment; retries with the
same persisted identity/CSR recover safely. CA PEM is required; a fingerprint alone
is insufficient. Agent renews valid certificates and reconnects independently.

`control_only` accepts only persisted pristine stage-1 state (initial epoch 1,
no applied config or pending result). Unknown/business state fails closed. Commands
and receipts are rejected with no success result. Health confirms only local process;
node `control=online` confirms control presence; proxy `verification=not_checked`
remains separate. Removal disconnects/revokes management identity. Proxy cleanup
requires separate confirmation from an authorized peer or the local runtime.

Reproduce local integration after building with `python3 scripts/integration/stage1.py`.
It uses ordinary binaries, temporary trusted CAs, real auth/cipher/single database,
TLS/mTLS, restart/reconnect, renewal, removal and failure cleanup; private evidence
stays in `.local/i01-*/private`. Run the pinned kernel suite with
`python3 scripts/compat/mihomo/run.py --workspace "$PWD" --integrated`.
`scripts/integration/build-stage1.sh` prepares CGO=0 binaries and the opt-in test
executable for servers without Go/Node. See the [T01 plan](documents/backend-delivery/T01计划.md).


### Stage-two runtime

After enrollment, set `control.mode` to `runtime` and set
`runtime.mihomo_binary` to the absolute path of the pinned Linux amd64 Mihomo
v1.19.33 executable. Use a short private Agent state path so its management Unix
socket fits. Prepare the independent keys and checkpoint before first startup.

```sh
meshstrata-agent prepare-runtime -config agent.json
meshstrata-agent run -config agent.json
```

Restore an initialized Agent with the same state and keys. Normal foreground Agent
exit leaves its supervised Mihomo running. To stop that instance explicitly after
the Agent exits, run `meshstrata-agent stop-runtime -config agent.json`.

The secure Controller exposes task listing, details, cancel, retry, and rollback.
To submit a trusted format-1 plan, stop the Controller, submit the private JSON
on stdin, then restart the Controller and query the returned task ID.

```sh
meshstrata-controller submit-release -config controller.json < private-plan.json
```

The plan format, local material registration, pinned build and test commands are
documented in the [I02 integration report](documents/backend-delivery/I02.md) and
[T02 plan](documents/backend-delivery/T02计划.md).

### 阶段三 V2 普通运行（显式启用）

安全 Controller 的 `secure` 配置新增 `enable_v2: true`、可信 HTTPS
`public_origin` 和 `egress_probes: ["受控回显服务IP:端口"]`。回显服务只能回显收到的
随机字节，内置 UDP 探测返回请求摘要。两侧批准的数值地址必须一致，末端节点必须可达。它是运维受控验证目标，不能由浏览器
提交 URL 或任意地址替代。保留原 TLS、CA、keyring、allowed_origins 配置，再使用原
`prepare-local`、`run`、`initialize-admin`（密码经 stdin）流程。升级前备份数据库，当前源码包含迁移 019。

Agent 保留可信入网 CA/指纹、node_id 与 `control.mode: "runtime"`，在 `runtime`
显式设置 `enable_v2: true`、固定摘要的 `mihomo_binary` 和 `provisioning`：

- `dns` 是带完整 Pin 的 numeric bootstrap/resolvers/ipv6 策略；`sockets` 是带 Pin、
  protocol、SocketSpec、pool_first/pool_last 的本地批准列表。Pin digest 必须来自 Go
  结构规范字节（不是任意重排 JSON 的摘要）；不要手写临时 inventory 或能力结论。
- `topology` 使用 `local_addresses`、`protected_endpoints`、`protected_networks`、
  `protected_interfaces`。后两项必须显式提供（可为空）；保护端点至少包括控制面，实际部署应包含
  Relay、管理 API 和宿主保留网络/接口。实际本机地址、接口与本平台 socket 由 Agent 观察补充。
- `egress_probes` 为 1–8 个已批准的数值 TCP 回显目标。启用业务 UDP 时，首个目标还要支持同端口的 UDP 探测。可选 `targets` 批准出口类型、接口或
  固定 host/dial_ip/port；不能借 Controller 请求改变本地白名单的目的地。HTTP/SOCKS5 认证
  通过节点 mTLS 递送；本地 JSON 如含 `auth` 则必须位于 0700 目录中的 0600 受限文件。
- TLS/REALITY 私钥在节点本地。先配置 `runtime.materials` 的 LocalMaterial ID/purpose，
  正常 `enroll`、`prepare-runtime` 后调用 `meshstrata-agent import-materials -config ...`，
  stdin 传 `{"materials":[{"ref":{"id":"...","purpose":"..."},"data":"base64 bytes"}]}`。
  只导入批准引用；相同内容可重放，不同内容必须新建引用。业务 TLS leaf 不接受 CA 证书，
  不使用管理 CA 私钥，也不在 HTTP 中接受任意文件路径。

管理员经登录/Origin/CSRF 提交 `PUT /api/v1/nodes/{id}/preparation` 的期望配置并携带节点
expected_revision/idempotency_key。Agent `run` 后 worker 请求真实观测；观察匹配当前修订才可
发布线路。无需每个发布修订停机改 JSON。路线保存、校验、发布、订阅及清理使用正常 HTTPS API，
发布/清理都等待实际任务结果；同库 worker 随 Controller 启停并恢复持久意图。现有活动身份的 DNS
变更或 socket 规格移除须先排空，接口会返回 DEPENDENCY_IN_USE，不会伪造应用成功。

本地可复验流程：先正常静态构建 Controller/Agent，再在固定 Mihomo 已存在时运行：

```sh
flock .local/cache/backend-check.lock env PYTHONDONTWRITEBYTECODE=1 \
  python3 scripts/integration/i03c/local.py \
  --controller bin/meshstrata-controller --agent bin/meshstrata-agent \
  --mihomo .local/stage1-artifacts/mihomo --evidence .local/i03c-local.json
```

脚本仅使用受控 loopback、多份独立状态目录、正式 CLI 和正常 HTTPS；无 SQL 注入、SSH、宿主
TUN/DNS/路由修改。默认完整配置做 `mihomo -t`；真实请求使用独立 mixed-port、TUN 关闭和显式
本地测试域映射。标准完整链接经正常 CA 校验下载后加载文件，不等于 GUI 原生 URL 导入。
详情与未完成门槛见 [I03-C](documents/backend-delivery/I03-C.md)，T03 不在此脚本自动启动。

R03 adds negotiated `meshstrata.control.v2.observation-status` for V2 peers:
failed advisory observations release only their matching session/request slot
and enter bounded per-binding retry, while commands and receipts continue.
Mixed versions fall back to strict `meshstrata.control.v2`; new failure fields
are never sent to a base V2 peer. Existing opt-in switches and V1 behavior stay
unchanged. New candidates retain exact policies used by remaining listeners and
newly reviewed publications, without editing historical routes/artifacts. Local
regressions/build instructions: [R03](scripts/integration/r03/README.md).
Cross-host reacceptance is separate; see [R03 report](documents/backend-delivery/R03.md).
