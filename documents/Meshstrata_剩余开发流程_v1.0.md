# Meshstrata 完整 v1 剩余开发流程

基线：2026-11-12（Asia/Shanghai）。产品依据为[产品设计](Meshstrata_产品设计_v1.0.md)、[交互设计](Meshstrata_前端交互设计_v1.0.md)、[开发日志](Meshstrata_开发日志.md)及[前端集成验收](frontend-delivery/集成验收.md)。公共协议见[代码旁契约](../controller/api/CONTRACT.md)、[OpenAPI](../controller/api/openapi.json)与[控制消息 Schema](../controller/api/control.schema.json)。本任务书覆盖完整 v1，不把离线原型或计划支持记为已交付。

## 2026-12-14 下个版本执行计划

以 `v0.1.0-rc.1`（`f190a2b`）为基线。Linux amd64 快速部署包已在隔离 Ubuntu 验证安装入网、直连和双跳共用出口、Mihomo 下载和真实 TCP 转发。归档 SHA-256 已复核，Git 标签已推送。引用会话最后记录的交付状态是 GitHub Release 页面和附件待发布。[首版交付记录](Meshstrata_开发日志.md#2026-12-13首版快速部署) · [Git 标签](https://github.com/nicccce/meshstrata/tree/v0.1.0-rc.1)

| 优先级 | 需求 | 验收条件 |
| --- | --- | --- |
| P0 | 独立公网主机验收 | 使用同一发行候选，通过 Controller 的公网 IPv4 直接完成管理登录、子机复制命令入网、单节点直连和一台中转机的组合连接。两条线路可共用一个出口。客户端通过原始订阅链接加载配置并完成真实 TCP 转发，结果能区分网络不可达和发布失败。 |
| P0 | 原订阅采用新版线路 | 订阅详情显示已发布的新版本并由管理员显式采用。旧版本在有效期和权限内继续服务，候选待确认或失败时原 URL 继续返回旧配置。新入口确认后，原 URL 刷新取得新配置，并用新配置实际转发。 |
| P1，已确认 | 节点、订阅和线路的估算用量 | 在相同时间范围内展示各维度的收发或上下行及合计，可按合计排序。定时持久化采样增量，标注估算、统计范围及采集缺口。覆盖共用线路的两个订阅、两跳只在入口计一次、重复采样、节点离线和重启后计数器重置。 |
| P1，待确认 | 订阅下载时间 | 在订阅详情显示通过订阅链接首次和最近成功返回完整配置的服务端时间，从未下载时显示「未下载」。失败、过期和撤销请求不更新记录。记录限于时间和订阅 ID，避免保存 URL、令牌和来源 IP。该记录表示服务端下载活动，客户端导入及生效仍需另行确认。 |
| P1，按使用平台选择 | Alpine 在线安装或客户端 TUN | Alpine 侧验证复制命令、OpenRC 服务重启和订阅转发。TUN 侧用实际目标客户端加载发行包生成的配置，验证 TCP 转发与 DNS。平台和测试环境待确认。 |

用户已确认下个版本的范围取舍。

- **网站部署边界**网站域名、DNS、网站证书签发和续期、反向代理及外部访问配置由部署方管理。项目交付 Controller 接口并验证产品功能。本轮用测试机 IPv4 直接访问管理、订阅和安装包 HTTPS 接口，节点入网和控制使用独立端口。[端口和协议](deployment/QUICKSTART.md#首装-controller)
- **协议**沿用当前快速部署路径的 VLESS + REALITY/Vision TCP。下个版本不增加协议，Trojan 等留待后续讨论。
- **客户端**保留复制订阅链接和下载配置。用户在自己的 Mihomo 中导入、刷新，不开发本机配对、从控制台应用配置或强制重连。

### 开发顺序与交付条件

| 批次 | 执行与依赖 | 可以签收时 |
| --- | --- | --- |
| 1　公网部署与验收准备 | 复用已通过跨机烟测的 Controller 公网 IPv4 直出路径。管理网页、订阅和在线安装使用同一 HTTPS 地址，Agent 控制通道使用单独的 mTLS 端口。先验证现有归档的基础路径，再用最终归档复跑。 | 部署脚本经公网 IP 初始化，管理员用真实浏览器登录，子机从同一地址领取并安装。独立机器上的直连和两跳访问实际目标，记录每段可达性，以及停止、恢复自有节点进程时的转发结果。 |
| 2　原订阅线路升级 | 订阅详情先显示现用与最新已发布的固定版本。采用请求携带完整版本 Pin、订阅预期修订和幂等键。Controller 用独立候选入口完成部署并记录状态，确认后在一个事务切换下载所用修订并登记旧入口清理。保留原订阅 ID、下载授权、规则和分组。 | 同一个 URL 在待确认和发布失败时返回原 YAML，成功后返回新的完整 YAML。复验失败仅清理候选，重试与重启能继续，撤销和到期仍即时失效，共用出口的其他订阅能继续转发。 |
| 3　估算用量 | Agent 按 60 秒采样，Controller 持久化分钟增量，活动页按相同时间范围查询和排序。016 用于订阅线路采用，017 用于估算用量，后续真实迁移从 018 连续分配。 | 三个视图对相同时间范围返回收发或上下行及合计。跨页排序按全量范围，重复、重置、短连接漏计和采不到的数据按已约定口径显示。 |
| 4　候选包与发布 | 主会话审查接口、迁移及接线，串行构建一份包含已确认范围的 Linux amd64 归档。独立验收按归档的 SHA-256 和内含组件摘要复跑。拟使用 `v0.1.0-rc.2`，发布前校对远端标签和 Release 权限。 | 归档、校验文件和部署说明可下载，端到端记录明确实测平台、主机拓扑、未覆盖项和分类后的失败原因。 |

当前由主会话负责架构、接口及发布判断。已有三个 `GPT-6.1 Terra High` 子代理参与部署、订阅与独立验收。两台已授权测试机已通过 SSH 预检，并在六个候选 TCP 端口通过双向回显。RC.1 已用公网 IPv4 和私有 CA 完成跨机管理 HTTPS 烟测。公网候选以真实主机上的完整入网和转发闭环签收。Alpine 在线安装和真实客户端 TUN/DNS 按实际使用平台单独排期。订阅下载时间保留为待确认项。

原链接采用已通过真实浏览器和本地双节点验收。`rc.2` 本地签名归档已纳入新 Agent，包内组件通过双节点、两份订阅及共享线路的真实用量对账。最终包已通过本地浏览器一键安装与转发验收。公网 IPv4 管理登录、隔离 Ubuntu/systemd 一键安装、Ubuntu 与 Alpine 入网、匿名订阅以及单跳和双跳实际 TCP 转发均已通过。候选归档与校验文件已生成，GitHub Release 尚未发布。[候选构建和验收记录](Meshstrata_开发日志.md#2026-12-15rc2-快速部署候选)

现有通用订阅编辑会提前撤销旧入口，入口表也只保存一个活动 Listener。首期每次显式采用一条线路的新版本，保留其余线路与配置。节点配置要求同一节点的监听使用不同入口 ID，因此候选使用独立物理入口，切换时随订阅修订将分组选择映射到新入口。候选拿到节点确认后才成为下载所用入口，旧入口在同一事务登记清理。下载继续按已确认修订校验入口、到期和撤销，候选超时、被撤销或被新修订取代后拒绝迟到确认。[节点配置约束](../internal/control/bundle_v2.go#L445) · [当前入口约束](../controller/internal/storage/migrations/010_b08.sql#L19)

### 估算用量的统计口径

| 维度 | 数据来源与汇总方式 |
| --- | --- |
| 节点 | 取节点网卡的累计收发字节差值，按所选网卡展示节点流量。该口径包含节点上其他程序的流量，不能与订阅或线路合计相加。 |
| 订阅 | 在客户端直接连接的入口定时采样 Mihomo 活跃连接，按独立入口身份归属，累计该订阅各线路的上传和下载字节增量。 |
| 线路 | 将上述入口采样按线路汇总跨订阅的用量。同一份样本用于订阅和线路两种视图，两跳线路不叠加中转与出口的字节。 |

首轮按 60 秒采样、页面默认过去 24 小时估算吞吐和存储开销，参数在真实连接数和目标设备负载下复核后再定。节点按网卡及计数器来源维护基线，订阅按入口身份和代次在 Agent 本地对每条活跃连接求增量，避免直接对活跃连接快照总额求差。Controller 只接收聚合增量与覆盖状态，持久化按样本标识去重，再按相同时间范围汇总和排序。活跃连接采样可能漏掉两次采样之间完成的短连接，也可能漏掉最后一次采样后才传输的字节。页面明确标为估算，离线或采样失败显示覆盖缺口。重启后保留已累计用量，计数器重置后重建基线。用于比较用量，不用于计费或流量限制。

### 下个候选之后

1. 先按实际部署反馈补平台验收。Alpine 复验在线安装、OpenRC 重启和真实订阅转发。TUN 在目标客户端上验 TCP 和 DNS。拿到独立 IPinfo 凭据时并行补真实 provider 验收。
2. 继续 B17/B18。先完成 Controller 原位升级的可恢复维护事务，验证提交前中断、提交后保留新写入及撤销记录，再扩到 Alpine、双角色和可选服务。
3. B12 反向隧道先验证受管 frp 的授权、掉线重连与撤销回收。B14 与 B15 的测量、推荐和出口检查可并行设计。客户端配对待实际需求明确后排期。完整 v1 按产品设计第 4 节逐项登记产品验收证据。下文历史任务表中与网站部署有关的条目按本节所列的职责边界处理。

## 2026-12-13 首版快速部署已交付

Linux amd64 快速部署包已完成 HTTPS 首装、子机复制命令安装入网、单节点直连与双节点组合连接。子机执行一次命令即可安装并连接 Controller，管理员在控制台检查并应用报告。直连和组合线路可以共用一个出口，两者均可下载完整 Mihomo YAML 和复制 HTTPS 订阅链接。Controller 快速部署入口在前台运行，子机安装器启用系统服务。[部署指南](deployment/QUICKSTART.md) · [实现和验收记录](Meshstrata_开发日志.md#2026-12-13首版快速部署)

本版在隔离 Ubuntu/systemd 中验证在线安装、线路发布和实际 TCP 转发。固定版本 Mihomo 使用显式代理，默认 TUN 配置只通过语法检查。快速部署源码和构建入口纳入 Git，本机归档保存在 Git 忽略的 `bin/`。

| 顺序 | 剩余工作 | 当批验收条件 |
| --- | --- | --- |
| 1 | 独立主机与公网部署 | 在独立 Controller、入口、出口与客户端上复验命令入网、单跳/双跳转发及同出口复用。记录每段可达性和故障恢复，分别标记网络阻塞与产品失败。 |
| 2 | Alpine 在线安装及客户端验证 | 用同一候选复验 Alpine/OpenRC 在线安装、服务重启及订阅转发。另以真实客户端验证 TUN 转发和 DNS，按平台记录实测范围。 |
| 3 | 扩展部署和完整 v1 | Controller 原位升级继续沿用下文的维护事务及恢复验收。反向出口、测量推荐等按完整 v1 差距分批交付。 |

快速部署批次由主会话负责范围、依赖、派发与验收判断。代码、构建和独立验收由 GPT-6.2 Sol Medium 或同档模型负责。每批先约定用户可执行的验收路径及产物摘要，开发通过针对性检查后交给独立验收。资源有限的开发机串行执行完整构建和原生转发验收，返修后先复验受影响路径，再用最终包跑一次完整流程。以下阶段任务书保留完整 v1 的历史批次约束。

## 2026-12-05 B13 元数据与自动定位迁移登记

本批实际连续安装 `013_b13_node_metadata.sql`：复用002的国家/城市/manual_location列，仅补缺失的关系化标签、监管标签和独立显示元数据CAS修订号，避免推进运行时revision导致ready失效。以下原013–022槽位表是未安装的历史计划，不是占位迁移；本批自动定位再连续安装 `014_b13_location.sql`，保存独立IPinfo设置、按IP缓存及节点查询状态；12月8日的日志设置使用 `015_b16_log_policy.sql` 保存管理策略启用状态、debug 截止和幂等回执。后续真实持久变更从016连续分配。交付见 `backend-delivery/B13-manual-location.md` 和 `backend-delivery/B13-automatic-location.md`；真实IPinfo凭据联调和Cloudflare自动证书仍待验证/交付。

## 2026-12-05 完整 v1 差距（按 71684ec 核对）

本地 Linux amd64 候选已经能从节点接入走到线路发布、复制 HTTPS 订阅、Mihomo 加载转发及撤销。新版签名介质另已在 Ubuntu/systemd 和 Alpine/OpenRC 的隔离实例中验证同机双角色干净首装和真实节点 ready。业务闭环和新版首装各有自己的候选及证据。[浏览器到客户端](../scripts/integration/i04journey/FINAL.md) · [Ubuntu 首装](../scripts/integration/coremedia/BOTH-INSTALL.md) · [Alpine 首装](../scripts/integration/coremedia/ALPINE-BOTH-INSTALL.md)

| 完整设计的剩余工作 | 当前边界与交付条件 |
| --- | --- |
| B12 反向隧道出口 | 当前核心旅程用可直达节点。反向节点、受管 frp 服务、逐节点授权、掉线重连、撤销与资源回收还需接入并实测。 |
| B13 位置与证书 | 本批已接通手工国家/地区、城市、监管标签及自定义标签的正式页面与独立CAS持久化；IPinfo设置、按地址缓存/失效、自动触发、批量补全及手工覆盖优先级已用本地受控provider和真实双语页面验证；独立真实IPinfo凭据联调待验。已有证书文件导入路径；Cloudflare DNS-01 的自动申请、续证及失败反馈待交付。 |
| B14 测量与路径推荐 | 已能保存固定路径。设计中的按需 TCP/UDP RTT、浏览器 HTTPS 参考测量、带时间的缓存和依据样本推荐候选仍需开发。 |
| B15 出口检查与本地客户端 | 已有受控转发和 DNS 验收。管理员仍需能在页面对指定目标分别检查连通性、出口 IP 和 DNS，并显式配对本机 Mihomo、应用配置和重连。 |
| B16 用量与运维可见性 | 已从正式页面向真实 Agent 按需查询 CPU、内存、状态盘及网卡速率。Activity 已能按上限读取指定节点的 Agent 日志。订阅详情已能查询各入口当前活跃连接及其传输字节，正式页面已验共享线路独立归属、关闭归零及离线时的部分覆盖。Settings 的日志策略与限时 debug 已通过真实组合验收。签名开发介质已在 Ubuntu 和 Alpine 首装，页面保存的策略在两平台均获 Agent 确认。 |
| B17/B18 完整维护 | 已验离线安装、按版本冷备与空目标恢复，以及指定独立 Node 版本的升级回退。Controller、整套 both 和可选反向服务的升级、回退、故障恢复覆盖仍有缺口。[升级范围](deployment/CORE-UPGRADE.md) |
| 完整设计签收 | 当前候选的独立主机与公网/NAT、客户端系统 TUN/IPv6/DNS、按设计开放的业务 UDP、指定网卡出口等仍须分别核验。最终按产品设计第 4 节逐项签收，保留历史失败和各候选的覆盖边界。[设计验收条目](Meshstrata_产品设计_v1.0.md#4-首版验收标准) · [核心范围及后移项](backend-delivery/v1-core范围建议.md) |

手工位置源码已交付于 `a1f25c4`，真实中英文页面已验证保存、刷新、重开和并发冲突。2026-12-10 的 schema 15 开发介质已包含 B13 代码。[手工位置验收](backend-delivery/B13-manual-location.md)

### 2026-12-07 当前集成批次

- **B13 自动定位。** Settings 配置、单节点更新、缓存与改址失效、本页批量补全及并发手工覆盖已用正式页面和受控 TLS 服务验收。真实 IPinfo 联调待取得独立测试凭据和可用于查询的公网 IP。[自动定位交付记录](backend-delivery/B13-automatic-location.md)
- **B16 按需资源。** Agent 本地按需采样已交付于 `6c14f5f`，CPU、内存、磁盘和网卡速率已有真实 Linux 读数和取消检查。[采样契约与实测](../agent/RESOURCE-SAMPLING.md)
- **节点详情已通过组合验收。** 正式页面 `88873ba` 与控制通道 `84006e5` 在本机隔离实例完成一次真实查询。点击前后各观察至少 3.5 秒，Agent 均无资源采样。超时、断线、旧 Agent 和取消由控制通道实测覆盖，部分读数及切换节点的迟到响应另有前端契约测试。[浏览器组合验收](../scripts/integration/b16resources/README.md)
- **Activity 节点日志已通过组合验收。** 管理员选择节点并点击读取，最多 200 行、64 KiB。正式浏览器显示的两条记录与真实 Agent 文件逐条核对，读取前后各 3.5 秒均无自动拉取。[日志组合验收](../scripts/integration/b16logs/README.md)
- **构建与验收交接。** 前后端先约定请求、返回和上限，随后并行接线。主协调将两份二进制与内嵌页面清单的摘要一次交给验收方。复跑优先使用同批产物，只重编发生变化的部分；签名介质与平台安装另按发布批次验收。

### 2026-12-08 订阅用量开发与验收

在锁定的 Mihomo v1.19.33 上，以两个独立入口、共同中继和出口运行 SS2022/TCP。两个入口同时有活跃连接时，A 上传和下载各 65,536 B，B 各 32,768 B。关闭 A 后只剩 B，全部关闭后入口快照为空。两个订阅和线路的数据库关联由夹具模拟。本轮数据仅支持展示**当前活跃连接数和这些连接已传输的字节**。已核对五阶段记录及结果摘要；私有交接为 `.local/b16-usage-scope.md`，精简结果 SHA-256 为 `96079482aabaae6ba41f69c1ed6b7c74bd87731bc82ca327ea603582bc6d04a3`。

| 并行任务 | 交付与验收条件 |
| --- | --- |
| Agent 与 Controller | 管理员显式调用 `POST /api/v1/subscriptions/{subscription_id}/usage/query`。Controller 从当前订阅修订解析入口，按节点合并查询；Agent 用当前受管实例、有效配置以及条目身份代际核对归属，在本地汇总。只回传条目汇总。中继和出口均不参与加总。 |
| 订阅详情 Usage | 点击 Query Usage 后发起一次请求，展示采样时间、覆盖条目、当前活跃连接数与上下行字节。历史指标显示不可用。完整空快照显示 0，离线、旧 Agent 或绑定无法确认时说明缺失原因。切换订阅或离页时取消等待，丢弃迟到响应。 |
| 独立组合验收 | 复用真实管理员登录和受管 Agent，通过正常入口建立同线路的两份订阅。用正式页面查询，对照入口读数，覆盖 A/B 同时活跃、关闭一方、全部关闭及离线。检查打开页面和查询后的空闲窗口都没有自动采样。验收复用开发交接的两角色二进制与前端清单。 |

本批产品接线与独立验收已完成。两份实际订阅共用一条双节点线路，两个活跃会话各自归属正确。八次显式页面查询对应八个 POST，覆盖 16 个空闲窗口，窗口内 Agent 读取内核连接表的次数为零。已核对两个角色的二进制及内嵌前端的 146 份文件。验收对象为未签名开发候选。[真实页面验收与复跑](../scripts/integration/b16usage/RESULT.md)

请求只指定本次查询标识，不接受调用方传入的节点或 listener。响应带回查询标识、订阅 ID、订阅修订、采样时间与覆盖状态；计数和字节采用十进制字符串。仅在全部相关入口可确认时提供完整合计，部分覆盖保留逐条结果。已关闭连接的历史总量、累计建立次数均无可靠来源。

### 2026-12-09 Settings 日志策略与限时 debug

正式 Settings → Logs 页面已通过真实 Controller 和 Agent 的组合验收。管理员保存基础级别、单文件上限、文件数、保留时间和总量后，已核对组件确认及实际文件轮转。独立用例还验证了非法输入、并发修订冲突、关页断线期间的本机到期、进程重启保留原截止时间及离线保存后重连生效。验收对象为未签名开发候选。[实测与复跑](../scripts/integration/b16logpolicy/README.md)

修复了组件首次观察到临时 debug 已到期、随后系统时间回拨并重启时可能重新启用 debug 的问题。日志级别判断和状态报告都会记录到期消费状态。回归覆盖同一 boot 的重启与持久化失败后的重试。

### 2026-12-09 冷备恢复与下一份安装候选

恢复工具已支持数据库版本 12 和 15 的独立发布包。版本 15 备份保留 Controller 与 Agent 已接受的日志策略修订、原 debug 截止及到期标记。组件测试覆盖空目标恢复、过期后重启和有效租约保留原截止；版本 12 的原签名包已通过公开备份和恢复入口。[恢复交付与测试范围](backend-delivery/B16-schema15-recovery.md)

版本 15 本地开发签名包已通过正常 CLI 的两类冷备与空目标恢复。单 Agent 离线启动后仍报告修订 3、debug 已到期、实际级别 info。组合恢复后原节点身份重连，日志限额保持，旧管理会话失效；重放原 debug 请求并再次重启，截止时间保持原值。新工具也成功恢复了原版本 12 工具创建的归档。首次运行耗时 24.42 秒；发布方随后更新了 Recovery，协调方核对最终签名索引并用同一停机源完整复跑，25.22 秒通过。[首次独立验收](../scripts/integration/b16restore/RESULT.md) · [最终工具摘要与复跑结果](../scripts/integration/b16restore/final-evidence.json)

### 2026-12-10 双平台首装与升级预检

签名开发介质 `b16-schema15-install-dev1` 已在 Ubuntu 24.04.3/systemd 和 Alpine 3.22.2/OpenRC 的本地隔离环境完成 Controller 与 Agent 首装。两端均通过正式页面入网、达到 ready，并在服务重启后确认日志策略修订 2 和 warn 级别。两平台均以当前介质完成双角色冷备和空目标恢复，Alpine 使用无 OpenSSL 的验证入口。[平台验收与复跑](../scripts/integration/b16platform/README.md)

### 2026-12-12 单 Controller 升级预检与离线迁移演练

[只读预检](../scripts/release/controller-upgrade-preflight/README.md)已完成 14 项回归。[独立验收](../scripts/integration/controllerupgrade/README.md)覆盖固定介质组合、未知安装、错误版本及 Ubuntu 和 Alpine 的双角色拒绝等 6 个场景，320 项文件记录前后一致。

[Ubuntu 单角色验收](../scripts/integration/controllerupgrade/single/README.md)使用正式旧介质安装 Controller。运行中 HTTPS 就绪，进程归属和程序摘要匹配，存在未清空的 WAL 时预检将数据库版本报告为未知。正常停机后，离线预检确认迁移记录连续到 12，38 项文件记录前后一致。两次均按预期阻断升级。Alpine 的单角色运行中预检尚待验收。

[离线迁移演练](../scripts/release/controller-upgrade-rehearsal/README.md)已通过 7 项回归。原版 Recovery 从真实旧归档恢复版本 12 数据库后，只在私有副本执行目标签名介质的 013–015 迁移。独立核对 108 张原表的数据一致，原还原库的内容摘要不变。

### 2026-12-13 单 Controller 维护窗口与真实新版副本启动

[Ubuntu 原生维护验收](../scripts/integration/controllerupgrade/maintenance/README.md)已覆盖安装锁冲突、正常停机、阻止原服务重启、异常清理、旧版加密冷备、错误密钥拒绝和空目标恢复。新版 Controller 在独立还原库上实际完成 12→15 迁移，保留实例身份及设置，拒绝原管理会话，原管理员可以重新登录。旧服务恢复后仍能使用原会话且拒绝副本会话。原安装停机复核仍为版本 12。

首轮直接冷备发现旧版工具在源目录创建 WAL 和 SHM，严格比对拦截了该结果。第二轮在持有原状态锁时对完整停机副本执行冻结工具，成功通过。另已修正 [Recovery 源码](../controller/internal/backup/database.go)，16 项 Go 测试含旧签名包的公共入口均通过，维护脚本 9 项测试通过。未重签旧介质。新发布包需要纳入该修复并按实际暂存空间重新验收。

恢复 Controller 原位升级批次时，先实现可持久恢复的维护状态、服务切换前的事务记录和提交前中断恢复，验证重启或强杀后仍能保持写入隔离。新版开放写入后的修复必须保留新增状态及撤销记录。Alpine 单角色、双角色及真实网络写入隔离仍待验收。当前原位升级状态为未开放。

## 执行与停止规则

1. 主协调会话只拆分、派发、审核。每批派发后停止，用户说“继续”再安排下一步；开发会话只完成自己的 Bxx，不自动启动后续阶段，不向其他会话发送消息。登记实际会话 ID，无法可靠获取写“待补”，不得推测。B00/I00/I02-P均为各自准备批次的唯一写入会话，当前 checkout/分支，不建 worktree、不启其他会话或子代理。
2. 后续同目录最多三个开发会话并行。每项独占下表目录，公共文件只由当批独立集成会话修改。原工作区集成、sqlc生成、依赖/构建、Git index/提交/推送仅由集成串行执行；业务会话不执行Git写操作。阶段1业务会话按[阶段1交接](backend-delivery/阶段1交接.md)，阶段2业务会话按[阶段2交接](backend-delivery/阶段2交接.md)在自己的.local/backend-check/Bxx临时副本应用本模块提案并检查，后端flock限制并发；前端沿用现有flock。不得复制其他正在编辑的模块、真实密钥/数据库或node_modules。
3. 每阶段开发交付后，新开独立集成会话审代码、串行接线、运行检查、提交推送；随后再新开对应 Txx 多机功能/故障测试会话。阶段1–6采用隔离测试部署脚本，7验正式安装器。B00和I00按各次授权独占Git并完成各自提交推送。
4. 测试服务器地址/凭据只能从忽略的 `.local/test-servers.md` 读取；不提交文件、不把凭据/命令中的secret复制到文档。用户已授权后续测试会话远程安装测试；B00不远程部署。现有确认环境为一台Ubuntu24.04 x86_64约4GiB/systemd、一台Alpine3.23 x86_64约435MiB/OpenRC。开发机约1.7GiB且有既有Mihomo，所有测试独立实例，不修改原服务、配置、端口或通用进程。
5. 小内存机串行安装/构建/协议测试；服务器只运行预编译产物，不安装Node/Go。客户端先以Linux固定版本Mihomo完成自动验收，再记录其他平台边界。B03锁定版本，不能把开发机已有Mihomo直接当作平台实例。

## 公共文件与数据库冻结

| 范围 | B00后负责人 | 修改方式 |
| --- | --- | --- |
| `internal/domain/*`、`internal/control/**`、`internal/platform/service.go`、`internal/{secretstore,adminauth}/*` | 每批独立集成会话 | 模块提出具体字段/接口变更及兼容性，集成审后统一落地；禁止并行改定义 |
| `controller/api/*`、`controller/web/FRONTEND_CONTRACT.md`、`src/data/{contracts,live,demo}.ts`、旧`src/api.ts` | 集成 | 模块可新增其私有API DTO/adapter，不能自行切换全局模式/删除demo |
| `controller/internal/controller/{app,http}.go`、`agent/internal/agent/app.go`、`internal/config/*`、各cmd入口 | 集成 | 各模块交付构造函数/Handler/接口及接线提案，由集成串行注册；先安装安全中间件再开放写路由 |
| `controller/internal/storage/{storage,database}.go`、`queries.sql`、`migrations/*`、`dbgen/*`、`sqlc.yaml` | 集成 | 已应用迁移不可改写，当前001–012冻结；sqlc输出只生成，不手改 |
| `Makefile`、`go.mod/go.sum`、前端package/lock、构建脚本、公共i18n/router/domain/components | 集成 | 依赖精确锁定；不削弱既有检查，新增门禁先实跑 |
| README、产品/交互/开发日志、本任务书、会话登记 | 集成 | 业务会话仅写各自`backend-delivery/Bxx.md`和精确依赖提案`Bxx.deps`；测试写`Txx.md`，集成汇总实际状态 |
| Git与发布产物 | 集成/准备（本轮I03-P独占） | 保护用户修改，检查通过后提交并推送当前分支；失败保留本地提交并报告真实原因 |

后续迁移槽位固定为 **B01→003、B02→004、B03→005、B04→006、B05→007、B06→008、B07→009、B08→010、I03-C→011、I04-Q1-A→012、B09→013、B10→014、B11→015、B12→016、B13→017、B14→018、B15→019、B16→020、B17→021、B18→022**。每项只写 `controller/internal/storage/proposals/Bxx.sql` 提案（不被embed/sqlc扫描），集成按槽位顺序审阅安装为 `NNN_bxx.sql`，无真实持久变更不安装迁移，不写 `SELECT 1;` 占位。保证迁移连续，不能提前提交带缺口的高编号；跨模块约束先联合审阅，不把整个Workspace塞成JSON。002交付前可修，交付后不可重写。2026-11-19 I03-C 在尚未安装的下一连续槽 011 增加准备配置与归档账本；未开始 B09–B18 顺延，不提前安装占位迁移。后续额外迁移先更新本登记。

查询分文件：B02 `queries/nodes.sql`、`nodes.go`；B04 `queries/{tasks,references}.sql`、`ledger.go`；B01 `queries/settings.sql`（设置存储，不接管CA实现）；其余项新建唯一的`queries/bxx_*.sql`。任何人不得直接编辑dbgen；集成在一批SQL齐备、全部迁移槽位连续后执行`make generate`，再执行`make check-generated`。生成文件没有并行所有者。B05主要维护节点本地检查点，不能操作Controller数据库连接或重用Controller密钥文件。

## I00后的阶段1派发基线

[阶段1交接](backend-delivery/阶段1交接.md)是B01/B02/B03下一批的具体约定：精确独占路径、共同只读接口、构造/错误/事务边界、SQL/依赖提案和`scripts/backend_check.py`副本验证流程均已给出。001/002冻结，003/004/005归属不变。I01独占正式接线/迁移/生成/依赖锁定/全量验证。专用订阅下载能力token允许在HTTPS资源URL，不能再以“secret不进URL”泛化成强制header导入；B00历史报告保留原样，由I00纠正。

## 分阶段任务书

每个 Bxx 均须交付可编译实现、私有接口/接线说明、必要测试和实际证据，不接受纯建议。阶段1的可编译证据来自固定I00基线+本模块改动/SQL/精确依赖的临时副本；正式共享依赖、生成物、迁移与全量编译由I01在三个会话结束后串行完成，开发会话不得冒称已集成通过。以下路径均相对仓库根目录；没有列出的共享文件按上表处理。

| 阶段 / 项目 | 独占目录或文件 | 输入依赖与接口交付 | 开发验收及后续门禁 |
| --- | --- | --- | --- |
| 0 B00 公共基础 | `internal/domain`、`internal/control`契约、`internal/platform/service.go`、`controller/api`、迁移002、`src/data`、本任务书 | 现有健康/元数据与离线前端；交付稳定ID/修订、错误、列表、异步任务、控制消息、账本边界、关系模式与映射 | 新库/001升级、instance_id、关系/唯一约束、CAS、任务幂等/DAG、消息往返/拒绝、生成一致性；make check及前端含i18n；保留demo、无新自动请求 |
| 1 B01 管理登录/安全存储 | `controller/internal/auth/`、`controller/internal/secrets/`、`queries/settings.sql`、`queries/b01_*.sql` | I00冻结的secretstore.Cipher、adminauth.Guard、storage.Database及构造约定；向B02/B08/B13提供鉴权中间件、可信首次初始化、CSRF、服务端会话、加密凭据读写/轮换接口 | 单管理员密码哈希、暴力限制、退出失效、cookie/Origin/CSRF、初始化抢占防护；secret不在响应/日志/URL/草稿，加密密钥备份边界清晰 |
| 1 B02 入网/CA/mTLS | `controller/internal/enrollment/`、`controller/internal/control/`、`agent/internal/enrollment/`、`agent/internal/control/`、`internal/pki/`、`storage/nodes.go`、`storage/b02_*_test.go`、`queries/nodes.sql`、`queries/b02_*.sql` | B00消息与节点类型；I00 Cipher/Guard/Database（用fake并行编译，I01注入B01实现，9443不依赖cookie）；向B04/B05提供已认证节点通道和产物传输 | 发token前验证Controller、CSR私钥本地、一次性短期token并发消耗、证书续期/撤销、移除断旧会话、重连退避/身份绑定；不把控制在线标代理可用 |
| 1 B03 Mihomo/四协议 | `internal/mihomo/`、`agent/internal/mihomo/`、`scripts/compat/mihomo/`、`queries/b03_*.sql` | B00 Listener/能力/服务边界；给B05配置校验、重载、实际监听/认证/撤销探测接口；给B07/B08固定Linux客户端字段 | 锁定版本/摘要/架构；四协议真实最小转发、重载假成功、独立撤销与存量连接；SS/Hy2入口隔离，其他协议未经验证同样隔离；Unix父目录/缺配置/无通用入站、既有实例不变 |
| 2 B04 Controller发布/引用 | `controller/internal/releases/`、`controller/internal/ports/`、`storage/ledger.go`、`queries/{tasks,references}.sql`、`queries/b04_*.sql` | B01鉴权、B02通道、B03能力；实现任务编排/产物源及结果receipt；与B05冻结包格式/修订向量 | 同节点串行、先后续再入口、逐节点确认、Applied≠Verified、截止时间、DAG、CAS/幂等；引用减少幂等、零引用后确认清理才释放，通配/双栈冲突及固定端口失败 |
| 2 B05 Agent执行/检查点 | `agent/internal/runtime/`、`agent/internal/checkpoint/`、`agent/internal/authorization/`、`queries/b05_*.sql` | B00 LocalState、B02认证通道、B03内核；给B04运行证据和重放结果 | 候选/应用/验证/启动/上次可用分离，检查点/outbox原子；崩溃恢复、实际协议认证、回滚再次校验；本地到期/撤销墓碑优先，重启/回滚/重连不能复活；离线节点不伪确认 |
| 3 B06 固定路径/出口 | `controller/internal/routes/`、`controller/internal/egress/`、`queries/b06_*.sql` | B04/B05发布，B03能力；给B07/B08已发布固定修订与目标/策略引用 | 单节点/三节点、逐段Listener、内部共享匹配完整剩余路径；末端有序CIDR/唯一MATCH、默认REJECT、目标失效不回退、外部网卡/代理回环检查、DNS节点级 |
| 3 B07 规则/配置/DNS | `controller/internal/rules/`、`controller/internal/clientconfig/`、`queries/b07_*.sql` | B03锁定客户端、B06路径/出口、B08条目视图（接口并行）；输出完整配置和provider独立类型 | 保序解析/行列错、DomainSet纯域名/修订、唯一末尾MATCH、非空手动select组、同策略修订；DNS业务/节点域名/bootstrap分离，无循环/静默直连，默认TUN/fake-IP/IPv4/业务UDP拒绝 |
| 3 B08 订阅/身份/token | `controller/internal/subscriptions/`、`queries/b08_*.sql` | B01secretstore、B04引用/任务、B06路径、B07生成；向前端提供条目/同步与下载契约 | subscription×route独立凭据/入口，过期续期新身份代次保留旧墓碑；创建/续期/删除、下载token重置与入口凭据分离；过期/撤销链接即失效，节点离线Pending，独立撤销不伤其他条目；标准Copy URL导入及刷新后管理员+CSRF专用动作再次复制；010增subscription_download用途/密文引用，hash验证，Linux客户端实测 |
| 4 B09 登录/节点/设置前端 | `src/features/{auth,nodes,node-detail,settings}/`、`src/data/b09/` | B01/B02/B03/B13预留能力；只开放后端实际实现能力 | 真实会话、命令接入/到期重试、节点协议/DNS/位置/证书配置入口；未实现B13功能仍显式不可用，本地secret不上传；双语/草稿/窄屏 |
| 4 B10 线路/出口前端 | `src/features/{routes,route-editor,egress}/`、`src/data/b10/` | B04–B07接口与任务；与B09互不改公共字段 | 真实固定路径、审阅/差异/分节点确认/回滚、末端策略；未实现测量显示Not Checked；保留失败草稿及旧发布版本 |
| 4 B11 订阅/规则/活动/总览前端 | `src/features/{subscriptions,rule-profiles,activity,overview}/`、`src/data/b11/` | B04/B07/B08，后续B16按需观测接口 | 真实条目/下载/续期/撤销/清理、规则往返、活动来源/逐节点错误；未实现日志/用量不可伪成功，双语/窄屏；集成才切换全局live，demo独立保留 |
| 5 B12 frp反向出口 | `controller/internal/reverse/`、`agent/internal/reverse/`、`scripts/compat/frp/`、`queries/b12_*.sql` | B02管理身份、B04/B05编排、B06固定两节点；先验证锁定版本/授权机制再开发开放接入 | both固定Relay，远端只作出口，frps/frpc独立mTLS及逐节点名称/类型/端口授权；回环SS TCP映射、认证转发/业务UDP拒绝；移除关闭活动转发，重连不复活撤销，独立资源确认 |
| 5 B13 Cloudflare/IPinfo | `controller/internal/certificates/`、`controller/internal/location/`、`agent/internal/certificates/`、`queries/b13_*.sql` | B01加密凭据、B02 CSR/下发、B04发布；与B09设置页面经集成接线 | Cloudflare DNS-01首个自动证书服务商+导入，私钥本地/续证；IPinfo按需缓存且不盖手工位置；无域名/凭据真实记录阻塞，不拿mock当真实申请 |
| 6 B14 测量/HTTPS/推荐 | `controller/internal/measurements/`、`controller/internal/recommendations/`、`agent/internal/probe/`、`src/data/b14/`、`queries/b14_*.sql` | B02任务、B03能力、B06图、B13浏览器认可证书；B10提供接线提案 | 原始TCP/UDP与HTTP口径分开；短期限次探测授权/CORS/TAO/回显/无缓存/重定向拒绝，预热+串行3次；null不为0、混合/partial不混排，96h/5min缓存、取消/网络变更、无后台扫描 |
| 6 B15 出口检查/本地配对 | `controller/internal/checks/`、`agent/internal/checks/`、`tools/rtt/`、`controller/web/src/local-client/`、`src/data/b15/`、`queries/b15_*.sql` | B06策略、B07 DNS/客户端、B14测量口径；本地Mihomo仅浏览器按需使用 | Test Destination/回显/DNS/覆盖独立范围；Target-only显式、不可观测为null/Not Checked；本地secret仅内存，来源限制，Apply New/Reconnect独立；原始RTT工具可选且方法可追溯 |
| 6 B16 用量/资源/日志 | `controller/internal/observations/`、`agent/internal/observations/`、`internal/logrotate/`、`src/data/b16/`、`queries/b16_*.sql` | B03能力、B05检查点、B08身份；B11前端接线提案 | 入口只计一次，历史累计/连接次数/活跃快照/Unavailable分开、覆盖期/重置；资源按需短采样，日志尾部/字节上限，5MiB×4/20MiB/7天，限时debug恢复，无逐请求浏览历史 |
| 7 B17 安装器/服务 | `scripts/install/`、`packaging/systemd/`、`packaging/openrc/`、`internal/platform/systemd.go`、`internal/platform/openrc.go`、`queries/b17_*.sql` | B01初始化、B02接入、B03/Mihomo、B12/frp、B16日志；先与B18冻结产物manifest/目录/升级锁 | Ubuntu/systemd与Alpine/OpenRC并列正式支持；两平台各验controller/node/both及可选frp，安装/启动/独立生命周期/日志/重复安装/失败可重试，预编译无Node/Go依赖，不覆盖既有实例 |
| 7 B18 产物/升级/备份 | `internal/artifacts/`、`agent/internal/upgrade/`、`controller/internal/backup/`、`scripts/release/`、`documents/deployment/`、`queries/b18_*.sql` | 所有业务稳定状态、B17安装接口；交付签名/摘要manifest、兼容矩阵、恢复说明 | CGO=0/musl/静态产物和外部二进制兼容；升级校验/原子切换/回滚、数据库一致备份+密钥恢复、旧库升级失败保留状态；Ubuntu和Alpine均真机恢复，不把计划写已实现 |
| 8 T08 完整v1验收 | `documents/backend-delivery/T08.md`、`scripts/acceptance/` | T01–T07已通过的提交与真实阻塞记录 | 新开专门测试会话，逐产品第4节及补充平台要求核对；返修后测新提交，全部必需项通过方可完整v1交付 |

`src/`在前端行中均指`controller/web/src/`；SQL queries行指`controller/internal/storage/queries/`。阶段5/6后端新增功能由当批集成按前端既有入口接线，不能让B09–B11长期保留假live成功或让后端接口无人可操作。

## 独立测试任务书

| 关口 | 必测真实场景 | 放行条件 |
| --- | --- | --- |
| T01（阶段1后） | 假CA/错误域名首次信任拒绝、token过期/重放/并发/断线重试、真实入网/续期/移除断旧通道、网络中断重连；Linux固定Mihomo四协议认证/真实转发/重载、独立撤销及不影响其他条目 | 固定客户端/内核版本与摘要有证据；区分控制健康与代理成功；B01/B02/B03接线后独立测，不把单测或mock当入网成功 |
| T02（阶段2后） | API假成功但Listener失败、真实端口冲突/通配/双栈、节点崩溃/控制重启/重放、离线节点、跨节点顺序、运行验证失败/回滚失败、到期时Controller离线、Agent停机再启动与旧快照回滚 | 所有逐节点确认/待同步/回滚状态真实；端口仅确认清理后释放，重试引用不重复减，到期/撤销不复活 |
| T03（阶段3后） | 单节点和三节点固定转发；两订阅同线路独立撤销/到期/续期/token；内部共享回收；末端HTTP/SOCKS/网卡、DNS目标解析/客户端分流、目标失效无默认回退、UDP拒绝与Hy2外层UDP分开 | 三节点资源不足时在隔离主机追加第三实例并证明独立，不能以两节点替代；少量真实业务/回显、客户端完整YAML+provider、普通Copy URL导入/刷新再次复制/旧链接失效；header仅可选 |
| T04（阶段4后） | 浏览器真实登录、命令接入、节点设置→线路→出口→发布→订阅/规则→客户端→活动；离线/失败/过期、刷新与返回、双语、草稿、390px窄屏、网络请求审查 | 真实页面不混demo成功；无secret草稿/前端路由，专用能力链接按契约处理，权限由服务端；保留中英文与全部入口 |
| T05（阶段5后） | frp mTLS与逐节点映射授权/越权、回环暴露、经映射认证与转发、UDP拒绝、断线/Controller或Agent重启/移除后重连撤销、两端引用清理；Cloudflare真实签发续期/导入及IPinfo/手工覆盖 | frp版本和授权机制先证实；缺域名/凭据明确Blocked并列剩余步骤，不伪造证书成功；纯controller不能承接Relay |
| T06（阶段6后） | 测量方法/环境/修订/缓存/失败TTL/取消/网络变更、HTTP时序受限与null、无后台扫描；出口不同目标/target-only/DNS/IPv6/UDP覆盖；本地配对秘密、入口一次计量/覆盖期/重置、日志总量/时间/debug自动恢复 | 不混RTT/HTTP/partial，无大流量压测；关闭页面停止查询；不可用指标明确，测量不触发自动改线 |
| T07（阶段7后） | Ubuntu/systemd与Alpine/OpenRC各controller/node/both；各角色重复安装、启动、独立停止/重启、日志限额、升级失败/回滚/备份恢复；适用两端各可选frps/frpc生命周期、musl/外部二进制、已有实例共存 | 不能仅验Alpine node或仅做容器/构建。小内存机串行、用预编译包、无Node/Go运行依赖；不以systemctl作为唯一运行实现 |
| T08 | 从干净产物/恢复库分别按产品清单逐条复核，含平台、四协议、反向、DNS、撤销、UI、日志与资源边界 | 每条记录实现提交、环境、命令/结果与证据路径；未执行/模拟/无法观测不可勾选真实成功 |

## 前端操作—服务端任务—持久模型—所有者—测试映射

| 操作/入口 | 计划API或控制任务（业务尚未实现者不注册） | 持久模型/确认点 | 后端 / 前端 | 测试 |
| --- | --- | --- | --- | --- |
| 登录/首次初始化/退出/改密码 | `/api/v1/auth/{initialize,login,session,logout}`；密码接口B01补齐 | 管理员/会话/加密凭据，B01迁移003 | B01 / B09 | T01/T04 |
| 生成接入命令/等待加入/移除 | `/api/v1/nodes/{id}/enrollment`、`/enroll/v1`、`/control/v1`、remove任务 | nodes，token/管理证书由B02迁移004；节点身份与CA独立 | B02 / B09 | T01/T04 |
| 节点基本资料/协议/端口/Target DNS | nodes GET/PATCH；`test_protocol`、DNS变更publish | nodes/protocol_defaults/port_pools/node_dns_revisions/listeners/ports/task_nodes | B02/B03/B04 / B09 | T01/T02/T04 |
| 节点资源/位置更新 | `query_status`；位置按需请求 | nodes手工覆盖、measurements或观测快照，IPinfo密文引用 | B13/B16 / B09 | T05/T06 |
| 新建/编辑线路与批量候选 | routes草稿/修订API由B06定义，`publish`；各线路独立任务 | routes/route_revisions/route_hops/listener_references/task DAG | B06/B04/B05 / B10 | T02/T03/T04 |
| 出口侧栏/共享策略/检查 | egress目标/策略API；`check_egress` | egress_targets/revisions/policies/rules、固定策略修订；不存线路DNS | B06/B15 / B10 | T03/T06 |
| 创建订阅/条目/分组/配置预览 | subscriptions/entries/config-preview API；publish | subscriptions/entries/entry_identities/groups/members/credentials，单entry独立身份代次 | B08/B07/B04 / B11 | T03/T04 |
| 续期/删除/重置下载token | expiry/revoke/reset-token API，revoke/cleanup任务 | entry墓碑/到期、token hash/version、引用与逐节点确认 | B08/B05/B04 / B11 | T02/T03/T04 |
| Copy/Download/Provider | `/subscriptions/v1/config/{token}` HTTPS能力链接直接导入；可选header入口；管理员+CSRF的POST download-link动作支持刷新后再次复制 | hash验证+B01密文可恢复引用（B08/010）；普通DTO无token/URL，no-store/no-referrer/无重定向，生成物只含本订阅身份/公网入口 | B08/B07 / B11 | T03/T04 |
| 规则文本/DomainSet/往返订阅 | rule-profiles/domain-sets API与生成校验 | rule_profiles/revisions/rule_lines/domain_sets/revisions/members/引用 | B07 / B11 | T03/T04 |
| Activity任务/取消/重试/回滚/清理 | `/api/v1/tasks`及详情/actions；control result/receipt | tasks/task_nodes/dependencies/events；Applied/Verified/rollback/cleanup分离 | B04/B05 / B11 | T02/T04 |
| Reverse节点/线路 | reverse API；远端Listener、Relay授权/映射、入口发布顺序 | reverse_tunnels/tunnel_references/ports、两端独立确认 | B12 / B09/B10 | T05 |
| 证书与位置设置 | certificates/import/renew；location/settings | settings/credentials、节点本地私钥、证书记录由B13迁移016 | B13/B01 / B09 | T05 |
| Measure/Remeasure/Cancel/Network Changed | `measure`、recommendation API，短期HTTPS探测授权 | measurements缓存scope/method/environment/revision/TTL | B14 / B10 | T06 |
| Check Destination/IP/DNS/Coverage | `check_egress`，本地配对后的请求 | 检查结果按地址/范围/策略修订，B15扩展，value可null | B15 / B10/B11 | T06 |
| Local Client Pair/Apply New/Reconnect | 浏览器本机Mihomo，显式操作；不经过Controller上传secret | 仅非敏感配对偏好，secret内存；可选原始RTT工具 | B15 / B09 | T06 |
| Query Usage/日志尾部/资源 | `query_usage`/`read_logs`/`query_status` | Agent轻量计数检查点、覆盖期/重置、受限日志；B16扩展 | B16 / B09/B11 | T06 |
| 安装/升级/备份恢复 | CLI与独立service Manager，非任意HTTP shell执行 | 状态目录/manifest/备份密钥、安装/升级恢复点 | B17/B18 | T07/T08 |

这些API名称中只有OpenAPI标为implemented者当前可用；表内owner后续须在接线前补齐其请求/响应schema与权限，不能只实现前端调用。前端camelCase↔wire snake_case由`src/data`投影，`reverse_tunnel`→演示兼容`reverse`；task/result的逐节点字段不压成单布尔online。详情未提供的字段不能用demo补齐成真实数据。

## 统一验收、证据与返修

开发交付报告至少含实际改动入口、接口输入输出、迁移/查询提案、真实检查命令/退出结果、未完成范围/外部依赖、接线步骤和风险。集成保留原报告，不把某开发会话未执行的检查补写成该会话成功。每批独立集成必须在原工作区执行`make check`、完整`check-pages.sh`（含i18n）、`git diff --check`；业务会话只在许可的独立副本做针对性检查并注明位置；新SQL必须生成一致性，新行为补必要的故障/状态测试。构建与单测不代表多机或浏览器真实成功。

测试报告按条目记录提交号、两端实际版本/摘要、环境/角色/init、真实步骤、结果/证据、不支持/阻塞/未执行。禁止上传秘密日志、完整配置私钥、入网/订阅token；本地证据保留忽略路径，提交脱敏复现过程。测试前确认独立程序目录/状态目录/服务/端口，无权借现有实例省略安装验收。

失败返回原所有者定点修复，不让测试会话临时越界修改兄弟模块/共享定义。修复后独立集成检查并提交推送，再由对应T会话针对**新提交**重跑失败项和相关回归；不得用旧提交成功覆盖新失败。涉及公共契约/SQL的返修须更新schema/映射/生成并复核后续依赖。阻塞域名/凭据/机器条件时准确列出阻塞范围，继续可独立完成的验证；必需项未过不放行完整v1。

当前交付状态只以[会话登记](backend-delivery/会话登记.md)和各B/T实际报告为准。I00修正B00后的阶段1接口及验证流程已冻结（见[阶段1交接](backend-delivery/阶段1交接.md)与[I00报告](backend-delivery/I00.md)），B01/B02/B03可按相同I00最终提交并行；必须等用户在主协调会话说“继续”才派发；本会话到此停止。

## I01阶段1集成状态

B01/B02/B03已合入正式003–005/依赖/sqlc，显式HTTPS认证、CA、入网、续期与控制连接已接普通二进制。Agent只提供持久初始状态的control_only运行，拒绝业务命令，不等价B05。具体检查与限制见[I01](backend-delivery/I01.md)，后续独立验收按[T01计划](backend-delivery/T01计划.md)。T01只做阶段1真实控制和内核协议及Ubuntu/Alpine基础运行；完整发布到期/回滚T02、Reverse T05、三角色systemd/OpenRC安装及frp T07。本批停止，不自动开T01/阶段2。


## I02-P 阶段2准备状态（2026-11-15）

T01-N02已补齐阶段1公网门槛，T01/N01历史失败保持原样。I02-P独占本轮代码/共享文件/构建/Git，已冻结可编译配置包与授权过滤/离线restriction证据契约、CAS本地状态边界，扩展并实测B04/B05隔离检查工具；细节见[阶段2交接](backend-delivery/阶段2交接.md)与[I02-P报告](backend-delivery/I02-P.md)。001–005未改，006/007未安装，正式sqlc/依赖未改。

B04/B05已具备从同一I02-P最终推送提交并行启动的公共契约和验证工具条件；完整hash由主协调从最终回复填入两份派发，不在提交内部自指。业务模块、I02接线和T02仍未执行。Agent仍control_only、缺产物认证后501、前端demo。只有用户在主协调会话再次说“继续”才推进下一批，不自动开B04/B05/T02。


## I02 阶段二统一集成（2026-11-17）

B04/B05 已接入普通安全 Controller 和显式 Agent runtime，正式迁移 006/007、生成物、依赖与软件故障证据见 [I02](backend-delivery/I02.md)。采用受限离线 CLI 提交 format 1 发布/撤销/清理计划，任务读写走正式 Guard。Agent 默认保留原 `control_only` 模式，前端继续 demo。I02 独占本轮集成及 Git；T01/N01 历史失败保留，T01-N02 阶段一门槛仍成立。

下一轮由主协调在用户继续后派发独立 [T02](backend-delivery/T02计划.md)，以 I02 最终产品预编译包做 Ubuntu/Alpine 双拓扑实际验收。此为当时的安排；下一段更新独立开发门槛。

2026-11-17 更新：[T02](backend-delivery/T02.md) 部分完成并中断，[R02](backend-delivery/R02.md) 已做本地定点复核。B06–B08 的独立工作可以按各自契约启动；容量、线上完整分页和硬件断电覆盖可延期。默认绑定、到期及端口冲突回退等真机边界仍列入后续集成验证。

## I03-P 阶段三准备（2026-11-17）

[阶段3交接](backend-delivery/阶段3交接.md)冻结 B06/B07/B08 的构造接口、调用方向、固定发布/入口/下载快照、独占目录、008/009/010 和隔离实跑命令；用同一个 I03-P 最终提交 hash 派发。格式 2 仅供独立编译与离线校验，生产仍用格式 1。T02 保持 partial，R02 的本地证据不作真机通过，并按上段安排后续验证；两者不挡三个模块的独立实现。I03 等三者停止后统一安装迁移、生成、接线并决定验证派发；T03、阶段四前端 live 与后续阶段均未启动。检查记录见 [I03-P](backend-delivery/I03-P.md)。


## I03-A 数据库与 Controller 网关（2026-11-18）

B06/B07/B08 已交付并在固定 c46a256 基线复现隔离检查。A 正式安装 008–010、锁定 B07 依赖、生成 sqlc，并以真实 SQLite/B01/B04 联合验证 Infrastructure/Publisher、独立入口租约、共享内部链路、订阅撤销与清理恢复、稳定客户端代理标识和 TLS pin。001–007 未变，本次后 001–010 全部冻结；原业务 SQL 提案与报告保留历史，正式差异和最终门禁见 [I03-A](backend-delivery/I03-A.md)。

I03 后续拆分：B 完成认证 V2 协商、Agent 双格式执行/恢复、受限渲染、真实库存/出口观察及 V2 removal；C 完成安全 composition/业务 HTTP；T03 独立双平台多机验收。现有生产仍 V1，V2 会话提供者为空，业务 HTTP、前端 live 未启用。A 本批提交推送后停止，不创建/派发 B/C/T03，不重跑 T02。原 T02/R02 待证与容量/分页/断电延期没有改成通过。


## T03 阶段三独立多机验收（2026-11-22）

固定产品 `b71ee3a094265a91d1e671f8a89ffa45df30c35d`，同 checkout 独立测试并记录 Ubuntu/Alpine 双方向四协议跨机 TCP、三节点两物理机路径、后缀复用/不同策略修订隔离及回收、HTTPS/provider 和订阅生命周期。观察/订阅收敛、SOCKS5仍有真实失败；GUI/TUN/IPv6/公网DNS/业务UDP/接口绑定等边界未验，结论为部分通过，详见 [T03](backend-delivery/T03.md)。001–011冻结、B09–B18预留012–021；前端demo和T02 partial/interrupted不变，正式安装归T07。交付后停止，不自动修复或派发阶段四。

## R03 T03失败项定点修复（2026-11-22）

[R03](backend-delivery/R03.md)本地修复观察迟到报告误消费新槽、失败观察断控制会话/阻塞调度，以及无监听引用的旧出口策略干扰新路线。新增协商失败状态与分绑定有界退避，过滤仅作用于新候选，历史Pin/artifact/Origin/墓碑保留。定点普通CLI的SOCKS5正负/顺序、停止出口拒绝和Node Default精确任务重启已取得本地证据；完整门禁以R03证据登记为准。

原T03失败计数及T02 partial/interrupted不变。F01/F03/F04原跨机根因尚未唯一证实，F02已有同症状确定性归因但仍须跨机确认。下一步由主协调另派T03-R01专门测试会话，按R03最小Ubuntu/Alpine矩阵核验最终完整commit/双CLI/锁定Mihomo，不由开发会话自动运行。001–011冻结、012–021预留，前端demo及TUN/GUI/IPv6/DNS/业务UDP/容量/断电未验边界保持；本轮提交推送和构建后停止。

R03补充：完整make check/页面门禁通过，但完整I03-C CLI在到期后的删除cleanup90秒未收敛，另记R03-L01并保留失败。不能签完整本地业务回归通过；独立T03-R01需包含有前置发布/续期历史的此路径及安全DTO/task对照，不以定点阳性覆盖它。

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


## 2026-11-24｜R06 定点修复与下一独立复验

R06沿用R05产品及最新两轮报告，在当前checkout串行修复内部退休兄弟链路相互阻断、同一publication的HTTP/worker接纳自竞争。旧R05归档组件稳定红、新真实SQLite/AEAD回归绿；完整make check、固定Mihomo、双CLI/SQLite烟测、页面/i18n通过。普通CLI新策略Pin第三订阅已实际下载/转发、同号Hy2UDP与HTTP/SS TCP及共享存量流保护通过；最终完整历史回收/重启结果、扫描与精确SHA以[R06](backend-delivery/R06.md)/[证据](backend-delivery/R06-evidence.json)为准。只本地提交并构建完整commit静态产物、不push、不SSH，不改旧跨机结论。

下一步仍须主会话另派T03-R05专用双平台聊天：两方向原完整历史最后内部引用真实释放、原Hy2/HTTP同号前缀、新完整策略Pin发布→第三订阅完整下载转发→隔离回收、必要生命周期/原task精确重启。沿用55/50/30/90秒与12秒门槛，按R06矩阵先核验9项摘要及必要网络预检。R03-L01和原409/最终端口/HTTPS-reset记录不据本地结果追认关闭；无泛开端口、改时钟或重启机器依据。本轮交付后停止，不自动执行T03-R05或阶段四。T02保护、001–011冻结/012–021预留、前端demo及GUI/TUN/IPv6/公网三层DNS/接口/业务UDP/T07和扩展故障矩阵保持。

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

## 2026-11-26｜I04-P1 真实前端共享基础

P1交付可编译HTTP/decoder/session/context、真实能力投影、只读facade、不可变mutation/Pin、分页/有界轮询/取消、独立live草稿和UI语言偏好，实际检查及候选hash见[I04-P1](backend-delivery/I04-P1.md)。普通安全Controller+真实SQLite已跑登录/CSRF/节点读写/原键重放/409/Task/改密码撤销闭环。产品仍默认demo，旧业务页面live不可挂载；不是B09–B11已交付或完整首版上线。

正式下一接口/独占路径见[阶段4交接](backend-delivery/阶段4交接.md)，自动安装/REALITY本地生成与公开准备桥接按[I04-Q1](backend-delivery/I04-Q1-spec.md)冻结，尚未实现，nodeSetup/dualReality/cleanupStatus/boundedLogs=false。可Q1+B10+B11，B09的快速setup等必要接口落地；最多三个业务聊天，共享/生成/构建/Git单写者，不能自动派发。egress归B10，rules/DomainSet归B11。

用户确认客户端平台不作为门槛：标准HTTPS完整订阅由记录实际版本/模式的Mihomo加载并转发，GUI品牌/OS或GUI原生URL导入不再阻塞；现有v1.19.33明确内核/显式代理模式证据不代表任意旧版与全部OS的TUN。默认生成TUN保留，平台TUN/DNS/IPv6旁路覆盖分列；连续双REALITY/真实国内网络仍后续专项。T03-R06 A正向完整通过及R05 B阳性可推进普通读取/认证；D Unix身份取证失败与完整共享末段、持续出口故障后原意向恢复仍限制相关发布/清理签收，旧fail不改pass。D07取证独立。001–011冻结，012–021不占位；本轮仅本地精确提交、不push。

## 2026-11-27｜Q1-A/B拆分与连续迁移登记（覆盖旧预留）

Q1-A实际setup核心见[交付](backend-delivery/I04-Q1-A.md)与[证据](backend-delivery/I04-Q1-A-evidence.json)；本轮不是快速安装完成。下一小阶段Q1-B仅可信产物/一条入口/正式Ubuntu/systemd+Alpine/OpenRC服务，详见[Q1-B](backend-delivery/I04-Q1-B-spec.md)；之后仍需B09/I04集成及专门双平台多机验收。node_setup/dual_reality及全局live保持关闭；现有其他协议/多跳不扩全矩阵，frp/Cloudflare/IPinfo/测速/配对/高级统计继续后移。

**012→I04-Q1-A实际plans/reports/applied；B09→013、B10→014、B11→015、B12→016、B13→017、B14→018、B15→019、B16→020、B17→021、B18→022**。001–011冻结，新012真实安装；013–022只是未来预留，不安装占位，不再以SELECT1补空迁移；额外真实变更先更新登记。D07已按父审九公开hash原样归档，旧fail保留；原RELEASE_FAILED仅恢复出口、原peer追溯及双REALITY正式验收仍独立，不能据A重写旧结论。
