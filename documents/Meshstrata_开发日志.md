# Meshstrata｜开发日志

**开发约定：每一轮代码、配置或文档修改完成并通过相应检查后，都必须创建 Git 提交，并推送到当前工作分支对应的远端分支。推送失败时保留本地提交，明确说明失败原因及当前状态；确认推送成功后才能报告已完成推送。**

## 已确认方案：A 方案 + 独立 Mihomo

**确认日期：2026-11-09（Asia/Shanghai）｜状态：基础工程已搭建，节点控制与代理业务待实现**

本项目采用 **Go + Vue 3 + TypeScript + Vite + SQLite**。Mihomo 作为随安装器交付的独立程序运行，由 Agent 通过本机管理 API 管理。设计目标是轻量、低常驻资源、易部署，并使 Agent 的更新与代理转发进程相互独立。

产品需求以 [Meshstrata_产品设计_v1.0.md](Meshstrata_产品设计_v1.0.md) 为依据；该文件正文当前版本为 **v1.0｜2026-11-09**。开发日志记录技术决策、实现进展和验证结果，不替代产品验收要求。

### 1. 技术栈

| 层面 | 选型 | 用途与约束 |
| --- | --- | --- |
| Controller | Go，HTTP 优先使用标准库 `net/http` | 单进程提供 Web 静态资源、业务 API、订阅下载、发布调度和节点控制通道。 |
| Agent | Go | 管理本机内核配置、按需探测、运行校验、凭据到期、证书维护和日志清理。 |
| 前端 | Vue 3 + TypeScript + Vite | 构建静态 SPA，通过 Go `embed` 随 Controller 发布；生产服务器无需运行 Node.js。 |
| 界面组件 | Naive UI，按需使用 | 实现表格、协议表单、线路向导、侧栏和发布状态。 |
| 国际化 | Vue I18n | 提供英文与简体中文资源；组件使用资源键，稳定 ID、配置字段、协议语法和代理组标识不翻译，切换不改写对象名称或历史数据。 |
| Controller 数据库 | SQLite + `modernc.org/sqlite` | 数据保存在本机持久目录，不引入独立数据库服务；驱动不依赖 CGO，便于构建发布包。 |
| 数据访问 | 显式 SQL + sqlc | 管理配置、依赖、订阅身份、测量缓存和发布任务；使用事务维护引用与状态一致性。 |
| 节点控制通道 | WebSocket + JSON over mTLS | Agent 主动连接 Controller，传递任务与结果；空闲时只保留必要心跳和重连。 |
| 内部身份 | Go TLS/X.509 + 内部管理 CA | 一次性入网 token、节点独立证书、续期与撤销。 |
| 公网证书 | 成熟 ACME 实现，优先评估 lego | 首接Cloudflare DNS-01并保留证书导入；Controller 管理 DNS API 凭据，节点私钥留在节点。具体 CSR 集成在实现阶段验证。 |
| 代理内核 | 独立 Mihomo，固定版本 | 初始以产品文档核对的 v1.19.33 为兼容性基线；完成验证后才能确定首个交付版本。 |
| 部署 | Linux预编译二进制 + systemd/OpenRC | Ubuntu与Alpine均为正式平台，三个角色及可选frp并列验收；安装器留B17，当前未实现生产部署。 |

首版不引入 Redis、消息队列、时序数据库或 Kubernetes。缓存优先使用进程内缓存和 SQLite；可恢复发布任务保存在数据库，由进程内受限并发的 worker 执行。单管理员登录采用服务端会话，不引入外部身份服务。

### 2. 组件与进程边界

```text
Browser
  └── HTTPS → Controller
                ├── Embedded Web Assets
                ├── API / Subscriptions / Release Tasks
                ├── SQLite
                └── mTLS WebSocket ← Agent
                                      ├── Local State / Expiry / Certificates
                                      ├── Config Generation / Verification
                                      └── Local API → Mihomo
                                                        └── Proxy Traffic
```

- Controller 与 Agent 独立编译、独立运行；Controller 首版不内置常驻 Agent 功能。需要同机承担代理节点职责时，由安装器额外安装独立 Agent 与 Mihomo。
- 本机节点与远端节点沿用相同的入网、mTLS 控制通道、发布校验、到期撤销和回滚机制，不建立特殊的本机管理分支；Controller 与 Agent 可共享 Go 数据模型、校验与证书工具包。
- 每台代理节点运行一个 Agent 和一个 Mihomo 实例；多条线路使用同一实例中的 Listener、Proxy 和规则，不按线路启动内核进程。
- Controller、Agent 与 Mihomo 分别使用 `meshstrata-controller.service`、`meshstrata-agent.service`、`meshstrata-mihomo.service`。systemd或OpenRC监督器负责保活；Agent 负责配置、健康确认及显式的内核升级、回滚操作，避免多个组件竞争管理进程。
- 普通 Controller 更新、停止或重启不联动停止 Agent 或 Mihomo，本机节点仍由 Agent 执行到期处理；权限和状态目录按职责分离。
- 普通 Agent 更新或重启不联动停止 Mihomo；内核升级、内核崩溃或 Listener 重建仍可能影响代理连接。
- 首版节点安装由安装器同时安装 Agent 与 Mihomo，不把 Mihomo 源码链接进 Agent，也不要求用户手动安装和配置内核。

OpenRC服务使用对应无`.service`后缀名称，frps/frpc同样独立。`internal/platform.Manager`隔离服务操作，运行时不能硬依赖systemctl。Alpine正式支持controller/node/both及可选frp，运行预编译产物、无Node/Go依赖；musl/静态及外部二进制兼容性、安装/启动/日志/重复安装/升级恢复须在T07逐项真机验证。当前只有开发二进制与公共接口，正式服务与安装器未实现。

独立运行的收益主要是故障隔离和维护便利。当前没有资源实测，不承诺固定内存占用，也不以进程数量直接推断总资源消耗。

### 3. 部署、端口与本地文件

#### 安装角色

交付两个自研二进制 `meshstrata-controller`、`meshstrata-agent`；节点发布包另包含经过校验的固定版本 Mihomo。安装脚本根据角色下载对应架构的发布包，校验、安装并完成基础配置，执行结束后退出。

| 安装角色 | 程序与行为 |
| --- | --- |
| `controller` | 仅安装并启动 Controller。 |
| `node` | 安装 Agent + Mihomo，使用提供的 Controller 地址、信任资料与一次性 token 注册。 |
| `both` | 在同机安装 Controller + Agent + Mihomo，并自动完成本机节点注册。 |

`both` 复用常规入网与 mTLS 流程：首次安装先初始化 Controller，再准备可信入网资料并启动本机 Agent，不绕过证书和身份验证。控制连接地址与代理入口地址分开配置；重复安装复用已有状态和节点身份，不重置 CA、不重复注册。各服务独立运行，安装失败需保留并报告可重试状态。

#### 端口与目录

| 项目 | 默认约定 |
| --- | --- |
| Web 后台与订阅 | Controller TCP `8443`，普通 HTTPS，可修改。 |
| 入网与控制通道 | Controller TCP `9443`；入网使用已验证的服务端 TLS 与一次性 token，后续管理使用 mTLS。 |
| Mihomo 管理 API | 默认 Unix socket `/run/meshstrata/mihomo.sock`，不占用 TCP 端口；仅供本机 Agent 使用。显式启用 TCP 兼容模式时绑定回环地址、自定义端口并使用随机 secret。 |
| 代理端口 | 逐节点、逐协议配置，初始自动端口池 `20000–29999`。 |
| Controller 状态目录 | 建议 `/var/lib/meshstrata/controller/`，保存数据库和必要状态。 |
| Agent 状态目录 | 建议 `/var/lib/meshstrata/agent/`，保存节点身份、授权状态及任务检查点。 |
| Mihomo 工作目录 | 建议 `/var/lib/meshstrata/mihomo/`，保存启动配置、候选配置及上一可用版本。 |

以上路径是实现约定，安装器需支持明确配置。Mihomo 文件路径应位于其允许的工作目录内。包含密钥和凭据的目录与文件限制访问权限；日志不得记录 token、secret、密码或私钥。

默认不占用公网 `80/443`，不要求额外安装反向代理；已有 HTTPS 反向代理可以继续使用。安装前分别检查 TCP/UDP、地址及 IPv4/IPv6 监听冲突，不覆盖已有服务。

构建在开发环境或 CI 完成，提供对应 Linux 架构的发布包；VPS 只负责下载和运行。安装器验证发布产物来源与完整性，并保存实际 Agent、Mihomo 版本及摘要。

#### 与节点已有 Mihomo 共存

平台只管理自己安装的内核实例。使用独立可执行文件路径（建议 `/usr/local/libexec/meshstrata/mihomo`）、工作目录、systemd/OpenRC 服务名和 Unix socket，不复用或修改节点已有的 Mihomo 程序、服务、配置及缓存。停止或升级时按平台服务定位实例，不使用 `pkill mihomo` 等按通用进程名操作的方式。

生成的服务端配置显式设置 `port`、`socks-port`、`mixed-port`、`redir-port` 和 `tproxy-port` 为 `0`，关闭通用 HTTP/SOCKS/mixed/透明代理入站，不默认监听 `7890` 等常见本地代理端口。首版服务端同时禁用 TUN 和自动 iptables 接管；这不改变客户端订阅中按需生成 TUN 的设计。代理业务仅通过平台显式分配的协议 Listener 接入。

内部目标解析仍按节点 `Target DNS` 策略配置，但 `dns.listen` 默认留空，不占用宿主机 DNS 监听端口；禁用 DNS 监听不等于禁用内部域名解析。管理 API 的 TCP/TLS 地址默认留空，仅启用专属 Unix socket。v1.19.33 的 Unix socket API 不验证 secret，且内核会将 socket 文件权限设为 `0666`；必须由安装器及所选init服务 预先建立受限的 `/run/meshstrata/` 父目录（例如 `0700` 并采用匹配的服务身份，或使用受限组的 `0750`），以目录访问权限限制本机连接，不能只依赖 secret 或 umask。

以下是共存约束片段，不是可直接启动的完整配置；DNS 上游、启动解析路径、Listener 和业务规则由生成器补齐：

```yaml
port: 0
socks-port: 0
mixed-port: 0
redir-port: 0
tproxy-port: 0
allow-lan: false
tun:
  enable: false
iptables:
  enable: false
dns:
  enable: true
  listen: ""
external-controller: ""
external-controller-tls: ""
external-controller-unix: /run/meshstrata/mihomo.sock
```

安装和每次启动前必须先生成、检查平台完整配置，再以显式的 `-d`、`-f` 路径启动；配置缺失时停止并报告，不能让内核自行生成默认配置。v1.19.33 的初始化逻辑会在缺失配置时生成 `mixed-port: 7890`，因此只在正常配置里禁用端口还不够。

端口冲突检查覆盖平台业务 Listener、按需探测端点和显式启用的管理 TCP 端口，按地址、TCP/UDP、IPv4/IPv6 通配绑定判断。固定端口冲突返回 `PORT_IN_USE`；自动分配只能在允许的端口池中选择并记录实际端口，不能停止已有服务或擅自迁移正在使用的 Listener。已有实例的 TUN/透明代理若捕获平台出站，也需按需验证并提示管理员调整，不能宣称仅避免端口冲突即可保证全部网络行为独立。

### 4. 配置发布与热重载

日常新增线路、调整规则和撤销身份通过 **配置重载** 完成，不把重启整个 Mihomo 进程作为常规发布方式。修改 YAML 文件后必须主动通知内核加载。

Agent 默认通过专属 Unix socket 上的 HTTP API 调用 `PUT /configs?force=true`，传入候选配置的绝对路径；显式启用 TCP 兼容模式时附带 Bearer secret。这里的 `force=true` 不代表重启进程。该接口用于应用代理、规则、DNS 和监听配置；管理 API 自身地址、认证等启动设置的变更需要另行设计，不能假定同一重载接口会同步更新它们。

发布流程：

1. Controller 持久化发布任务、目标节点、期望版本及配置摘要；同一节点的发布、撤销和到期操作串行协调。
2. Agent 接收任务并幂等检查，合并本机最新的到期和撤销状态，生成候选配置，保留上一可用版本。
3. 使用固定版本 Mihomo 校验候选配置的语法、依赖和端口计划。校验成功不等于实际监听成功。
4. 多跳先应用后续节点，再应用入口节点；通过本机 API 加载候选配置。
5. 核对实际监听地址、TCP/UDP 和端口，执行最小协议认证与少量转发检查；按实际协议能力检查 UDP。
6. 检查通过后，将确认配置原子更新为下次启动使用的持久配置，记录摘要、检查结果及时间，回报 `Applied & Verified`。
7. Controller 在收到各节点确认并完成线路端到端检查后确认发布；失败时停止推进并回滚受影响节点，逐一确认回滚结果。

候选、已应用、已验证和启动配置状态需要本地持久记录。Agent 或 Mihomo 在发布中途退出后，应基于检查点重新核对运行状态，不根据一次 API 返回值直接认定成功。

热重载的影响边界：

- v1.19.33 会比较命名 Listener 配置；未变化的 Listener 可复用，发生变化的 Listener 会关闭并重建。
- 不承诺热重载对全部现有连接无影响，也不承诺已有连接立即采用新的路由或 DNS 策略。
- API 返回成功不代表全部 Listener 已成功监听；运行检查是发布成功的必要条件。
- 内核程序升级通常需要重启进程，应与普通配置重载区分。
- 回滚后也要检查运行状态；无法确认时显示 `Rollback Pending` 或 `Rollback Failed`，不能显示成功。

### 5. 本地到期与独立运行的约束

Mihomo 不承担平台订阅有效期调度。Agent 在本地持久保存授权、到期时间和已知撤销状态，通过本地定时器执行，Controller 失联时仍能工作。

- Agent 启动或恢复后，先处理已过期和已知撤销身份，再执行其他配置操作。
- Mihomo 每次启动前，通过本地预处理步骤过滤启动配置中的失效身份；该步骤使用本机状态，不依赖 Controller 在线。普通 Agent 重启不触发 Mihomo 重启。
- 发布、回滚和重连都必须重新合并本机失效状态，不能通过恢复旧版本重新授权。
- SS 2022 和 Hysteria 2 的独立订阅入口按产品设计隔离 Listener、端口与凭据；其他入口只有验证能够独立撤销且不影响其他条目后才允许共享。
- 撤销后验证旧凭据无法建立新连接，并处理能够准确归属的已有连接；共享资源回收需要独立确认。

Agent 退出期间，到期调度会暂停；systemd/OpenRC 自动恢复和启动校正用于缩短并处理该窗口。不能宣称 Controller 离线容错等同于 Agent 永久故障时仍保证准时撤销，此边界需纳入故障测试。

### 6. 数据与资源控制

- Controller 使用本机 SQLite，启用 WAL，采用短事务并控制写入并发；不通过网络文件系统共享数据库。备份使用一致性备份方式，并包含恢复所需密钥，不能只复制运行中的主数据库文件。
- 数据库保存业务模型和修订关系，Mihomo YAML 是生成物，不作为唯一业务数据来源。Listener 引用变更及端口释放需幂等处理，收到节点确认后才能回收资源。
- Agent 本地只保存必要状态、配置版本和轻量计数检查点；启动、到期与重载操作应共用一致的状态更新机制。
- 资源、网络、RTT 和用量按需查询，不持续扫描全网或同步资源指标；只保留必要心跳、到期执行、证书维护和日志清理。
- 探测与发布限制并发并设置超时；页面关闭后停止本次页面触发的刷新任务。缓存过期本身不触发全网自动探测。
- 日志沿用产品默认值：warning/error，单文件 5 MiB，最多 4 份（含当前），总量不超过 20 MiB，最长 7 天；systemd journald与OpenRC监督器日志均需另设相应限额。
- 内存、空闲 CPU、磁盘增长、连接规模和发布期间峰值在原型完成后实测，再形成部署规格。

### 7. 首轮开发顺序

1. 建立 Go Controller/Agent 与 Vue 前端工程，完成静态资源嵌入、SQLite 迁移和英文 i18n 基础。
2. 完成节点入网、mTLS WebSocket、断线重连及任务幂等机制。
3. 打通独立 Mihomo 安装、配置校验、API 重载、运行确认和失败回滚。
4. 验证四种协议的 Listener 行为、配置重载影响、身份撤销、到期与进程恢复，再确定首个交付内核版本。
5. 实现线路、订阅、引用回收、规则与 DNS 生成，然后接入按需推荐和出口检查。

位置服务首接IPinfo，自动结果不覆盖手工位置。完整分批顺序、独占目录、迁移槽位与测试关口以[剩余开发流程](Meshstrata_剩余开发流程_v1.0.md)为准。基础工程已完成，具体实现和验证范围见下方日志；其余步骤仍为后续计划。原型优先证明单节点发布与撤销闭环，再扩展多跳。

### 8. 实现参考

- [Go embed](https://pkg.go.dev/embed)、[Vite 生产构建](https://vite.dev/guide/build.html)、[Vue I18n](https://vue-i18n.intlify.dev/)。
- [modernc.org/sqlite](https://pkg.go.dev/modernc.org/sqlite)、[SQLite WAL](https://www.sqlite.org/wal.html)、[sqlc](https://docs.sqlc.dev/en/latest/)。
- [Go TLS](https://pkg.go.dev/crypto/tls)、[lego](https://github.com/go-acme/lego)。
- [Mihomo API](https://wiki.metacubex.one/api/)。
- Mihomo v1.19.33：[配置重载接口](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/hub/route/configs.go)、[配置执行](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/hub/executor/executor.go)、[Listener 更新](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/listener/listener.go)。
- Mihomo v1.19.33：[缺失配置时的初始化](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/config/initial.go)、[Unix socket API 及权限](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/hub/route/server.go)、[DNS 监听](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/dns/server.go)。

## 日志记录

后续按日期追加记录，分别说明变更、验证结果、已知问题和下一步；已确认方案发生变化时，同步更新开头的设计并在当天记录原因。

### 2026-11-09｜确定技术栈与内核部署方式

- **决策：**采用 A 方案，即 Go + Vue 3 + TypeScript + Vite + SQLite；Mihomo 外挂独立运行，安装器统一安装，Agent 通过本机 API 管理。
- **原因：**优先减少外部常驻服务与部署步骤；保留 Agent 和代理内核的独立升级、恢复能力，不为未经实测的内嵌资源收益增加维护耦合。
- **文档变更：**创建本开发日志，在开头记录技术栈、部署边界、配置热重载、发布校验、到期处理及首轮开发计划。
- **验证范围：**对照产品设计 v0.11 和本次已核对的 Mihomo v1.19.33 接口与源码整理设计；当前没有实现代码、构建结果或资源基准数据。
- **下一步：**搭建最小工程，并验证单节点配置发布、实际监听确认、身份撤销与失败恢复闭环。

### 2026-11-09｜补充与节点已有 Mihomo 共存约束

- **决策：**平台内核关闭通用代理入站、TUN 和自动透明代理接管，不默认监听 `7890` 等端口；管理 API 改为独立 Unix socket，DNS 保留内部解析但不监听宿主机端口。
- **实例隔离：**程序、配置、状态、服务和 socket 使用平台专属位置；安装、升级和停止操作不修改节点已有 Mihomo 实例。
- **启动约束：**先准备完整配置，缺失则拒绝启动，避免内核初始化生成默认 `mixed-port: 7890`；启动和重载均检查实际监听。
- **文档变更：**同步产品设计至 v0.12，更新本日志的默认管理接口和配置发布描述。
- **验证范围：**已核对 v1.19.33 的初始化、Unix socket API 和 DNS 监听源码；尚未实现安装器，也未执行双实例共存测试。Unix socket 的目录权限隔离、已有 TUN/透明代理影响和异常启动路径需纳入后续验收。

### 2026-11-09｜安装并验证本机开发环境

- **安装：**在 Ubuntu 26.04.1 LTS / amd64 安装 Go 1.27.3、Node.js 26.13.0 LTS（npm 11.20.0）、sqlc 1.31.1 和 SQLite CLI 3.46.1；四个上游发布二进制包（含下述 Mihomo）安装前均通过官方 SHA-256 校验。
- **位置与使用：**Go、Node.js 和 sqlc 位于 `/opt/meshstrata-dev/`，命令链接已加入 `/usr/local/bin`，无需额外激活；SQLite CLI 位于 `/usr/bin/sqlite3`。下载地址与摘要保存在 `/opt/meshstrata-dev/install-manifest.json`。本机约 1.7 GiB 内存，Go 首次构建可用 `GOMAXPROCS=2 go build -p 2 ./...` 限制并发。
- **Mihomo 隔离：**项目测试内核固定 v1.19.33，安装到 `/usr/local/libexec/meshstrata/mihomo-v1.19.33`，通过 `meshstrata-mihomo` 调用。保留宿主机已有 `/usr/local/bin/mihomo`、运行进程和监听，不安装项目常驻服务。
- **前端验证：**临时工程使用 Vue 3.5.45、TypeScript 6.0.3、Vite 8.3.6、Naive UI 2.45.3 和 Vue I18n 11.4.18，类型检查及生产构建通过。
- **后端验证：**sqlc 生成 SQLite 访问代码；使用 `modernc.org/sqlite` 1.62.0，在 `CGO_ENABLED=0` 下构建通过，数据库插入/查询和 Go 嵌入前端的 HTTP 响应检查通过；SQLite CLI 完整性检查通过。
- **内核验证：**使用独立工作目录和完整配置执行 Mihomo `-t` 校验通过，未启动新的监听。此检查不覆盖四协议转发、配置热重载或生产部署验收。
- **软件源处理：**原系统 HTTP 软件源更新无响应，本次临时指定 Ubuntu 官方 HTTPS 源安装 SQLite，未修改原软件源文件。
- **范围：**环境验证工程位于 `/tmp/meshstrata-dev-check`，不属于项目源码；前端及 Go 库由后续工程的依赖文件管理。开发环境信息统一记录于本节，不另设说明文件。
- **下一步：**按已确认顺序建立最小 Controller、Agent 和前端工程，在工程依赖与锁文件中固定版本。

### 2026-11-09｜确定安装角色与 Controller 同机节点方案

- **决策：**Controller 与 Agent 保持独立进程，首版不内置常驻 Agent 功能；支持 `controller`、`node`、`both` 三种安装角色。
- **同机部署：**`both` 一次安装 Controller、Agent 与独立 Mihomo，并自动按常规可信入网和 mTLS 流程注册本机节点；后续沿用统一发布、校验、撤销与回滚机制。
- **运行边界：**普通 Controller 重启不暂停本机 Agent 的到期处理，也不联动停止 Mihomo；重复安装复用已有身份及状态。
- **文档变更：**产品设计更新至 v0.13，增加安装角色、同机部署及验收要求；同步更新本日志开头的方案。
- **验证范围：**本轮为文档修改，核对组件职责、mTLS、服务独立性和安装角色描述的一致性；安装器与服务故障场景尚未实现验证。

### 2026-11-09｜搭建 Controller、Agent 与内嵌前端基础工程

- **工程：**建立单一 Go module，提供独立 `meshstrata-controller`、`meshstrata-agent` 入口；共用 JSON 配置加载、英文结构化日志、构建信息和命令处理。默认日志级别为 `warn`，开发示例使用 `info`；支持配置校验、版本输出与 SIGINT/SIGTERM 优雅退出。
- **Controller：**开发环境仅监听回环 HTTP，默认 `127.0.0.1:8443`；提供 `/healthz`、`/readyz` 和 `/api/v1/system`，未知 API 使用稳定 JSON 错误码。内嵌前端缺失时明确拒绝启动，不创建伪成功页面。
- **存储：**使用固定版本 `modernc.org/sqlite`、显式 SQL 与 sqlc；启动执行带历史记录的事务迁移，启用 WAL、外键、5 秒 busy timeout 和单连接。初始只保存实例元数据，重复启动保留实例 ID；拒绝较新或不完整的迁移历史。
- **Agent：**不依赖 Controller 或 Mihomo 即可独立运行，仅通过私有状态目录下的 Unix socket 提供本地健康检查，并提供 `healthcheck` 命令。进程锁阻止重复启动，恢复崩溃遗留 socket，不覆盖同名普通文件，正常退出清理 socket。健康状态不代表节点已入网或代理可用。
- **前端：**建立 Vue 3、TypeScript、Vite、Naive UI 和英文 Vue I18n 工程，固定已验证的版本并提交 npm 锁文件。提供七项导航、Dashboard 按需系统信息查询及加载/失败/重试状态，其余页面明确标注待实现；不填充模拟业务数据，不自动轮询。生产资源通过 Go `embed` 随 Controller 交付；Agent 不链接 Controller 的前端或 SQLite。
- **开发交付：**增加英文 README、开发配置、Make 构建/检查/代码生成/独立启动命令。状态分别写入 `.local/controller`、`.local/agent`，目录为 `0700`，Agent socket 为 `0600`；依赖、缓存、二进制和生成的前端文件不入库，提交 sqlc 生成代码和嵌入占位文件。
- **验证：**`make check` 全部通过，包含 Go 单元测试、`go vet`、sqlc 生成一致性、前端类型检查与生产构建、`CGO_ENABLED=0` 的两个二进制构建，以及源码目录之外的临时进程冒烟测试。覆盖配置错误、迁移失败回滚、数据库就绪状态、缺失前端、静态资源、实例 ID 持久性、SQLite 完整性、重复启动、独立启停及健康 socket 清理。
- **验证环境：**本机 `/tmp` 为容量有限的 tmpfs，Make 将 Go/npm 缓存和 Go 编译临时文件放到项目 `.local/cache/`，Go 并发默认限制为 2。沙箱禁止 Unix socket 所需的操作，因此完整运行检查在沙箱外使用临时状态目录、回环端口和项目子进程完成；没有启动项目 systemd 服务，也未操作宿主机既有 Mihomo。
- **已知边界：**本轮是本地开发基础，暂不实现公网 HTTPS、登录、管理 CA、入网、mTLS WebSocket、Mihomo 管理、线路/订阅/发布、文件日志轮转、systemd 模板及三角色安装器；产品文档中的生产部署约束继续作为后续目标。
- **下一步：**实现可信节点入网、节点独立证书、mTLS WebSocket、心跳重连及任务幂等，再推进单节点配置发布与撤销闭环。

### 2026-11-09｜补充反向出口并统一产品设计版本为 v1.0

- **设计范围：**反向出口首版仅由 Controller 同机 `both` 节点承接，Agent 管理可选 frp TCP + mTLS，内部使用 SS 2022 TCP，线路固定为“管理机节点 → 远端出口”；补充独立状态、映射授权、发布回滚、重连与撤销验收要求。
- **版本与引用：**产品设计更新为 v1.0，文件更名为 `Meshstrata_产品设计_v1.0.md`；同步 README 和本日志的链接及当前版本，保留文档内的历史版本记录。
- **验证范围：**本轮仅更新文档；检查版本、文件名、引用、Markdown 代码围栏及差异格式，未执行隧道部署或业务转发测试。

### 2026-11-10｜设计前端交互与分阶段实施任务

- **目标：**先实现可交互前端原型，帮助后续接口设计；不接业务 API，不执行真实节点配置、测量、发布或撤销。
- **导航：**按用户授权优化为 Overview、Nodes、Routes、Client Config、Activity，Settings 位于侧栏底部；Subscriptions 与 Rule Profiles 合并到 Client Config 二级入口。出口策略保留在线路上下文侧栏，发布/回滚统一进入任务详情。
- **交互设计：**新增 `Meshstrata_前端交互设计_v1.0.md`，明确页面路由、操作和返回关系、草稿、四步线路向导、出口规则、订阅与规则往返、状态/观测口径、响应式和可访问性要求。
- **实施拆分：**新增 `Meshstrata_前端实施任务_v1.0.md`，为基础设施 F00 与十个业务模块 P01–P10 明确文件归属、依赖、检查和交付规则；按用户允许的节奏先启动 F00，完成后由用户唤醒设计会话安排各业务会话。指定模型 GPT-6.1 Sol，推理强度 High。
- **技术决定：**沿用 Vue/TS/Naive UI/Vue I18n；计划增加 hash 路由、公共布局和组件、共享演示 workspace、独立 feature 语言资源和页面占位入口，不需要为前端路由改 Go 静态服务器。
- **验证范围：**本轮为设计与任务拆分，核对产品边界、路由/页面归属、文档链接及格式；前端实现和运行验收由后续任务完成。

### 2026-11-10｜交付 F00 前端基础设施与页面契约

- **导航与路由：**固定引入 Vue Router 4.6.4，使用 hash history；完成 19 个命名页面入口、根路径重定向、动态对象上下文、面包屑、活跃导航、页面标题、未知路径/对象提示、query 白名单与内部 returnTo 校验。采用 Overview、Nodes、Routes、Client Config（二级 Subscriptions / Rule Profiles）、Activity，Settings 位于侧栏底部；演示登录为独立布局。
- **共享基础：**拆分应用 providers/layout、公共页面/状态/查询时间/错误/影响确认/实体链接/文字路径/校验与任务反馈组件。补齐全部 P01–P10 指定入口和两个出口抽屉的稳定 props/emits；业务页面明确显示 Pending implementation，没有实现业务算法或将占位检查标成成功。
- **演示状态：**新增共享 domain 类型、只读响应式 workspace 与显式写命令，关联的本地 both Relay、HK/SG/JP Direct、Reverse、离线节点、线路/策略/规则/订阅/发布/用量 seeds；独立保存连接、验证、草稿/已发布修订和清理状态。提供 normal/empty/error/stale/offline/partial 可复现场景及重置入口，无随机结果。
- **草稿与请求边界：**版本化保存非敏感演示对象与投影后的草稿，损坏/不可用存储提示重置，敏感输入独立保留内存。提供 Save Draft / Discard / Stay 离开保护、locale 日期/数字、保留旧快照的查询状态、可取消且卸载清理的一次性模拟任务。Settings 的基础设施沙盒用于后续浏览器检查。系统信息改为明确点击后才调用原 getSystem，带超时/中止，离线不阻断原型；没有业务 API 或自动探测请求。
- **契约与文案：**新增 `web/FRONTEND_CONTRACT.md`，记录路由 helper、公共组件、抽屉接口、模型/读写命令、草稿/场景、i18n、文件归属和后续边界；feature 英语资源独立装载，同步更新 README 的离线运行说明。未修改 Go、产品设计、交互设计或业务任务书。
- **验证：**通过 `npm --prefix web run typecheck`、`npm --prefix web run build`、`npm --prefix web run check:foundation`、`git diff --check`。基础逻辑检查覆盖全部命名路由、query 清理、returnTo 拒绝外链、内存路由返回、404、六种 seeds 与引用、持久化往返/损坏、敏感字段排除及重置。源码检查确认 fetch 只在显式 Controller 查询链路出现，无 setInterval；响应式 CSS 在 <=760px 收起侧栏并使用抽屉。
- **验收限制：**宿主未提供可操作的浏览器工具或浏览器可执行文件，未进行浏览器 hash 刷新/前进后退、无效 ID 页面、草稿确认、焦点/窄屏渲染和网络面板实测；内存路由/源码检查不等价于这些交互验收。未重跑 Go 检查，因本轮不改 Go。所有 P01–P10 业务界面和出口检查逻辑仍待实施。
- **后续：**由用户唤醒原设计会话审阅契约与构建，再按任务书启动业务页；本轮没有创建其他会话或发送跨会话消息。领域模型、query 或草稿字段扩展由集成会话协调。

### 2026-11-10｜复核公共契约并准备页面会话

- **基础复核：**确认 F00 会话完成，工作区干净；重新通过 19 个路由和持久化基础检查，以及类型检查与前端生产构建。业务页仍为明确占位。
- **共享字段：**为节点协议/DNS/资源、订阅分组/客户端、规则文本、任务阶段、用量口径与八组设置增加兼容旧快照的可选字段；扩展页面需要的 query，提供基于稳定 ID 的出口组名 helper。
- **草稿与存储：**为节点接入、线路、订阅、规则增加严格字段投影的非敏感表单数据，保存/恢复均过滤额外字段。修复持久化校验错误地要求网卡目标含 host/port、订阅撤销任务含 routeId 的问题，条目必填 routeId 仍受校验。
- **演示一致性：**普通节点准备四种协议默认值，SS 订阅条目分配独立 Listener/端口，混合线路组改为 All-Proxies，系统端口池对齐 20000–29999。已有浏览器演示数据不会被自动覆盖，可通过 Reset Demo 加载新 seeds。
- **会话协调：**P01–P10 采用独占 feature 目录并行编辑，检查经新增 `web/scripts/check-pages.sh` 的 flock 锁串行执行；禁止页面会话操作共享 Git index，统一由设计/集成会话提交。扩展约定已写入 `web/FRONTEND_CONTRACT.md`。
- **验证：**新增合法目标/任务变体、缺失必填引用和完整表单草稿恢复/字段过滤的回归检查；`check:foundation`、`typecheck`、生产构建和差异格式检查通过。浏览器交互实测仍待页面集成后完成。

### 2026-11-10｜集成 P01–P10 前端页面与操作原型

- **交付：**十个 GPT-6.1 Sol / High 页面会话完成；统一集成总览、节点/接入/详情、线路/四步向导、出口抽屉、订阅与配置、规则与 DomainSet、活动/发布任务、设置与演示登录。19 个命名入口与对象跳转均有实际内容；不调用业务接口。
- **交互优化：**保留面向任务的主导航、底部 Settings、对象关联跳转、显式草稿、发布影响审阅、订阅到规则编辑的返回关系。补齐独立出口草稿与白名单，统一当前 session 配对语义，保留失败编辑前的已发布版本；修正固定端口冲突、自动分配范围、Node Default 分组、重复发布草稿、DomainSet/DNS 输出和续期分配。
- **集成验证：**`bash web/scripts/check-pages.sh` 通过，包括基础路由/持久化/草稿/配对、跨页面配置逻辑、活动任务回归、vue-tsc 和 Vite 生产构建；`git diff --check` 通过。
- **浏览器验证：**隔离 Playwright 1.56.1 / Chromium 141 在生产静态产物上通过 69 项逐文档检查：全部入口、无效 ID、六种场景和 390px 窄屏；运行时错误、自动业务请求、全页横向溢出和控制台警告均为 0。实际点击验证线路候选→出口草稿保存/刷新→Node Default→模拟发布→任务详情，以及订阅→新建 Profile→返回→资料保留→生成订阅。修复验收发现的详情/规则页网格溢出及输入标签关联。
- **工具与产物：**增加可复用纯逻辑和可选浏览器验收脚本。浏览器、依赖库、字体及截图均在忽略的 `.local/browser-check`，未安装系统软件或改变应用依赖；临时预览仅绑定回环并在验收后停止。README、共享契约、会话登记与 `frontend-delivery/集成验收.md` 已更新。
- **边界：**全部动作是有限离线模拟，导出仅为脱敏示例；真实 API、登录、节点控制、运行时协议验证和配置部署留给后续实现。Activity 重试仅推进任务记录，共享策略批量更新和未验证 IPv6/业务 UDP 明确不可用。节点协议/probe/无引用 Listener 的未保存输入只保留当前页。未改 Go，未重跑后端部署/业务转发测试。完整范围与限制见集成验收记录。

### 2026-11-11｜添加节点改为一键命令接入交互

- **目标：**用户实时预览前端，先把添加节点调整为一键安装命令、复制到宿主机、等待节点上线的流程，继续保持无业务接口的原型范围。
- **实现：**在 `controller/web/src/features/nodes` 提供命令预览生成器，整合 Controller/信任资料/一次性 token/节点模式与地址或 Relay；安装详情折叠，复制后自动进入逐项等待，支持手动复制、失败重试、停止等待、过期重新生成与完成后的节点设置入口。
- **状态：**token 只保留在内存，生成命令/基本资料变更会失效旧状态；刷新不会恢复 token，运行中检查十五分钟过期；成功后消费命令，进入设置不再依赖其有效期。命令整体注释，明确是未来 CLI 示例，不能执行真实安装或连接。
- **验证：**完整前端基础/跨页逻辑/活动逻辑检查、类型检查及生产构建通过；新增专用 Playwright 接入流程回归覆盖 Direct/Reverse、复制与等待、失败重试、取消、草稿刷新、过期、剪贴板降级、Shell 转义与 390px 窄屏，无页面运行错误或业务 API 请求。截图及日志在忽略的 `.local/browser-check/enrollment`。
- **工作区：**复用用户正在查看的 5173 开发服务并保留热更新。开始本轮时仓库已有大范围未提交的 Controller/Agent 目录迁移；本轮没有暂存、撤销或混合提交这些既有改动，前端改动随当前工作区保留，后续应与目录迁移完成后的状态分开审阅并提交。

### 2026-11-11｜按网络监管级别统一推荐偏好

- **用户修正：**创建线路不应要求反复选择含糊的 Access environment，分类改为强监管/弱监管，不再以 Mainland/Outside 代表实际网络条件。
- **界面：**Create Route 第一步改为 Exit node，默认继承 Settings 的客户端监管级别与 UDP 偏好，在默认折叠的 Recommendation preferences 中允许仅覆盖当前草稿。说明其作用为新增首跳协议建议与测量样本分组，区别于出口位置和节点标签，不重写选定 Listener 或已发布路径。Settings、节点新建/编辑/筛选、线路测量和摘要统一使用 Strong regulation / Weak regulation。
- **兼容：**规范值为 `strong_regulation` / `weak_regulation`；读取旧快照时兼容转换地区枚举，涵盖节点、Settings、发布/草稿修订、嵌套线路草稿和测量记录，并兼容旧节点筛选链接。不会根据节点国家/IP 自动赋值，不重置演示数据。统一缺省为弱监管，修正创建与 Settings 原先不同的默认回退值。
- **验证：**`bash controller/web/scripts/check-pages.sh` 通过基础回归、跨页逻辑、活动逻辑、类型检查和生产构建；新增覆盖旧数据转换、首跳协议建议与缓存分组隔离。专用 `check-regulation-browser.cjs` 通过默认继承、折叠偏好、草稿覆盖、协议建议、统一分类、旧草稿/链接与 390px 窄屏检查，无运行错误、翻译缺项或业务请求。预览/结果在忽略的 `.local/browser-check/regulation`，开发服务继续保留。
- **交付状态：**产品设计与交互设计已同步。当前仍有本轮开始前的大范围目录迁移未提交，本轮未夹带或撤销该重构；变更保留在当前工作区，待目录迁移完成后分别审阅并提交。

### 2026-11-11｜交付简体中文与英文界面适配

- **执行方式：**按用户指定启动 GPT-6.1 Sol / Extra High 执行子会话。独立侧栏新会话工具连接失败未创建成功，执行子会话完成主实现后因工作区额度不足中断；用户要求继续后，由原设计会话完成剩余修复与验收。
- **界面：**新增通用与全部 11 个 feature 的 zh-CN 资源；Settings 提供 English / 简体中文即时切换和保存，首次跟随浏览器，保存选择优先，中文变体归一为 zh-CN，不支持的值回退英文。Reset Demo 保留明确语言选择。Naive UI 文案与日期、Intl 格式、HTML lang 和当前页面标题同步变化，无须再次导航。
- **数据与边界：**语言切换不重写对象名、事件、规则语法、机器标识、协议参数或用户输入；强/弱监管分类及节点命令接入流程保留。补齐订阅日期数字、观测展示枚举和动态状态/校验文案。仍为离线原型，不新增业务 API 或真实接入。
- **收尾修复：**损坏的语言偏好即使是非字符串也不阻止工作区启动，不丢弃其他对象；域名集编辑期间被移除时，中文/英文错误正确传递 detail 标识；验收脚本兼容 Not Found 的 h2 标题，并在成功后清理历史失败截图/记录。
- **验证：**完整 check-pages 通过，包含基础检查、12 模块 1,990 个文案键/插值/双语编译、1,770 静态调用、166 动态校验发出点、状态矩阵、跨页/活动逻辑、类型检查及生产构建。真实浏览器通过 118 次双语/页签/场景/窄屏访问和 7 组行为检查，运行错误/翻译警告/业务请求/横向溢出均为 0；额外通过损坏偏好、记录保留与域名集错误插值回归。git diff --check 通过。详见 frontend-delivery/P11-i18n.md。
- **运行与工作区：**恢复并保留 127.0.0.1:5173 开发服务；测试依赖、中文字体、日志和截图放在忽略的 .local/browser-check。已有未提交的 Controller/Agent 目录迁移及前轮前端改动均保留，没有混合提交或推送，也未运行无关后端部署检查。


### 2026-11-12｜B00公共契约与数据基础

- **公共代码：**新增`internal/domain`稳定随机ID/JSON安全修订、错误/字段定位/冲突、列表和任务/逐节点结果，`internal/control`版本化command/result/receipt/hello及严格解码、ArtifactSource和Agent本地检查点/授权/outbox边界；`internal/platform.Manager`显式systemd/OpenRC。未引入持续遥测。
- **API与前端：**`controller/api`提供OpenAPI/控制JSON Schema及安全域/任务/资源不变量契约；只有原system元数据API已实现，预留命名空间统一404，不开放未鉴权业务写接口。新增独立wire类型和显式live/demo数据接口、字段投影/中止/CSRF/错误处理，未被页面导入，没有切换live或新增自动请求，保留完整演示行为与双语。
- **数据实现：**保持001迁移不变，新增002含37张关系表，覆盖节点、节点DNS、Listener/端口/引用、固定路径与出口修订、规则/DomainSet、订阅条目/身份代次/凭据引用、任务/DAG/逐节点证据、测量/事件/设置。任务意图/DAG落库及结果sequence去重、修订CAS为实际事务代码；引用释放幂等、确认清理才释放端口有SQL约束。稳定entry与可更换identity代次分开，旧撤销墓碑不复活。sqlc查询分文件并冻结共享生成权。
- **完整开发计划：**新增剩余开发流程与backend-delivery登记/B00证据，按固定B00–B18/T01–T08安排独占目录、接口依赖、前端操作/API/持久模型/测试映射、003–020迁移槽位、独立集成与多机验收、返修后测新提交。后续未自动派发，本轮不建worktree/子代理/其他会话，不跨会话发消息。
- **正式平台范围：**同步当前产品设计、README和本日志，Ubuntu/systemd与Alpine/OpenRC并列支持controller/node/both及可选frps/frpc，必须验安装/启动/独立生命周期/日志/重复安装/升级恢复；Alpine运行预编译产物，无Node/Go运行依赖，musl/静态与外部二进制兼容进T07正式验收。首接Cloudflare DNS-01+证书导入、IPinfo+手工覆盖。当前仅契约，B17服务/安装器尚未实现。
- **验证：**完整`make check GO_PARALLEL=1 GOMAXPROCS=1`、`check-pages.sh`（含1990双语键/插值、跨页/活动/适配器检查、类型检查与构建）、生成一致性及差异格式检查通过。新增测试涵盖新库/001升级/instance_id、外键/隔离/凭据代次/墓碑/确认清理、任务幂等/DAG/事务回滚/修订冲突、消息序列化/拒绝及Schema字段一致性。最初沙箱内Agent Unix socket测试被系统权限拦截，随后获准在沙箱外执行原完整检查通过，未跳过或削弱检查。两二进制CGO=0且file确认静态链接。
- **浏览器：**独立临时回环端口使用.local内现有Playwright/Chromium，通过69项页面/场景/390px检查、线路/订阅点击流程，以及118次双语访问和7组行为检查；无运行错误/翻译警告/自动API请求/横向溢出，临时预览已停止，不改原5173服务。日志和截图在忽略的`.local/b00-*`与`.local/browser-check/b00/`。
- **实际边界：**没有远程部署或读取测试服务器凭据，没有操作宿主既有Mihomo；真实管理认证/加密、入网/mTLS、Mihomo控制/发布/到期、业务API、frp/公网证书/位置/测量/安装升级均留后续。存储和接口不能当作真实多机成功。B00独占Git，检查后提交推送当前分支，实际结果见本会话最终回复；阶段1需用户在主协调会话说“继续”才派发。

### 2026-11-12｜I00独立契约复核与阶段1稳定基线

- **产品纠正：**恢复HTTPS `/subscriptions/v1/config/{token}` 专用download-only能力链接，Copy URL可直接导入，header仅可选；刷新后通过管理员+Origin/CSRF保护的专用动作再次获取当前链接。普通DTO不含token/URL。B08/010明确增加subscription_download用途及可恢复密文引用，hash验证、原子重置/撤销，001/002不改。统一no-store/no-referrer/无重定向与能力链接脱敏要求，B00历史报告保留并在I00说明纠正。
- **阶段1接口：**新增internal/secretstore.Cipher/Binding/Sealed、internal/adminauth.Guard、storage.Database作用域内sqlc查询/单库短事务；B01实现、B02注入，9443入网/mTLS独立于cookie。阶段1交接写清构造/错误/独占路径/最低测试及B03→B05边界，没有实现业务。
- **并行验证：**scripts/backend_check.py从明确I00提交建立忽略的单模块白名单副本，仅在副本应用本模块SQL/精确依赖并生成/测试，flock串行、共享缓存及-p1；新增4项隔离/拒绝测试。I01在业务会话结束后统一正式迁移003–005/锁依赖/sqlc/接线及全量检查。
- **验证：**原工作区针对性Go测试、能力URL/刷新恢复/鉴权与404契约、仓储事务提交/回滚/取消测试及helper隔离测试通过。沙箱内既有Unix socket测试遇setsockopt限制，获准沙箱外执行原make check退出0；完整check-pages含i18n/适配器/类型检查/构建退出0；未重复无关浏览器套件。报告及日志路径见backend-delivery/I00.md。
- **交付范围：**实际会话ID由环境一致确认并登记，未创建其他会话/子代理或跨会话发消息，无远程部署/凭据读取/live切换/新业务接口。I00独占Git按约提交推送；B01/B02/B03技术基线已备齐，但须用户在主协调会话说“继续”才派发，本会话完成I00后停止。

### 2026-11-12 I01 阶段1统一集成

- 合入B01管理认证/加密、B02 CA/入网/mTLS与B03固定Mihomo适配器；003–005正式迁移、精确依赖和sqlc生成。001/002及模块历史报告不改。
- Controller显式HTTPS安全模式接真实Cipher/Guard/单一Store，独立9443；本地prepare-local/initialize-admin与Agent enroll可执行，不经argv/普通JSON保存敏感值。开发回环HTTP继续只健康/演示。
- Agent以持久初始状态control_only接真实身份、续期、Hello/保活/重连，命令和receipt拒绝，不冒充B05持久业务执行。移除管理身份不等同代理清理，revoke任务保持待清理。
- 补普通二进制本地组合脚本、当前集成源码真实四协议runner、无Go/Node真机产物构建入口及T01计划。完整检查/证据及限制见backend-delivery/I01.md；T01不自动启动，完整发布/到期T02、Reverse T05、两平台三角色安装/frp T07。


### 2026-11-13｜T01 阶段1独立Ubuntu/Alpine真机验收

- 固定待验产品f5702078aa48f946fb3c9ee35af65e991a4fc493；只新增T01驱动/脱敏报告，无产品实现、迁移或前端修改，无子代理/新会话/跨会话消息。低并发共享锁构建CGO0产物，目标无Go/Node安装，两端传输及最终SHA校验通过。
- Ubuntu24.04/systemd与Alpine3.23.7/OpenRC均实际运行Controller+Agent：受信HTTPS管理员认证/CSRF、入网丢响应同CSR恢复/双CSR竞争、mTLS续期/重连/身份保持、真实移除/旧控制连接消失/旧证书拒绝、独立生命周期、五类故障拒绝及跨UID Unix socket保护通过；control_only没有业务发布执行。
- 固定Mihomo v1.19.33两平台四协议本机TCP/业务UDP/撤销/精确旧会话清理/另一身份隔离/API假成功检查通过。真实双向公网四协议均无回显且TCP超时，不能把坏凭据超时计为认证拒绝。互换Controller角色的远端Agent入网均退出1。
- 正式Controller前后回环ready的窗口内，构建机及另一测试机到两端公网8443/9443均超时；未修改防火墙/云规则/SSH配置，尚未定位上游原因。T01整体阻塞，阶段2不可开始；没有以本机结果替代多机成功。首次驱动错误及超时遗留测试PID均有记录/精确回收。
- Alpine435MiB上真实认证KDF/节点控制有界观测无OOM；最后Controller VmHWM148228KiB、Agent9116KiB，不承诺固定资源。最终两机本轮程序/活动Unix socket均0、原宿主监听一致、0700根保留私有失败证据，关闭本轮SSH复用。
- 交付documents/backend-delivery/T01.md、T01-evidence.json与scripts/integration/t01；检查后独占Git提交推送，实际提交号见最终回复。阶段分工维持T02/T05/T07，前端仍demo。本会话停止，后续由主协调在用户“继续”后安排。

### 2026-11-13｜T01-N01 公网阻塞定点调查

- 实际会话01a1d3da-def4-7640-bdef-25d87decd6d8；沿用checkout，固定待验产品仍f5702078aa48f946fb3c9ee35af65e991a4fc493。只增测试/报告，无业务源码、迁移、前端修改，无子代理/其他会话/阶段2。
- 严格核对两机清单、身份、接口/公网NAT、IPv4源路由、监听所有者及真实存活；独立CGO0随机回显helper在共享锁下低并发构建，单独记录摘要。双端包头证实SYN/UDP出站，目标无外部入站；单端口取消源过滤并以回环阳性对照再次确认，内核抓包丢弃0。
- Ubuntu本机INPUT ACCEPT；Alpine获授权安装小型诊断CLI后确认运行nft为空、iptables ACCEPT、防火墙服务未启动；未加载包内示例规则。未修改网络/SSH/云规则；尚不能区分具体云ACL、安全组或Alpine公网NAT映射。没有以超时计认证拒绝或以随机回显计代理业务成功。
- 本轮44次回环字节相等，88次公网探针超时，真实跨机控制/CSR竞争及双向四协议补验仍阻塞。T01原结论不覆盖，阶段2门槛仍否；给出含精确/32及45分钟规则/回滚的私有恢复操作单，需云侧定位/最小恢复后再补验。
- 两轮各自精确PID/tcpdump/Unix socket清理、原监听一致、固定产物最终SHA校验均通过；0700失败证据保留，SSH复用关闭，无公共代理。Go构建/vet、Python语法及diff检查通过，不跑无关前端全套。交付backend-delivery/T01-N01.md与对应JSON，独占Git提交推送后停止。

### 2026-11-15｜T01-N02 公网恢复复查与双机验收

- 实际会话01a1df43-8ece-7ab1-bf65-a7db36d1e829，沿用checkout与固定待验产品f5702078aa48f946fb3c9ee35af65e991a4fc493。仅测试驱动/报告，无产品业务、迁移、依赖、前端变更，无其他会话/子代理/阶段2。
- 两机旧产物完整SHA/COMMIT/锁定Mihomo再次核验；远端本地复制二进制，在全新0700状态重新prepare-local/初始化/入网，不复用过期或已移除身份。共享锁低并发CGO0编译测试helper，目标不装Go/Node。
- 独占38443真实IPv4探针16次公网、8次回环全部匹配，双端限时限量包头有实际入站/返回、丢弃0。没有云规则修改记录，不声称用户具体改动哪条规则；T01/N01旧失败证据保持。
- A Controller+A/B Agent及B Controller+B/A Agent两个公网拓扑通过：受信HTTPS/鉴权/CSRF、跨机入网/mTLS/续期、重连/双端重启身份保持、202移除旧连接消失/旧证书明确TLS拒绝；缺bundle/可信Relay仍501，任务仍queued/not_checked/cleanup pending。
- 两主机CSR竞争仅一胜，进一步证实获胜CSR200同证书、失败CSR409且无证书；丢首个响应体后同CSR安全恢复，私钥各留生成节点。信任负向请求计数沿用T01本机证据，未伪称新增跨机错SAN或HTTP计数覆盖。
- 双向SS2022/Trojan/VLESS REALITY-Vision/Hy2八组TCP业务、独立UDP业务和错误凭据全部通过；Hy2用全新客户端明确认证404，不以业务超时判拒绝。受控REALITY目标、既有独立撤销/精准会话清理的范围仍分清。
- 两机oom_kill均0→0，Alpine正式Controller采样VmHWM149256KiB、Agent最高9120KiB；未连续采样Mihomo峰值，不作固定资源承诺。精确PID退出、活动socket0，每机3个失效socket文件已清理；原监听A14/B2完全一致，SSH正常、复用关闭、无公共代理，0700证据保留。
- helper编译/Go vet、Python语法、真实双机运行、diff检查通过；固定产品路径无差异。交付T01-N02报告/脱敏JSON及私有窗口结束说明，临时测试规则可按实际新增ID撤回。结合T01原本机通过项，阶段1门槛现已满足；Agent仍control_only、前端demo，后续由主协调等待用户下一次“继续”再安排，本会话提交推送后停止。

## 2026-11-15｜I02-P 阶段二契约与并行开发准备

实际会话`01a1df57-e740-7071-a41e-36865f4fd981`，沿用原checkout/分支，起点c5b8d09，独占本批共享代码/构建/Git；未开子代理、会话或worktree，未远程部署。T01-N02已满足阶段1门槛，历史T01/N01失败不改。

新增根control强类型私有Bundle格式1、确定性编码/严格解码/摘要与任务节点绑定、固定修订向量/受限材料引用、授权过滤及永久墓碑、五阶段Snapshot与CAS DurableState；离线到期restriction证据绑定原真实授权任务并沿用sequence/receipt/Hello分页，保留命令与序号高水位。阶段一Store对无法持久的扩展结果拒绝确认，B04新Service负责未来完整证据存储；control_only及未实现路由行为保持。API schema/契约同步，未实现发布或执行业务。

扩展隔离检查支持B04→006、B05→007，正式001–005摘要冻结；B05的缺006仅副本scratch no-op。11项工具回归通过，含临时fixture真实sqlc/test/vet及隔离/缺源码/prepare-only等负向检查；这不是B04/B05业务通过。最终完整make check、check-pages、公共协议/API/storage/B02/control_only针对性test/vet及schema检查通过。首次沙箱socket限制失败保留，批准后完整原命令通过。详见[报告](backend-delivery/I02-P.md)和[阶段2交接](backend-delivery/阶段2交接.md)。

B04/B05已具备同一I02-P最终提交并行启动条件；006/007、依赖/dbgen、入口/CLI/生命周期共享接线仍由I02在两模块完成后统一处理，T02另行独立验收。当前Agent仍control_only、缺产物认证后501、前端demo，未称完整发布或上线。最终提交hash/推送状态由本轮最终回复提供，本批完成即停，等用户在主协调会话再次“继续”。


## 2026-11-17｜I02 阶段二统一集成

会话 `01a1e530-9ab0-7d21-9101-4b50f8d45f1a`。B04/B05 接入普通安全 Controller 与显式 Agent runtime，安装 006/007、冻结 001–005，使用现有 x/sys 版本锁。任务管理 API 已接通，可信本地发布 CLI 使用现有单写者锁。节点独立密钥、Mihomo 私有重载目录、artifact/effective 摘要分开、终态原授权的逐身份清理证据和保守首次下载恢复路径已集成。

本机测试检查真实 TLS 和独立代理进程，包括双节点 DAG、外部端口冲突及回退、离线到期旧连接和保留身份、进程故障及重放、部分 cleanup 与端口复用。验证范围、首次失败与后续计划见 [I02](backend-delivery/I02.md) 和 [T02计划](backend-delivery/T02计划.md)。本轮没有远程部署，前端继续 demo，后续由主协调独立派发 T02。

## 2026-11-17｜T02 部分验收与独立收尾

原 T02 会话 `01a1e758-cd02-7df3-83e7-4c99cd7a5405` 在两平台部分实测后中断。收尾会话 `01a1e7d2-2c52-76c2-bd4a-09683a9a08a6` 固定复核产品 `e31787e9d75da298d73c6950852b497ea279d3f5`：具体 IPv4 的双向拓扑、协议分项、各平台 Agent 的冷启动过滤和软件崩溃边界有阳性证据；通配绑定、端口冲突后的回退、部分到期和保护路径仍有未排除的问题。延后容量及硬件覆盖不阻塞 B06/B07/B08 的独立实现；相关的真实发布与撤销验收继续待证，阶段三未派发。

本轮仅复核证据并独立只读清点两台测试机。原监听及归属一致，无本轮活动进程、Unix 监听或公共代理；私有状态和未提交测试草稿保留。未修改产品源码，未重跑中断场景。见 [T02 报告](backend-delivery/T02.md)、[失败归因](backend-delivery/T02-triage.md) 和 [脱敏审计](backend-delivery/T02-audit.json)。

## 2026-11-17｜R02 核心边界定点复核

本地复现并修复 Linux 双栈通配监听的误判：按受管 PID/FD/inode 核验每 socket 的 IPv6-only 属性，UDP 需显式端口绑定。修复已确认空 Startup 在候选失败后无法确认恢复、到期与回退确认竞争被记为普通失败、以及读不到已登记进程身份时保护性停止可能误报成功的问题。离线到期、端口保留和独立保护性退出测试通过；执行范围、诊断与观察器建议见 [R02](backend-delivery/R02.md)。

T02 保持 partial / interrupted，旧提交的阳性不自动覆盖 R02。B06 路径/出口、B07 规则/DNS、B08 订阅/token 的独立部分可以开始，仍需在集成阶段补证默认绑定、到期业务与实际冲突回退，未开后续会话。

## 2026-11-17 · I03-P 阶段三准备

同一提交冻结 B06 线路/出口、B07 规则/客户端生成、B08 订阅/授权的进程内接口及 008/009/010 独占提案槽。新增多跳、固定末端策略和独立内部链路身份的离线格式 2；生产仍为格式 1。隔离工具校验正式 001–007、只覆盖本模块并在副本中生成、测试、vet。详见 [I03-P](backend-delivery/I03-P.md) 和 [阶段3交接](backend-delivery/阶段3交接.md)；未开始业务、I03 或 T03，T02 仍部分完成。


## 2026-11-18｜I03-A 数据库与 Controller 网关集成

会话 `01a1eca2-9669-77e2-9d4a-d9f1dc15a0de`，基线 c46a256，沿用当前 checkout/分支。先复现 B06/B07/B08 原隔离检查，再安装正式 008–010、精确依赖与 sqlc；001–007 保持字节不变，本次后 001–010 冻结。SQLite 历史 parent FK/CA/凭据升级及失败回滚、真实 B01/B04/B06/B07/B08 进程内联合路径已验证。

Controller 网关增加双格式 artifact 分派、不可变 V2 密文、真实节点/端口/内部链路账本、审阅与能力 fence、cleanup 持久新代重试/丢回复补偿。修正订阅删除后重加历史、独立实际入口端口、稳定客户端代理标识与可选业务 TLS leaf pin。完整检查及阳性/未证边界见 [I03-A](backend-delivery/I03-A.md)。生产 V2 能力提供者为空，未改 wire、Agent 执行/恢复或 composition/业务 HTTP；前端继续 demo。B/C/T03 均未启动，无远程操作；T02 草稿和测试机保持原状。本批完成即停，提交推送以最终回复为准。

## 2026-11-19｜I03-C 普通 V2 组合与安全业务 HTTP

显式配置普通 Controller/Agent 的 V2、可信本地材料/拓扑、mTLS 库存与出口观察，组合真实 B06/B07/B08 和可恢复业务 worker；安全 DTO、CAS/幂等、有限分页/归档引用、线路/规则/出口/订阅 HTTP 与外层敏感下载同步 OpenAPI。正式新增 011，001–010 保持冻结。修复策略预览 slice/排序、发布后出口观察刷新，以及多入口共享下游时重复 fence 的事务失败；凭据版本和重放回执同事务。

本地普通 CLI/Mihomo 验收、完整门禁和实际模式边界详见 [I03-C](backend-delivery/I03-C.md)。前端仅 wire 类型和阶段四对接说明，仍为 demo。T03 仅[计划](backend-delivery/T03计划.md)，未派发或执行；T02 partial/interrupted 与 R02 真机待证项不改变。没有子代理、worktree、SSH 或宿主网络配置变更，原 T02 草稿与缓存未触碰。最终提交、推送和带完整 commit 的静态产物以报告/最终回复为准。


## 2026-11-22 T03 独立 Ubuntu / Alpine 多机验收

固定 I03-C 产品 `b71ee3a094265a91d1e671f8a89ffa45df30c35d`，九项哈希和双CLI完整版本绑定后，在授权两主机经普通CLI/HTTPS/mTLS/真实worker测试。双方向四入口、混合两/三跳、共享后缀和策略修订隔离/真实回收、provider原生拉取刷新及主要授权生命周期通过；离线到期新旧连接实测约2.98秒，另一存量身份保持。保留观察/订阅收敛及SOCKS5失败，精确原任务比较受阻；未验TUN/GUI/IPv6/公网三层DNS/业务UDP/接口绑定。细节、失败重试和收尾见 [T03](backend-delivery/T03.md)。仅测试和文档提交，产品未改；T02历史不变，不开启修复/阶段四，交付后停止。

## 2026-11-22 R03 T03失败定点归因与修复

本地读取已有私有T03安全证据，未SSH或部署。旧代码确定性复现观察迟到清新槽/失败断会话，以及无引用HTTP策略仍要求新观察而阻塞新SOCKS5路线；增加精确槽fence、显式协商的安全失败报告、按node/DNS/完整target Pin的有界退避，并仅在新候选中保留监听引用策略及新审阅策略。旧artifact、目录历史、Origin、永久墓碑和真实cleanup释放顺序保留；001–011未改、不新增迁移。

普通CLI本地HTTP停止cleanup/归档→SOCKS5错误/正确新Pin、correct-first、真实TCP/负认证/current evidence/停出口拒绝，以及Node Default新订阅真实task确认与正常双端重启后的原task/digest/确认和存量TCP通过。中间失败保留；T03原报告/sourceHash和T02中止草稿未改。完整检查、边界、产物及T03-R01最小独立双平台矩阵见[R03](backend-delivery/R03.md)和[证据](backend-delivery/R03-evidence.json)。F01/F03/F04不能据本地通过关闭，F02仍待原环境复验；本轮不启动下一测试会话或前端阶段，交付后停止。

R03检查补充：完整make check与页面/i18n通过；完整I03-C普通CLI在四协议/多跳/授权生命周期阳性之后，离线到期后的删除cleanup90秒未收敛，记R03-L01，原因未唯一定位，保留整轮fail及安全日志。追加单次定点lifecycle诊断只记录其实际结果，不能覆盖该失败；交付保留独立T03-R01的关键复验门槛。

## 2026-11-22｜T03-R01 R03后独立双平台复验

固定产品`a9398959b19cc5ffa0ab71e8a03efbe73aa14aa8`；报告提交以本轮最终回复/Git另记。13阶段按验收性质5pass/5fail/3blocked（runner原始5pass/8fail）。双方向冷库存及Node Default精确原task/artifact跨正常双端重启通过；Ubuntu fresh SOCKS5及正向共享/Pin隔离/最后引用回收通过。Alpine出口观察有三次持久化INVALID_ARGUMENT/负age_ms；Ubuntu HTTP清理后SOCKS5观察仍失败；正向完整历史HTTP入口task验证RELEASE_FAILED。额外Ubuntu TCP29443–29445/UDP29443本机成功而Alpine→Ubuntu超时，阻断反向三跳/共享；未改网络、未重跑失败。r11助手变量错误只以r13单次新状态补证，原记录保留。

F01本轮冷首次观察通过、原根因未唯一证明；F02完整顺序阻断、F03仍失败；F04本轮精确路径双方向通过、原根因未唯一证明；R03-L01在前置失败/网络阻塞处未到达，保留未关闭，不用短lifecycle替代。报告也明确重连新鲜采样及初始管理员会话字面秘密扫描的助手覆盖缺口。260份远端+32份本地日志对记录秘密模式零匹配；两端九项摘要复核，原监听/PID/服务/路由/DNS/OOM保持，远端唯一私有根已精确删除，本地原始证据保留。只提交测试助手/脱敏报告与登记，原T03/R03四文件不变，T02 partial/interrupted及保护草稿不动；001–011冻结、012–021预留，前端demo。交付后停止，不自动派修复或阶段四。详见[T03-R01报告](backend-delivery/T03-R01.md)及[证据](backend-delivery/T03-R01-evidence.json)。

## 2026-11-23｜R04 观察时钟容差

用户明确授权继续测试并自行判断毫秒级时间戳问题。库存与出口观察增加最多1秒未来时钟容差，原时间窗/TTL/过期、session/revision/DNS/target等约束不变；真实SQLite定点红/绿及releases/control/Agent control测试和vet通过，沙箱socket失败及获批重跑分别留证。Ubuntu指定额外TCP/UDP端口先前12次回显成功，新专用多机轮仍需重新预检。完整历史将区分原3端口布局与足够且不重叠的正常测试布局；不以容差修复宣称r05/r09/R03-L01已关闭。见[R04](backend-delivery/R04.md)、[证据](backend-delivery/R04-evidence.json)。产品修复提交后构建固定产物，再按既有要求另开T03-R02专用测试会话；不进入阶段四，原记录、T02保护草稿和迁移冻结保持。


## 2026-11-23｜T03-R02 独立双平台复验

固定产品 `805d79e2c0c9869f55977da6bc8812dfd79b58e3`，报告提交另记、仅本地保留不推送。13阶段按验收性质8pass/2fail/3blocked（runner8pass/3fail，另2个网络前置产品not_run）。双向新鲜观察、fresh SOCKS5及精确原任务跨正常双端重启通过；Alpine完整HTTP→SOCKS5顺序/旧策略过滤与反向三节点完整共享通过。Ubuntu顺序仍在新正确SOCKS5 current30s失败；原r09布局再次HTTP入口RELEASE_FAILED，根因未唯一定位。扩展历史池TCP28447–28455双向、Alpine→Ubuntu TCP29446–29452超时，R03-L01后段未到达/未关闭。正向共享第三订阅其实confirmed，之后下载链接HTTPS重置，归传输阻断，不误报task失败、不重跑；反向共享独立完整通过。

原指定额外TCP29443–29445/UDP29443本轮预检通过。共享首次执行前另登记足够无重叠布局（额外Ubuntu仅SS2022），不替代完整历史。332份远端/最终本地日志对记录秘密/私有材料零匹配，初始cookie/CSRF已记录；13个远端状态根与固定产物副本根精确清理，原监听/PID/start/服务/路由/DNS/OOM保持。只写测试工具、脱敏报告与登记；原报告不改，T02保护草稿不动，迁移冻结、前端demo及GUI/TUN/IPv6/DNS/业务UDP/T07与延期矩阵保持。完成后停止，不自动修复/派发下一阶段。见[报告](backend-delivery/T03-R02.md)、[证据](backend-delivery/T03-R02-evidence.json)。

## 2026-11-23｜R05 库存接纳与SS UDP

R04独立T03-R02已提交af171b8：8pass/2fail/3blocked，时钟相关路径通过、Ubuntu顺序和原r09仍失败。隔离定点已复现并修正：出口validate须先有current库存，SS必须显式udp=false以覆盖锁定核默认true；真实DB/AEAD红绿、相关7包test/vet及实际锁定核端口占用对照通过，合入源SHA与已测副本一致。用户补开TCP28446–28447后双机8次回显通过，下一专用轮按五槽正常池验证完整历史。原失败/HTTPS重置及R03-L01仍待新产物证据，不混写R02结果，不进入阶段四。见[R05](backend-delivery/R05.md)、[证据](backend-delivery/R05-evidence.json)。


## 2026-11-24｜T03-R03 R05 固定产物独立复验

实际多机执行2026-11-23，产品 `d1d49dd474bee28787f251514078910d1f375b73`；报告独立本地提交，不推送。11个新状态7pass/3fail/1blocked：fresh SOCKS5、HTTP→SOCKS5顺序与精确原任务跨正常双端重启均双向通过；反向三节点完整共享通过。R05后原Ubuntu顺序接纳失败未复现。正向完整历史保留四协议/多跳/出口前置历史，provider、续期/重加/规则采用、双端重启、离线到期4.777s≤12及恢复后到期身份删除cleanup66.933s≤90通过；最终11订阅revoked、15操作cleanup confirmed，路线归档回执cleanup pending，Ubuntu owned kernel仍持有内部TCP28443/28444，最终90s端口释放失败。R03-L01保持部分阳性但未关闭，不能签完整验收。

原三槽前缀第四Hy2路线publish409 REVISION_CONFLICT，未到原HTTP TCP29443/Hy2UDP29443共存点；正向共享新完整策略Pin路线同样publish409，未到旧“第三订阅confirmed后download-link HTTPS-reset”位置，两项原记录不追认闭合。反向完整历史最小五槽45项预检中仅Alpine→Ubuntu TCP28447超时，产品not_run；不重试或扩大端口池，没有泛开端口要求。新问题T03-R03-F01（发布接纳冲突）、F02（最终内部端口释放）、N01（单次必要路径超时）及证据边界分别登记。

18次冷库存最长8.994s；原55/50/30/90、24s客户端及12s到期预算保持。593份远端/最终本地助手日志对记录秘密编码和私有材料零匹配；初始cookie/CSRF已捕获，交付另扫描。11个远端状态根和两端固定产物seed已精确删除，九项摘要一致，原监听/PID/start/服务/路由/resolver/OOM保持。原报告/工具字节、T02 partial/interrupted与保护草稿、迁移冻结及前端demo保持。仅交付测试工具/脱敏报告/状态文档后停止，不修产品、不派新聊天、不发消息或进入阶段四。详见[报告](backend-delivery/T03-R03.md)、[证据](backend-delivery/T03-R03-evidence.json)。


## 2026-11-24｜T03-R04 反向完整历史补测

固定产品 `d1d49dd474bee28787f251514078910d1f375b73`；本次执行/报告均2026-11-24，独立本地报告提交、不推送。仅补做R03 r09旧product not_run路径：1新状态0pass/1fail/0blocked，45/45必要网络预检通过。Alpine Controller/Ubuntu首节点/Alpine中间节点/额外Ubuntu，真实客户端Ubuntu；四协议/wrongpin、保留多跳与HTTP/SOCKS5历史、provider/双身份/reset/renew/重加/规则采用/正常双端重启完整通过。离线45s到期拒绝5.592537s≤12，恢复后过期身份删除cleanup8.666s≤90，其他身份存量继续、重复删除稳定。

最终11订阅及11入口revoked、15操作cleanup confirmed，八路线归档回执cleanup pending；Ubuntu首节点池重绑通过，Alpine中间owned kernel PID2821/start215355149在90s后仍持有TCP28443/28444（FD7/inode240759、FD10/inode240945，Unix peer PID一致），记T03-R04-F01，扩展旧T03-R03-F02平台范围。额外Ubuntu最终重绑依赖停止。公开history仍published，38任务succeeded不能证明内部link清零；公开API无retiring-link投影，未使用业务SQL，唯一根因未定位。R03-L01双向核心历史阳性但整体未关闭，旧Ubuntu残留、发布409、原同号端口前缀和HTTPS-reset问题不追认闭合，R03原7pass/3fail/1blocked不改。

助手准备错误断言（commit字符串计数）在网络/产品启动前留证后改为JSON字段校验，只继续未执行的Alpine传输；网络和产品各一次，无失败例重跑。417份日志记录秘密编码/私有材料零匹配，精确交付另扫描；两端状态根精确删除、无seed，正常stop-runtime均0且不算产品cleanup通过。九项SHA/COMMIT/实际双CLI核验，原监听/PID/start/服务/路由/resolver/OOM保持。旧报告/助手99个保护摘要不变、T02保护/迁移冻结/前端demo及未验边界保持。只提交报告/助手与登记后停止，不修产品/推送/派新聊天/发消息/进下一阶段。见[报告](backend-delivery/T03-R04.md)、[证据](backend-delivery/T03-R04-evidence.json)。


## 2026-11-24｜R06 内部链路退休与发布自竞争

只读已有安全DTO/时间线/已扫描日志，定位最终owned内部端口残留对应的retire worker GRANT_ORIGIN_UNCERTAIN：逐条退休时其他同节点退休listener被active/none校验拒绝。内部退休cleanup现在只可携带当前确认基线完全相同的兄弟链路，保留完整Pin/Origin/session/节点/接收方fence；普通发送者确认移除前下游保持pending，永久移除节点保留既有授权及独立清理语义，真实确认后才释放端口。

发布HTTP与worker可同时恢复同一意向，在初次gateway task lookup后相互推进runtime revision，较慢一方回假409。新增按publication/context、最多128活跃键的准备到绑定协调；不重试CAS/换Pin/随机任务。真实用户修订仍409，原r07/r10阶段采证不足不追认唯一事故链。旧R05组件红、新组件与完整make check/页面门禁绿；普通双CLI完整历史事实、扫描/源码摘要、完整commit产物与独立T03-R05矩阵见[R06](backend-delivery/R06.md)、[证据](backend-delivery/R06-evidence.json)。不改旧报告/工具、迁移和T02保护路径；仅精确本地提交、不push/SSH/远端测试/开聊天/派子代理/发消息，交付停止。

R06本地最终事实补记：初始完整CLI例因助手对已revoked对象新键重复DELETE404保留fail，第一次继续的下游未启动准备失败也保留；同一私有历史下游优先普通恢复后，先证明两个中间/一个终端owned监听已恢复，再普通API完成14订阅清理和11路线归档。三节点池0.016/9.517/0.001秒真实重绑，kernel PID/start未变，后续正常Agent重启无复活；累计33日志/283实际秘密编码模式零匹配。按分段证据交付，不冒充无中断完整pass；跨机仍待独立T03-R05。


## 2026-11-25｜T03-R05 R06 固定产物独立双平台复验

固定产品 `e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd`，5个独立新状态3pass/2fail/0blocked，均单次执行。B反向完整历史、C原三槽同号前缀、E反向共享全流程通过；A完整生命周期通过后因测试出口未恢复导致清理验证失败，D第三订阅下载转发通过后过早归档被合法DEPENDENCY_IN_USE拒绝，均保留fail且不重跑。

B三节点按最后归档回执重绑0.069/9.063/18.001s，C0.020/6.443/6.507s，E0.076/0.631/3.523s，均≤90且清理窗口kernel PID/start不变；普通Agent重启无复活。A/B离线到期4.230/4.702s、时钟保守上界5.103/4.931s≤12，恢复删除35.488/37.700s≤90；E中间发送者离线保持下游端口，恢复17.144s收敛。

P01双平台不同前置范围有阳性，但正向完整末段未闭合，R03-L01/完整T03仍未签收。P02原第四Hy2和新Pin第三HTTPS下载位置已到达，原409及HTTPS-reset的唯一事故归因仍未证明。没有产品修复依据时不自动修改产品；最小后续为专用会话补齐A完整末段及D修正后的离线顺序，当前不派发、不进入阶段四。

204/204必要网络预检通过；两机5个状态根全部精确删除，无seed，自有PID/socket清空，原监听PID/start/服务/路由/resolver/OOM保持。记录秘密/私有材料编码扫描及公开交付独立扫描；零匹配仅限记录模式。185个旧文件摘要、T02保护草稿、迁移冻结和前端demo保持。只本地报告提交、不push，交付后停止。见[报告](backend-delivery/T03-R05.md)、[证据](backend-delivery/T03-R05-evidence.json)。


## 2026-11-25｜T03-R06 两项缺失路径补验

固定产品 `e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd`，两个独立新状态，各产品只执行一次：A=pass / D=fail。A保留四协议、多跳/双出口及provider/reset/renew/重加/规则/原task-artifact双端重启/离线到期删除完整历史；同地址/端口/认证材料普通恢复测试出口，并由独立认证回显和原客户端实转发证明后才集中清理。D入口Agent离线原DELETE pending、下游依赖与未撤销存量流保护通过；仅一次预期DEPENDENCY_IN_USE409，普通恢复后原删除cleanup confirmed，原body/key重放后才归档，新Pin端口回收通过。随后Ubuntu终端Unix peer PID相等断言失败（T03-R06-F01），实际peer PID未落盘；既不能定为纯助手错误，也不能确认产品缺陷。原kernel PID/start在失败后快照仍相同，但不替代Unix身份校验。恢复后旧流再次检查、单身份删除、最后引用与最终重绑/普通恢复防复活均not_run，D整例fail，未重跑。

A最后归档请求起点至最终实际三池重绑保守上界为 4.295614秒（原90秒），清理窗口kernel PID/start/Unix peer保持，随后普通Agent恢复无端口复活；D最终三池为 not_run（身份取证中断，未到最终归档）。A离线到期拒绝时钟保守上界 5.756625784 秒≤12；D离线至新Pin回收 24.486572 秒≤90仅为已完成子阶段。必要网络预检 82/82，旧R05 B/C/E成功及A/D失败报告均保持、不重跑或追认。

受影响核心路径不得签收；未改产品或重跑失败分支。用户首版目标收敛为“客户端→国内中转机→境外出口机”的两段加密代理，VLESS/REALITY/Vision优先；连续两段VLESS/REALITY完整流程仍需后续专项验收。本轮只证明相应清理/恢复底座，不证明真实国内环境抗识别或全首版可交付。旧A持续出口故障后的同一持久删除/task恢复收敛仍缺证，授权隔离/撤销/恢复清理不得作为非核心删减；精确race/Origin/迟到receipt沿用R06组件证据。GUI URL、默认TUN、IPv6、三层DNS、指定接口、业务UDP、T07、容量与扩展故障矩阵可后延，完整原v1未签收。

两例已扫描归档并正常stop-runtime，自有PID/socket/监听清空后精确删除远端root，无seed；原监听PID/start/EXE、路由/resolver及OOM保持。Ubuntu A服务列表摘要变化，D初始基线新增packagekit.service且摘要与A最终相等；D结束列表较开始少fwupd/packagekit。服务激活/退出原因未采证，本轮没有启停宿主服务，不声称服务列表完全不变。SSH监听进程命令摘要变化但PID/start/EXE保持，原值留证。准备阶段SSH socket被沙箱禁止，留证并经正常审批后才执行产品。初始cookie/CSRF、实际私钥及记录秘密编码扫描和最终精确交付扫描见证据；零匹配仅限记录模式。205个保护旧文件摘要保持，T02保护草稿/迁移冻结保持。并行I04-P0三个规划文档与本轮独立，未改动/暂存/提交。只本地精确提交、不push、不派聊天/子代理或发消息，不自动扩大回归/修产品/进入开发，交付后停止。见[报告](backend-delivery/T03-R06.md)、[证据](backend-delivery/T03-R06-evidence.json)。

## 2026-11-26｜I04-P1 共享基础与快速准备契约

实现统一HTTP/安全decoder、memory session/CSRF/过期与401世代、live/demo context与真实能力投影、跨模块只读facade、immutable intent/Pin、cursor与有界poll/取消、独立live基础草稿白名单/本地语言、Task来源及编译消费例；旧业务页面live统一不可用，生产入口继续demo。最小后端只增加secure受认证capabilities和既有顶层规则issues schema。实际代码/候选hash/验证/限制见[I04-P1报告](backend-delivery/I04-P1.md)、[证据](backend-delivery/I04-P1-evidence.json)。普通安全Controller+SQLite的真实adapter闭环已通过；完整门禁结果以证据为准。初次本地socket被沙箱拒绝、随后测试子目录未创建的失败保留，不改写为pass。

[正式阶段4交接](backend-delivery/阶段4交接.md)冻结实际import、私有factory统一LiveServices输入、Q1/B09/B10/B11独占与disabled清单。[I04-Q1-spec](backend-delivery/I04-Q1-spec.md)是待实现的安装/keygen/公共认证报告/服务端Pin桥接契约；一条命令快速准备尚未交付。三个P0文档已核对父hash并按最新客户端约束修订纳入：标准HTTPS完整订阅+记录实际版本/模式Mihomo实载转发，不再问GUI平台；保留默认TUN选项，平台覆盖分列。既有v1.19.33明确内核模式不是全平台承诺；双REALITY与国内网络效果待专项。

不修retirement或扩大网络测试，不改T03-R06旧结果；相关D末段/持续故障后原意向恢复仍限制清理签收。保护并行D07及T02三未跟踪目录；精确文件表stage、本地commit及stage4静态双CLI，不push/SSH/子代理/聊天/消息，交付停止。

## 2026-11-27｜I04-Q1-A 本地材料与准备核心

基于固定I04-P1 `08a79bc87154c67a28fee83468ed5e201fef5a18`实现真实setup-plan/get/apply、SQLite幂等/CAS/期限/依赖、规范DNS/Socket完整Pin桥接、节点本地X25519/short-id保管及公共报告outbox、独立mTLS setup-v1协商与旧协议兼容、共享createQuickSetup安全消费；012真实迁移，001–011不改。默认P1能力字节与全局live gate保持；显式v2只声明核心API安装，完整安装/双REALITYjourney仍unavailable。可信分发、一条安装入口和Ubuntu/systemd+Alpine/OpenRC归Q1-B；B09/I04/T04仍待后续。实际检查/失败事实与最终本地commit见[交付](backend-delivery/I04-Q1-A.md)及[证据](backend-delivery/I04-Q1-A-evidence.json)。D07九公开父审文件原hash归档`8e27fdc82fdae9bd6ea95f9e9a0f77f2fdf2e41b`，旧fail不改、私有不提交。未改B10/B11页面及暂存状态，不push/SSH/新会话/子代理/跨会话消息；T02保护和stage3固定产物保持。

## 2026-12-13｜首版快速部署

- **Controller 首装。** 新增 `make quickstart` 和 `quick-controller.py`。管理员提供 HTTPS 证书、域名和 Canary，首次通过可信 HTTPS 初始化账号，随后可前台运行。显式私有 CA 与默认 CA 选择路径均通过首次初始化及重启后登录。早期一次初始化返回通用错误，原因未确认，最终包复验通过。[快速部署指南](deployment/QUICKSTART.md)
- **子机在线安装。** 页面在计划获认可后生成绑定节点、计划和入网凭据的单次领取码，有效期最长五分钟。子机执行复制的命令，经可信 HTTPS 领取材料，检查摘要并使用既有签名安装器安装、启用服务和入网。管理员随后在控制台检查并应用报告。测试覆盖并发领取、过期、重放及凭据变更。
- **线路和订阅。** 页面提供单节点直连与双节点组合入口。已应用的节点在安装计划到期后仍可用于建线路，条件是准备内容一致、修订推进可以由发布记录解释，并有当前未过期的节点观测。回归覆盖连续发布、过期后重新观测、实际节点变更和过期首次上报或应用。订阅页面支持下载与 HTTPS 链接返回相同内容的完整 Mihomo YAML。
- **独立验收。** 最终二进制在干净的隔离 Ubuntu/systemd 中从真实浏览器复制命令并安装子机，服务启动并入网，重放得到 404。控制台在同一出口先后发布直连和两跳组合，两路的匿名 HTTPS 响应均与浏览器下载逐字节一致。Mihomo v1.19.33 的两路 TCP 转发均通过，停对应出口或组合入口后转发中断，恢复服务后重新转发。默认 TUN 配置通过语法检查，实际转发使用隔离回环与显式代理。公网跨机、Alpine 在线安装与实际 TUN 转发待验。

最终归档为本机的 `bin/meshstrata-quickstart-linux-amd64.tar.gz`，SHA-256 为 `b1b1a9d2682dc8274889621b682f1c0e22b990b3d1cd76854f22fe809377f1c2`。包内 Controller 与验收二进制均为 `395fa1142480b65c5e64ebdab28dfb4ee68058d28aa0d9ef662be69e9584aca3`。脱敏原始验收结果 SHA-256 为 `4cc0ee15bfb167459235b632d4da7f03e1e9a77d07ec817f500e0fdb8d4abaf0`，本机留档路径为 `.local/b16platform/qk-final/journey/result.json`。

本批按用户指定分工执行。主会话负责范围、派发、协调及验收判断，GPT-6.2 Sol Medium 会话负责开发、构建和独立验收。后续顺序见[剩余开发流程](Meshstrata_剩余开发流程_v1.0.md#2026-12-13-首版快速部署已交付)。

## 2026-12-14｜下个版本需求草案

登记了公网跨机验收、原订阅采用新版线路、订阅下载时间与平台补验的候选范围及完成条件。后续执行顺序、分工与验收门槛见[下个版本执行计划](Meshstrata_剩余开发流程_v1.0.md#2026-12-14-下个版本执行计划)。

用户确认下个版本沿用当前代理协议。客户端继续通过订阅链接更新配置，本机 Mihomo 配对及控制台联动移出下个版本范围。网站域名、DNS、网站证书及反向代理和外部访问配置由部署方管理。

用户确认下个版本加入按节点、订阅和线路查看估算用量，用于比较谁用得多。节点按网卡累计收发差值，订阅和线路复用入口活跃连接采样并按各自维度汇总。规划记录了两跳去重、短连接漏计、离线缺口及重启保留的验收条件。

两台授权测试机六个候选 TCP 端口双向回显通过。本轮用 Controller 公网 IPv4 直出地址验收在线安装、线路发布和实际订阅转发。开发草案中面向网站反代的快速部署参数和部署说明已撤回。[Controller 的端口和协议](deployment/QUICKSTART.md#首装-controller)

跨机基线用首版归档中的 Controller 通过正式 CLI 在 Ubuntu 私有目录完成管理员初始化和登录。Alpine 用临时私有 CA 校验同一公网 IP 的 HTTPS 证书，`/readyz` 返回 200。首次完整归档传输超过 120 秒超时，复测单独传送并校验 Controller 和部署脚本摘要，已清理远端临时状态。跨机实测只覆盖管理 HTTPS。

正式订阅详情加入只读版本提示，按订阅条目显示更新的已发布线路版本。前端类型检查和基础检查通过。本地固定 Mihomo 的 SS2022/TCP 三跳测试通过，同一入口节点的两个独立入口并行转发，其中一个到期清理后另一个继续转发。还需专项验证 VLESS/REALITY、候选发布与失败补偿，以及沿用原 URL 切换。[订阅升级验收条件](Meshstrata_剩余开发流程_v1.0.md#开发顺序与交付条件)

## 2026-12-14｜原订阅链接采用新版线路

订阅详情支持显式采用一条线路的最新已发布版本。迁移 016 保留旧订阅和入口，将候选建为独立物理入口。节点确认后在同一事务切换下载修订并登记旧入口清理。并发下载只在已识别的采用切换期间有界重读。SQLite 和 Go 回归覆盖旧库迁移、候选失败、未建任务超时、并发下载及原 URL 的旧、新配置切换。[接口契约](../controller/api/CONTRACT.md#在原订阅中采用新版线路)

固定开发候选在本地隔离的两个 VLESS + REALITY 节点上通过 16 项 API 与转发检查。入口 Agent 断开时旧配置与两份订阅的真实转发保持可用。Controller 重启和同键重放后确认同一候选，原 URL 返回新版配置，旧入口凭据被拒，共享线路的另一订阅继续转发。另验了另一订阅撤销和独立订阅到期。随后用同一 Controller 二进制通过 19 项真实 Chromium 与转发检查，覆盖页面确认采用、待确认时复制和下载旧配置，以及确认后同一 URL 返回新版。浏览器轮自有进程已停止，14 份日志对 99 个记录模式无匹配。Controller SHA-256 为 `42ce6f2d3ec605a8640458bc34f518c5f5685cad39910c541f50d57cf51c6b6b`。公网和正式安装包另需验收。[实测脚本](../scripts/integration/routeadoption/local.py)

## 2026-12-14｜历史估算用量

Agent 每分钟计算网卡与入口的字节增量，由现有节点 mTLS 接口提交聚合值。Controller 按认证节点和分钟去重，按已确认入口汇总订阅和线路，跳过采用切换所在窗口。活动页可查看最近 1 小时或 24 小时的节点、订阅和线路用量，按合计排序并显示采样缺口。迁移 017 保存分钟数据，查询、计数器重置与回退、重复上报及缺少来源均有定点回归。受影响的 Controller 控制、Agent 和 Agent Runtime 回归通过。[接口契约](../controller/api/CONTRACT.md#历史估算用量)

首次双节点长连接实测已入库，但查询因一处未展开的 SQL 参数返回 503。修复并补上订阅和线路查询回归后，在已有样本上复核生成 SQL；一次新状态验收在线路发布处返回 `RELEASE_FAILED`，随后用同一候选另起隔离状态复跑。最终 13 项检查通过，两份订阅各有双向用量，线路的两个方向分别等于两份订阅之和，两台节点均记录网卡流量。所有自有进程已停止，9 份日志对 63 个记录模式无匹配。Controller SHA-256 为 `09e92b04eeb8fc96e2c5d11515fd9207b46dbad83e81bd19b5d917196f14ec52`，Agent 为 `94d9b77c5bff22be2e741fae1597309243aa89c87dc8eeb80125db48f77b8dc2`。实测使用固定 Mihomo 的显式代理，正式发行介质和公网安装仍待验证。[实测脚本](../scripts/integration/traffichistory/local.py)

## 2026-12-15　rc.2 快速部署候选

用同一份工作区源码快照构建 Linux amd64 Controller、Agent 和安装器，保留 Mihomo v1.19.33。节点包使用本次验收专用 Ed25519 密钥签名，外层 Controller 固定节点归档、公钥和安装器摘要。独立解包复核两层校验值和节点签名，修改节点清单后安装器按预期拒绝。Controller 与安装器组件测试通过。[候选构建入口](../scripts/release/package-quickstart.py) · [部署指南](deployment/QUICKSTART.md)

归档 `meshstrata-quickstart-v0.1.0-rc.2-linux-amd64.tar.gz` 的 SHA-256 为 `b20a89e7618d518a9638e29863c0e2fcdda3eb6ae23190aa6e583e79e709ec56`。外层 Controller 为 `566c406264f74ee670131b59ff95310307b8c7b4c905d40f65175f6764d81f6f`，节点包内 Agent 为 `f9011afb1bc4719a29b5a283e101b7ff1dc4d698f21f106989ef5973831463b7`。用这两份解包二进制复跑两跳 VLESS 和历史用量，13 项通过。两份订阅都有实际双向用量，共用线路两方向的统计分别等于两份订阅之和。[用量对账入口](../scripts/integration/traffichistory/local.py)

在两台授权测试机上，用最终归档初始化 Ubuntu Controller。Alpine 通过 Controller 公网 IPv4 及带 IP SAN 的测试证书访问管理页面、登录并读到授权节点列表。测试 Controller 已停止，临时远端目录已删除，验收端口已释放。

最终包的安装接口已独立验过一次性签发和领取、签名引导命令的摘要、重复领取返回 404，以及节点归档替换后拒绝签发。用同一份归档在本地隔离 Ubuntu/systemd 完成真实浏览器复制命令、安装并启用服务、应用报告入网、重放拦截、直连和两跳共用出口、HTTPS 订阅与真实 VLESS TCP 转发。两条线路的匿名 HTTPS 内容与浏览器文件一致；停止对应节点会中断转发，重启恢复。共 12 项运行检查及 8 项浏览器检查，验收结果 SHA-256 为 `5540e4b6012f5d365f143a8722910249e3533631096f6af5b8533d23db14d760`。

公网跑通了 Alpine Agent 的 mTLS 入网和单跳线路发布。首轮 Ubuntu/systemd 一键安装领取、校验并落盘后返回 `SETUP_UNAVAILABLE`，排查确认临时隔离根的 `0700` 权限阻止了专用账号读取配置。在全新隔离根改用 `0755`，宿主根前后均为 `0755`。复测已启动服务、接受安装报告，Ubuntu 和 Alpine 均达 `ready`。订阅端探针需要 Canary 原样回显随机字节，而最初使用了 HTTP 响应夹具，订阅同步因此验证失败。已修正验收夹具，并在仓库部署指南补充 TCP 回显要求。

修正夹具后的公网复验用同一份归档通过。Controller 与隔离 systemd 入口位于 Ubuntu 测试机，出口位于另一台 Alpine 测试机。最终包经历公网 IPv4 HTTPS 首装登录、一键安装请求和校验、节点 mTLS、安装报告应用、一次性领取码重放返回 404、单跳及双跳发布、两份匿名订阅下载，以及 Mihomo 实际 TCP 回显。单跳停止出口、双跳停止 Ubuntu 入口均中断转发，重启各自服务后恢复。所有本轮公网测试进程、临时安装根及 cgroup 已清理。`rc.2` 仍是本地签名候选，GitHub Release 尚未发布。公网复验使用正式在线安装接口，本地验收覆盖真实浏览器复制命令。Alpine 侧此次以包内 Agent 入网，OpenRC 安装与客户端 TUN/DNS 另行验证。
