# 公共契约（v1，I00复核，2026-11-12）

本目录是 HTTP/控制协议的代码旁契约。正式安全模式已注册认证、节点管理、入网控制、产物传输及任务管理，`x-implemented: false` 表示预留。历史阶段行为见文末对应阶段说明。新增认证及业务行为必须经过对应阶段，不能以空数组/空任务的 200 代替未实现。健康检查沿用 README。

## 版本、ID、列表、错误与任务

- `internal/domain` 是 Controller/Agent 公共 Go 模型。ID 为 `<kind>_<128-bit random hex>`，不可按名称、地理位置或语言重建。已有 `instance_id` 保持原格式与原值，不迁移为业务 ID。前端 demo ID 不上传 live。
- 正修订为 1..2^53−1 的 JSON 整数。写操作必须带 `expected_revision`、1..128 字符 `idempotency_key`；创建的前置修订为 0。更新使用短事务 CAS，冲突 409 `REVISION_CONFLICT`，带 `current_revision`，不覆盖用户草稿。B00 `Store.RenameNode` 实现 CAS 示例；它未对 HTTP 开放。B02 必须在接入该方法前补齐 HTTP 写幂等账本。
- 列表 `limit` 默认 50，范围 1..200；`cursor` 最长 512 字符，不透明、无敏感信息、按稳定 ID 续页。返回 `{items: [], next_cursor: null}`；不保证跨并发编辑的快照分页，不能用列表页长度推断全局总量。sqlc 的 nil 列表由 API mapper 转成 `[]`。
- 错误外层 `{error:{code,fields?,current_revision?}}`；字段位置是 JSON pointer（如 `/links/0/listener_id`），参数只允许非敏感白名单。`INVALID_ARGUMENT` 400；`UNAUTHENTICATED` 401；`FORBIDDEN` 403；`NOT_FOUND` 404；修订/幂等/引用/端口冲突 409；`TASK_EXPIRED` 409；确需注册占位时 `NOT_IMPLEMENTED` 501。日志不得打印整个请求/错误参数。
- 异步命令返回 202 `{task_id}`，实际结果从管理员任务读接口获取。`Task.state` 不替代逐节点 Applied、Verification、Rollback、Cleanup。取消仅限尚未应用的阶段；应用后的恢复是独立 rollback 任务。部分节点离线不能推导整批成功。HTTP 层鉴权、限流、CSRF、任务调度、完整业务写幂等属于 B01/B02/B04，B00 的账本仅持久任务意图及结果。

## 四种信任域

| 平面 | 传输与身份 | 所有者 / 禁止混用 |
| --- | --- | --- |
| 管理网页/API | 8443 HTTPS，B01 服务端 opaque 会话，Secure/HttpOnly/SameSite cookie；写操作 Origin + CSRF | 会话不能下载为代理凭据；初始化需可信本地 bootstrap，绝不可成为公网抢占入口 |
| 订阅下载 | 普通 HTTPS，独立 download-only 能力 token；hash验证，B01密文/引用支持再次复制 | B08；标准 Copy URL 使用 `/subscriptions/v1/config/{token}`，无需请求头。可选 `/subscriptions/v1/config` Authorization bearer 入口语义一致。每次验证到期/撤销，重置不换仍有效的入口身份；专用能力链接的处理见下文 |
| 首次入网 | 独立 9443 服务端 TLS，先验证预置信任 CA/指纹及域名/IP，再在 JSON body 发送一次性短期 token + CSR | B02；OpenAPI 用 `x-authentication` 描述 body token，不虚构 OpenAPI 的 body apiKey。私钥留节点；一次性消耗与签证关联须原子、支持安全重试 |
| 后续控制/产物 | 9443 mTLS，证书绑定 node_id 且节点未移除；WebSocket 子协议 `meshstrata.control.v1` | B02；不能接受管理员/订阅/入网 token 代替节点证书，不能只比较消息 node_id |

证书用途分开：内部管理 CA、业务 TLS、REALITY、frp 隧道、DNS API、IPinfo、订阅代理身份。B01 提供加密存储，`credentials` 仅留 key_id/ciphertext 与用途；B00 不提供加密实现或存入假密文。普通 DTO 只有引用，不得透传 sqlc credential 模型。节点本地 Mihomo secret 永不上传 Controller；浏览器本地配对 secret 仅内存，不放 URL、localStorage、草稿、日志。公网证书首接 Cloudflare DNS-01 并保留导入；位置首接 IPinfo并保留手工覆盖，B13 实现。

## 控制消息和账本边界

`internal/control`、`control.schema.json` 定义 version=1 的 command/result/receipt/hello。Go `Decode` 限 1MiB、拒绝未知字段/多余 JSON/未知版本/多 payload，校验 mTLS 节点与内外层身份一致。WebSocket ping/pong 仅保活；无 CPU/用量/日志的持续上报。传输实现必须先限制帧大小再解码；不支持的版本关闭并报告错误，不能静默降级。

- Command 含任务 ID、节点 ID、动作、目标修订/内容 SHA-256、截止时间、幂等 key、依赖节点及撤销 epoch。`depends_on` 是本任务内先完成运行确认的节点集合，Controller 校验无环并持久化。普通多跳先末端/后续节点再入口；反向线路按远端 Listener→Relay 授权/映射→映射认证转发→入口→完整线路确认。B00 账本验证 DAG，不执行调度。
- `ArtifactKey` 以 task/node/目标修订/摘要定位不可变私有配置包；B04 实现 `ArtifactSource`，B02 通过 mTLS 只向账本指定节点传输，B05 在落候选前校验大小与 SHA-256。`GET /control/v1/tasks/{task_id}/bundle` 在安全模式启用，无 secret 查询参数。包固定 Listener、规则、Target DNS、出口及授权修订向量。
- Controller SQLite `tasks/task_nodes/task_dependencies` 是任务意图与逐节点证据账本。`EnqueueTask` 在一个事务写入完整目标/DAG，同 scope+key+规范化内容回原任务，不同内容报 `IDEMPOTENCY_CONFLICT`。规范化排序不改调用方切片；重放已超时同内容任务可读取旧 ID，新任务已过期拒绝。scope 必须由服务器认证上下文生成，不能信任浏览器提交。B04 负责同节点操作串行、阶段/截止时间、依赖确认和最终发布决定。
- Result 含独立 Applied/Verification/Rollback/Cleanup、目标修订/摘要、确认时间、单调 sequence 和稳定错误码。`RecordResult` 在事务内拒绝错目标、同序号不同内容，忽略较旧序号；只写证据，不推进发布状态。迟到结果可留作恢复证据，B04 不得因此推进已失败/取消任务。receipt 只在数据库提交后发出；重连后对相同结果重复发 receipt，不能重复减少引用。
- Agent 的 `LocalState` 接口由 B05 实现：候选、已应用、已验证、启动、上一可用摘要独立保存；检查点、授权墓碑与待确认结果 outbox 原子持久。授权墓碑以不可变identity_id为键；稳定entry_id可在合法续期时关联新身份代次，但旧身份永不重新授权。先持久再确认执行，先处理到期再启动/重载。接 receipt 才移除相应 outbox；hello 携最近应用摘要/撤销 epoch 和最多 100 个未确认结果，分批恢复，不能上传全量指标。证书续期不重置节点检查点。
- 发布/回滚/重连/旧启动配置均合并本机单调撤销集合与有效期，不能因旧快照授权已撤销/过期条目。下载 token 的撤销与入口撤销分别确认。B00 `Authorization.Active` 提供到期边界，真实本地到期执行留 B05；不能据此声称离线到期已实现。

## 关系模型和不变量

`002_foundation.sql` 增量增加节点/协议/端口池/节点 DNS 修订、Listener/端口/引用、固定路径修订/逐跳、出口目标/策略修订/有序规则、DomainSet/有序规则、订阅/条目/组、私密凭据引用、任务/DAG/结果、按需测量、事件、设置。没有 Workspace JSON blob；规则原始文本是编辑来源，不取代结构规则；凭据密文是私密叶子值。

- 每 subscription×route 唯一entry，每个身份代次独占凭据；当前所有协议入口均隔离 Listener（唯一索引）。SS2022/Hy2不得放松；其他协议必须先通过固定版本独立撤销与存量会话隔离测试，再新增迁移放开。内部相同剩余路径可共享，下一跳 Listener/认证/策略/DNS修订均纳入摘要，不能只比较服务器 IP。
- Listener 引用用关系行派生计数，`ReleaseListenerReference` 只更新未释放行，重复影响零行。归零仍保留端口，只有 Listener 清理已确认、无有效引用且 reservation 为 pending_cleanup 才释放；触发器阻止绕过确认、重复激活已释放行。节点实际监听/会话消失的证据由 B05 校验，B04 负责把确认写入正确资源。引用新增、身份撤销及端口修改必须同一业务事务协调；不能把 SQLite 约束当成真实运行检查。
- 端口唯一索引按节点/精确地址/传输/端口限制。tcp_udp预留两行；B04必须另做 IPv4/IPv6 通配、双栈及系统已有监听冲突检查。固定冲突不能自动换端口。反向映射同样等 Relay监听/活动转发消失确认；B12补齐映射授权与清理执行，不能套用 Listener 的查询冒充隧道回收。
- 订阅entry的删除墓碑与entry_identities各身份代次的撤销墓碑不可清空。有效期内延期可更新仍有效且未撤销的身份；到期后续期须创建新identity_id/凭据代次并经发布确认，保留旧identity墓碑；已删除entry不可重新激活。B08/B05按此协调，不能把稳定entry_id当作可复活的凭据身份。跨订阅组成员/初始成员受同订阅外键限制；非空组、初始成员属于组及同策略修订由 B07/B08事务校验。
- Target DNS只在节点；Listener固定节点DNS修订，路径固定出口策略修订，规则固定目标修订和 DomainSet修订。业务生成/发布必须校验完整修订向量、唯一末尾MATCH、DNS启动无循环；数据库的单MATCH索引不能替代“存在且位于末尾”的校验。匹配出口失效即失败，不能静默DIRECT回退。
- `outer_transport` 与 `business_udp` 分离；Hy2使用UDP不等于业务UDP已开放。测量value可null，网络RTT/HTTP参考/混合/partial分开，保留方法、范围、时间、端点/配置修订、环境、样本及路径验证；96h成功、5min失败缓存只在下一次显式请求时使用/重测。

## 平台与后续所有权

`internal/platform.Manager` 接口无 systemctl硬依赖，systemd/OpenRC实现留B17。Ubuntu/systemd与Alpine/OpenRC都是正式部署平台，controller/node/both三角色与可选frps/frpc均须验收。Alpine运行预编译CGO=0自研程序与嵌入前端，无Node/Go依赖；外部Mihomo/frp需固定版本、musl/静态兼容性和摘要校验。独立程序/状态/配置/服务/socket；不覆盖已有实例，不按通用进程名杀进程，服务重启互不联动。服务日志及OpenRC监督器stdout/stderr也受限额，重复安装/升级失败恢复不能仅靠systemd机制。B00只有类型和要求，没有安装器、服务文件或Alpine运行实测。

迁移编号、查询、生成及公共文件冻结规则见[阶段任务书](../../documents/Meshstrata_剩余开发流程_v1.0.md)。

## I00订阅能力链接与再次复制

专用随机download-only token至少256位熵、URL-safe，只授权单订阅下载。它可位于HTTPS资源路径，OpenAPI使用普通path参数和`x-authentication`，不能虚构`in:path`的apiKey。管理员密码、会话cookie、入网token、节点私钥、DNS凭据、代理认证和本地Mihomo secret仍不得进入普通URL/前端路由/日志/草稿。订阅业务接口继续`x-implemented:false`并返回404，B08才注册真实下载。

刷新后显式Copy URL通过管理员会话、Origin和CSRF保护的`POST /api/v1/subscriptions/{subscription_id}/download-link`取回当前链接，响应仅`{download_url}`；普通列表/详情DTO不含token/URL。B08必须同时使用hash验证及B01 Cipher保存可恢复的密文/引用；不是刷新即重置。迁移010增加`subscription_download` purpose和`subscriptions.download_token_credential_ref`。I03-P 将引用目标冻结为专用 `subscription_download_credentials(id)`，保留旧 credentials/CA/FK；约束引用唯一、purpose 固定正确、订阅映射及 token_version 在短事务中校验。新token先加密，再原子更新hash/version/ref并撤销旧credential；删除同样撤销hash与引用；失败不留半次重置，不换仍有效的代理身份。B01基础允许purpose扩展，但010落地前不能持久该新增用途。

每次下载验证订阅expires_at/revoked_at及当前token hash/version，旧链接重置/删除及时失效；错误不得反射URL/token。链接获取和下载的所有响应（含错误）`Cache-Control: no-store`、`Referrer-Policy: no-referrer`、`X-Content-Type-Options: nosniff`；禁止重定向、第三方资源及分析。能力链接只可在显式复制/导入或下载操作中短时使用，不进入普通导出、访问日志（反向代理也须按路径模板脱敏）、错误、Referer、任务证据和分析，前端路由/草稿/持久存储同禁。B08/T03用脱敏证据测试标准URL导入、刷新再次复制、单订阅范围、到期/撤销/重置/删除和无泄漏。Header入口仅兼容选择，不是放行前提。

## I00阶段1冻结入口

- `internal/secretstore.Cipher/Binding/Sealed`：B01实现，B02注入消费；现有002 purpose、credential ID、key_id版本、密文边界及失败语义见代码。密钥只在Controller本地；密文只给仓储/加密备份，不能作为DTO/节点载荷。
- `internal/adminauth.Guard`：B01实现Read/Write；B02管理handler只通过此小接口组合，不导入B01具体包；9443 TLS入网/mTLS独立且不装cookie中间件。
- `controller/internal/storage.Database`：B01/B02 repository复用`*storage.Store`的Read/Write生成查询作用域。只向repository注入，不向HTTP层提供SQL；禁止另开库、访问私有db、嵌套事务或在回调内签证/加密/网络。
- 精确构造、独占路径、SQL/依赖提案、临时副本检查和I01接线见[阶段1交接](../../documents/backend-delivery/阶段1交接.md)。B03仅交付内核适配/证据边界，B05后续执行runtime。

## I01 已集成的安全入口

显式 `secure` 配置完整且依赖构造成功时，8443 HTTPS 注册 B01 auth 与 B02 nodes 管理路由；普通回环开发 HTTP 仍不注册这些接口。实现的方法、请求和响应以更新后的 OpenAPI 为准。auth initialize/login/password 不使用业务 Mutation：初始化依靠可信本地 proof + 持久 CAS 墓碑，登录发新 opaque 会话，改密码校验当前口令与服务端修订并原子撤销全部会话。所有其余业务写保持 expected_revision/idempotency_key。

初始化 proof 仅由本地 `prepare-local` 产生的受限文件提供；`initialize-admin` 从 stdin 读用户名/密码并正常验证 HTTPS CA/SAN。无 proof 的公网请求不能初始化。Cookie 固定 Secure/HttpOnly/SameSite=Strict；写操作须精确 Origin 和 X-CSRF-Token。认证错误还包括 RATE_LIMITED/429（Retry-After）与 INTERNAL_ERROR/500。普通 JSON 配置只含文件路径、版本和公开地址，不含明文密码/master key/token。

9443 为独立 TLS1.3 监听；只有精确首次 `/enroll/v1` 可以不带客户端证书。续期、控制与产物请求都需要有效、未移除节点的 mTLS 身份。CA PEM 必须通过可信渠道提供给 Agent，可附加指纹；指纹单独不能完成入网。产物 transport 已注册，但缺 B04 source/resolver，认证后返回501。Reverse 无可信 Relay 能力，创建返回501，即使 role=both 也不认定已经运行 Relay。

Agent `control.mode=control_only` 是阶段1有限运行边界：组件锁内持久 `stage1-control.json`，绑定 node_id、applied_revision=0、空摘要、初始 revocation_epoch=1 和零 pending；只允许新节点明确无业务状态。未知文件/其他节点/非初始状态均拒绝，不删除或归零。HelloSource 与 B05 Runtime 二选一；命令和 receipt 在该模式以 WebSocket policy violation 拒绝，不生成 result/outbox/Applied/Verified。Controller 只接受相同初始 Hello，未装业务结果消费者。B05 仍须实现先持久 checkpoint/tombstone/outbox 再返回结果、精确持久确认回执的完整 Runtime。

Controller/Agent 关闭分别取消 HTTP、续期与重连，并显式关闭 hijacked WebSocket；不操作 Mihomo/frp。移除只撤销管理身份并断控制，revoke task 保持 queued/cleanup pending。其目标摘要是管理清理意图，不是配置产物，后续 B04 不得据此投递或伪造清理成功。控制在线、Agent health 和业务 verification 始终分开。

## I02-P：阶段二私有配置包与离线证据

`internal/control/{bundle,state,message}.go`及[bundle.schema.json](bundle.schema.json)冻结可编译包格式1；[阶段2交接](../../documents/backend-delivery/阶段2交接.md)为B04/B05所有权/构造/接线的权威补充。此项是准备代码，没有注册发布API、安装006/007或启用业务runtime；现有control_only及缺产物认证后501保留。

- 仅`EncodeBundle`产生的紧凑UTF-8 JSON可传输，字段顺序为Go结构顺序，集合按ID升序，DNS优先次序保留；所有非optional字段必须出现（空列表为[]）。`DecodeBundle`先限1MiB、核验外部ArtifactKey SHA256，再严格解码/重编码逐字节比较；重复/未知/缺失字段、空列表null、尾随空白/内容、其他编码和版本均拒绝。最大128 Listener、512包内墓碑、256资源、DNS各8、协议列表各8；其余边界与跨字段规则由Go验证器约束。
- ArtifactKey在包外，整包没有自摘要字段；摘要覆盖实际传输字节，包含task/node/target revision/epoch及rules/DNS/egress修订向量。Pin还验证实际组件：规则默认动作JSON字符串、DNSPolicy结构、出口mode JSON字符串的SHA256。mTLS认证并授权节点，digest仅验证完整性，不授予读取权。B04对每次Open/Resolve复核活跃节点、真实task-node目标/权限；B05对下载字节DecodeBundle并BindCommand（含epoch）。
- 格式1仅支持单节点四协议独立身份Listener、节点级DNS（numeric IP bootstrap及numeric IP/HTTPS numeric-IP DoH）、显式DIRECT/REJECT唯一末尾MATCH和direct/reject出口。没有任意YAML、脚本、宿主路径、URL资源下载或多跳线路编译；B06–B08扩展须新格式及兼容策略。
- 包内PrivateCredential只承载Controller分配的入口password/UUID，绑定credential ref及唯一audience节点；普通API DTO/日志不得携带Bundle/Grant。TLS证书/私钥、REALITY私钥均为受限LocalMaterial ID+purpose，由Agent本地allowlist解析，节点管理私钥/本地Mihomo API secret没有可表达的purpose。B04负责私有产物加密落盘（B01 Cipher、独立绑定），B05负责本地包/渲染/状态的独立密钥与0700目录/0600文件及原子持久化；不得复用Controller DB/主密钥。
- 授权identity_id是不可变代次ID；generation为正整数，同identity的entry/listener/协议/凭据/到期不可改变，CheckGrant拒绝变形；续期创建新identity及更高generation。到期边界now>=expires_at立即禁止；revoked_at非null立即禁止。同identity墓碑永久合并，epoch只接受单调Controller值，本地到期不制造epoch。回滚/重启先从独立授权账本合并墓碑及最大时钟，再过滤所有启动候选；不因旧包或Controller离线绕过。FilterAuthorizations是纯辅助函数，不能代替持久状态机或真实撤销探测。
- Result新增可选`restrictions`（最多32）携带identity/listener/generation/reason/observed_at/epoch/effective_digest。它绑定**最初真实授权任务**的task/node/target，sequence仍按(task,node)持久递增；不能伪造任务、复用sequence更改结果或把到期表示为原授权重新Applied/Verified。B05永久保留Grant.Origin，在checkpoint+墓碑+证据outbox同事务落盘。B04持久存完整证据并验证原任务授权，再receipt；终态任务也可追加证据，不能覆盖原发布历史或新修订状态。现有stage1 Store对扩展结果明确NOT_IMPLEMENTED，避免丢弃证据后receipt。
- Hello仍最多100条PendingResults，且整个消息<=1MiB；B05按条数及实际编码字节分页，不截断/删除outbox；B02已有receipt耗尽后继续Hello机制。只收精确(task,node,sequence)receipt后清除对应项，重复/乱序receipt不删除其他项。本地限制失败同样持久证据，cleanup=pending且不宣称确认；失败关闭本平台相关入口并保持重试，不能继续过期授权。
- 兼容性：消息版本/WS subprotocol仍v1；新增字段可选，旧消息及control_only字节形状不变。旧严格v1对扩展结果会拒绝，因此I02启用业务runtime必须成对升级Controller/Agent，不能滚动混用旧Controller。当前未启用runtime，不向旧端主动发送扩展字段。LocalState/Checkpoint是无现存实现的内部准备接口，本轮将其细化为可持久化中间阶段的CAS DurableState，无外部ABI迁移。


## I02 正式阶段二接线

`GET /api/v1/tasks` 与 `GET /api/v1/tasks/{task_id}` 使用 Guard.Read。cancel/retry/rollback 写操作使用 Guard.Write，body 是原有 Mutation，`expected_revision` 指源任务账本修订。取消只限未 armed 且无清理意图的 queued publish/rollback。retry 和 rollback 创建新任务、新目标和五分钟截止时间；rollback 以成功历史配置为输入，经当前撤销/到期过滤。未确认的首次 Open 来源拒绝换 task 重试并返回 `GRANT_ORIGIN_UNCERTAIN`。受限的 format 1 计划通过独占状态锁的本地 CLI 提交，普通 HTTP 只接任务 DTO 和 Mutation。

Agent 的可选 Hello `runtime:true` 表示已经恢复的执行能力。旧 `control_only` 保留原 pristine Hello，可安全上线。控制上线不构成代理业务证据。Hello `applied_digest` 对应所报已验证修订的 Controller artifact；新可选 Result `effective_digest` 与 Restriction 的同名字段记录已核对的本机渲染字节。结果和离线清理证据持久化后才发 receipt。命令 cleanup 确认覆盖其全部待清理身份，精确的原授权 Restriction 可单独确认子集。格式 1 业务运行需要同代 Controller 和 Agent；旧 strict v1 Controller 不解析新增字段。细节见 [I02 集成报告](../../documents/backend-delivery/I02.md)。

## I03-P 阶段三离线边界

[bundle-v2.schema.json](bundle-v2.schema.json) 和 `control.EncodeBundleV2/DecodeBundleV2` 冻结新产物的私有强类型格式：逐 Listener 绑定确定下游或固定末端策略；入口有不可变授权，内部 link 有独立身份和永久 retirement；末端只表达有限的 CIDR/MATCH/目标/DNS。Go 验证为规范，包括固定字节 SHA256、数量和绑定；没有任意 YAML、脚本、宿主路径。schema 的 `x-runtime-supported` 为 false，`control.schema.json` 仍只声明运行格式 1，旧解码器拒绝格式 2。线协议、旧 Grant/恢复、API 注册与前端模式均未改变。I03 的格式协商、双格式账本、真实渲染及验证边界见 [阶段3交接](../../documents/backend-delivery/阶段3交接.md)。

I03-B 增量：新增独立 [control-v2.schema.json](control-v2.schema.json)，明确 opt-in subprotocol、逐连接 SessionID、Hello recovery format 2 与受限观察请求/报告。V1 schema 保持原样，普通 production composition 仍未启用 V2；bundle schema 的 `x-runtime-opt-in=true` 只表示组件可显式启用。报告请求只含 ID/期限/可选出口 Pin，探针白名单、私有凭据和配置来自可信本地 provisioner。版本化恢复、真实观察、显式 V1 drain/switch、V2 removal 的 pending/释放边界见 [I03-B](../../documents/backend-delivery/I03-B.md)。这些是内部控制契约，不注册管理业务 HTTP。

B06–B08 使用同一 Controller 进程内契约。管理员读模型只看安全视图，下载才能读取本订阅的凭据；完整客户端配置与 proxy-provider 为不同输出。B08/010 使用 `subscription_download` 的独立密文 envelope、验证 hash 和当前版本引用，保留 002 既有 credentials/CA。标准 HTTPS 能力路径、受管理员 + Origin/CSRF 保护的专用 Copy URL POST、no-store/no-referrer 和无重定向约定不变。

## I03-C 正式 opt-in 组合

本节取代上文 I03-B 的“production 未启用、业务未注册”当前状态描述；历史边界仍保留。
`secure.enable_v2=true` 安装 B06/B07/B08 服务、同库业务 worker、敏感下载外层 dispatcher；
Agent `runtime.enable_v2=true` 启用恢复格式 2、真实 inventory 和观察。两侧必须显式配对配置。
默认 V1/control_only 不改变协商。完整接口、字段、分页和写权限以 [OpenAPI](openapi.json) 为准，
管理 DTO 由 `controller/internal/business` 显式投影；不得直出私有计划、Tail、Bundle、凭据引用、
密码、UUID、密文或下载 token/URL。只有认证写入出口凭据和专用 Copy URL/下载可处理对应敏感值。

准备配置以节点修订 CAS 持久化，不伪造 observations；Agent 只接受本地批准的 DNS、socket、
端口池和目标地址。观察请求经节点 mTLS 通道可携带该已批准目标的短期认证材料，不能换目的地、
下载路径或探针地址。观察不是持久发布任务，返回 pending/request_id 后查准备或出口详情，超时须
显式重试；不能把 202 当验证成功。出口成功限定为当前修订/DNS/目标的短期 TCP 回显，UDP 不推断。
可信 canary 必须由运维显式提供，末端可达；部署必须把 Controller/Relay/Mihomo API 和宿主保护边界
完整配置在 topology。反向代理也必须在 URI 清洗/重定向/访问日志之前隔离敏感命名空间。

新资源列表/引用分页默认 50、最大 200，cursor 绑定资源类型；线路历史按修订倒序分页。归档保留
旧 Pin 和证据，实际保存新修订/引用的短事务再次检查归档状态，避免 HTTP 前置检查竞争。线路最后
引用释放后由 worker 提交内部 link retirement，只有真实 cleanup 回执才能释放端口；离线保持 pending。
RuleProfile 通过订阅 `rule-profile` 显式审阅采用新 Pin，下次下载更新规则，入口身份保持。

当前限制：活动 listener 的 DNS 改动或移除 socket 规格返回 DEPENDENCY_IN_USE，须先排空相关身份；
没有原地修改已授权身份。观察请求不是可重启恢复的 check_egress Task；prepare 详情依赖和订阅历史
operation 数量有明确上限。full HTTPS 下载由本地验收工具正常校验 CA 后保存，再由 Mihomo CLI 加载；
这不等同于客户端 GUI 的原生 URL 导入，也不代表宿主 TUN 或跨机已验收。见 [I03-C](../../documents/backend-delivery/I03-C.md)。

## I04-P1 authenticated frontend capability projection

`GET /api/v1/capabilities` is installed only by secure composition, under Guard.Read
and no-store/no-referrer. Version `meshstrata.frontend.v1` returns the real SQLite
instance ID and installed APIs: secure V1 exposes auth/nodes/tasks; explicit V2 also
exposes preparation/routes/catalog/egress/subscriptions. `/api/v1/system` is build
metadata and is never evidence that those business APIs are installed. Development
HTTP does not register the capability endpoint. The four journey fields node_setup,
dual_reality, cleanup_status and bounded_logs remain `unavailable`; installed API
flags are not host verification, page readiness or release acceptance.

The optional top-level `ErrorResponse.issues` now documents the business handler's
existing `{path,line,column,code}` diagnostics. This is a schema correction, not a
new server response. Route draft endpoint port=0 is legitimate for planned pool
allocation. The frontend decodes safe DTO fields explicitly, retains opaque cursors,
keeps full immutable Pins and only replays original mutation body/key within one
session generation. 202 responses remain action-specific (DTO, short observation
or Task); 204 auth operations have no JSON body.

No setup endpoint/CLI/control extension is implemented here. The next proposal is
[I04-Q1-spec](../../documents/backend-delivery/I04-Q1-spec.md); none of its future
paths are marked implemented in OpenAPI. Existing provisioning allowlists and
private-material boundaries remain. The frontend defaults to demo; future page
ownership and actual import signatures are frozen in [stage4 handoff](../../documents/backend-delivery/阶段4交接.md).

## I04-Q1-A core setup contract (2026-11-27)

Secure V2 installs POST `/api/v1/nodes/{node_id}/setup-plan` (200), GET `.../setup` (200), POST `.../setup-apply` (202). These are real administrator/Origin/CSRF guarded endpoints; setup writes reject unknown, duplicated, missing, case-folded and null scalar fields. A 30-minute plan freezes explicit choices without advancing node revision; persisted operation/node/key + typed-body digest implements exact replay. Apply validates current node/plan/report Pins and active dependencies, then saves canonical preparation in the same SQLite transaction and stores its original result. Replayed apply remains the original observing response; use GET for current readiness. Enrollment material reissue may advance revision: stale requires explicitly approved new plan/mutation, never silent CAS replacement.

Default capabilities frontend.v1 is unchanged. Explicit `?contract=meshstrata.frontend.v2` adds only `setup:{contract:'meshstrata.setup.v1',control_protocol:'meshstrata.control.v2.setup-v1',api_installed:true,installer:'unavailable'}`; all journey enums remain unavailable. Unknown/duplicate contracts fail400; non-V2 composition returns501 for explicit discovery. Core installed does not mean quick installation or global live enabled.

`control-setup.schema.json` is the independent `meshstrata.control.v2.setup-v1` extension, including observation-status and typed setup_report/setup_receipt. Existing control schemas retain their bytes. Node mTLS, active authenticated session, current unexpired owned plan, complete plan/report Pins, current node revision, immutable public content and approved choices are fenced before receipt. Public report outbox survives disconnect/restart; a new session rewraps the same report, and only an exact receipt clears pending. Private management/REALITY keys, paths, PEM, tokens and arbitrary JSON/YAML are absent from reports and management DTOs.

Ready requires current node revision, applied exact DNS/Socket preparation and unexpired matching authenticated observation. `hop.node_config` equals the chosen SocketSpec's full Pin and `hop.socket`, never node revision. A zero endpoint port is a pool allocation intent, not a listening assertion. DNS and REALITY destination/SNI are explicit fixtures/user input; A requires numeric IPv4 destination/canary and preserves protected topology. CLI/setup and trusted local policy details: `documents/backend-delivery/I04-Q1-spec.md`. Installer/distribution/systemd/OpenRC remain Q1-B.

组件版本补充：计划、DNS和Socket使用独立资源ID；服务端根据当前期望DNS及已观察DNS历史分配新DNS修订，并通过完整plan Pin.revision绑定该版本。Agent使用返回计划构建DNS Pin；Socket Pin独立revision1及规范SocketSpec digest，不能由node revision代替。

## B13：手工位置与显示标签（2026-12-05）

正式 secure API 提供 `GET/PATCH /api/v1/nodes/{node_id}/metadata`，沿用管理会话、Origin/CSRF、no-store 和稳定错误码。GET 返回 node_id、独立 revision、仅供参考的 node_revision、country/city、manual_location、regulation、tags、updated_at；旧节点默认元数据 revision=1、未知监管标签、空标签列表，并保留原有位置列。

PATCH 完整替换 country/city/regulation/tags，携带 expected_revision 和 idempotency_key；expected_revision 是显示元数据 CAS，**不是**运行时 nodes.revision。国家/城市各最多80个Unicode字符，标签最多16个、每个1–32字符、不重复且保留顺序；文本拒绝控制字符，监管标签只能是 unknown/strong_regulation/weak_regulation，不从国家/IP推断。空值明确清除，任何手工保存都保护整组字段，manual_location=true。修订冲突409/current_revision保留编辑草稿，未知结果只重放原不可变请求；同key异内容409，原请求重放读取当前已保存元数据。

复用 nodes.country/city/manual_location；真实连续迁移013仅补独立元数据修订/监管字段与关系化标签。写入与B02幂等账本在同一事务，不改变 nodes.revision、updated_at、身份generation/证书/撤销epoch、DNS、准备配置、setup plan/report/applied、Listener或已发布线路。IPinfo自动查询、缓存、批量补全和设置尚未接入；未来自动更新必须检查手工覆盖，不调用Cloudflare。

## B13：IPinfo 自动定位（2026-12-05）

正式 secure API 增加 `GET/PUT /api/v1/settings/location`、`GET/POST /api/v1/nodes/{node_id}/location` 和 `POST /api/v1/nodes/location-batch`。沿用管理员会话与写入 Origin/CSRF；Settings 使用独立 CAS，token 仅写入，省略表示保留，响应仅有 configured 标志。明文不进入 URL、日志、草稿、普通 DTO 或 Agent；复用 purpose=`location_api` 的既有密文存储。迁移014连续安装且默认禁用。

生产只访问 `https://api.ipinfo.io/lookup/{canonical_public_ip}`，使用 Bearer 鉴权、禁止重定向、8秒超时及64KiB响应限制。使用支持 `geo.city` 的 Core/Plus schema，Lite 响应不会伪装城市查询成功。只选择已配置的数字控制公网IP（可含端口）；否则使用已认证控制连接的实际来源公网IP。不解析节点域名，不使用转发头，不查询私有/特殊用途地址，也不把位置当作代理出口观测。

节点注册/入网、已认证连接地址变化及管理员请求触发自动补全。持久24小时按IP缓存；读取时检查当前地址和到期时间，旧地址的自动结果不作当前位置展示。位置结果写回前再次核对地址、显示元数据 revision 和设置 revision；手填内容包括显式空值始终受保护，监管和标签保持原值。节点运行revision、身份和ready证据不变。

POST location 使用当前显示 `expected_revision`、服务端选定 `ip` 和 `idempotency_key`；相同key/body重放读取当前状态，改变body返回幂等冲突。202仅为排队/当前状态，不等于查询成功；状态包括 queued/pending/located/failed/stale、manual/disabled/no_public_ip。批量最多50节点，逐节点返回位置或稳定错误，页面按当前25节点分页提交。自动失败退避10分钟；显式请求可重试，缓存未到期时复用。Controller统一管理worker取消并恢复持久pending/queued；页面轮询最多60秒/40次，离页/取消/退出停止等待，刷新重读服务端恢复。

实测范围及真实 IPinfo 凭据待验边界见 `documents/backend-delivery/B13-automatic-location.md`。测试transport只在内部组合夹具注入，产品无可配置provider URL；没有将用户节点地址发送到外部服务。

## B16 节点 Agent 日志尾部

管理员在 secure Controller 的 v1 或 v2 配置下显式调用 `POST /api/v1/nodes/{node_id}/logs/tail`。请求需要管理员会话 cookie、受信 Origin 和 `X-CSRF-Token`。Content-Type 为 `application/json`，不带参数。请求体上限 256 字节，仅接受两个各出现一次的整数字段，例如 `{"max_lines":50,"max_bytes":4096}`。行数范围为 1–200，字节数范围为 1–65536。URL 不接受查询串，组件固定为所选节点的 Agent。

成功同步返回 HTTP 200，形如 `{"contract":"meshstrata.node.logs.v1","node_id":"node_11111111111111111111111111111111","records":[],"truncated":false,"skipped":0}`。记录按写入顺序从旧到新排列，每项含 UTC 时间 `time`、`level`、公开消息 `msg`，可选字段为 `code/error/stage/task/node/request`。字节上限按每项公开 JSON 编码加一个换行计量。行数或字节截断由 `truncated` 标明，读取范围内坏行或末尾不完整记录计入 `skipped`。响应使用 `Cache-Control: no-store` 和 `Referrer-Policy: no-referrer`。

每个已连接 Agent 的日志会话同时最多处理一次读取，Controller 控制请求限时五秒。控制连接需协商 `.resources-v1.logs-v1` 扩展，响应绑定节点、当前会话和本次请求。连接离线或中断返回 409 `LOG_OFFLINE`，并发忙返回 409 `LOG_BUSY`，已连接的旧 Agent 返回 501 `LOG_UNSUPPORTED`，读取超时返回 504 `LOG_TIMEOUT`，日志源或结果不可用返回 503 `LOG_UNAVAILABLE`。后台请求取消时可返回 409 `CANCELLED`。其他 HTTP 状态见 [OpenAPI](openapi.json)。

前端 capability v1/v2 中既有 `journeys.bounded_logs` 继续表示完整日志旅程，值为 `unavailable`。该单节点 Agent 接口以实际请求和该节点的协商结果判断可用性。开发模式及较早 Controller 没有此路由。

## B16 订阅 Query Usage（活跃连接快照）

`POST /api/v1/subscriptions/{subscription_id}/usage/query` 需要管理员、可信 Origin、CSRF，严格 JSON body 为 `{"request_id":"usageq_0123456789abcdef0123456789abcdef"}`，最多512字节，不接受 URL 参数或节点/listener/path 选择。一次有界请求最多10秒，HTTP取消向节点传递取消；仅显式点击触发，不在空闲轮询。Controller 查询订阅详情所展示的入口，按 ENTRY 节点和 entry/identity/generation 分组，并在返回前重新读取同一订阅范围。线路采用待确认时查询原已确认入口。查询中范围改变返回409 `USAGE_QUERY_STALE`。

200 响应为 `meshstrata.subscription.usage.v1`，`semantics=active_connection_snapshot`。逐条包含精确 entry/identity/generation、node、route pin、采样时间以及 active_connections/active_uploaded_bytes/active_downloaded_bytes/active_total_bytes（十进制字符串或null）。`available/complete` 才有 totals；`partial/partial` 保留可信条目且 totals=null；全部缺失为 `unavailable/none`。离线、旧 Agent、绑定不明或未确认意向均不可补0；可信完整空快照可0。history 三字段固定null，history_reason=kernel_active_snapshot_only。连接关闭后字节不再在活跃快照中，不是历史账本、网卡计费或HTTPS请求次数。

扩展通过 `.resources-v1[.logs-v1].usage-v1` 子协议显式协商，绑定认证节点、当前session和内部不复用的wire request ID。Agent 在当前受管运行实例和有效配置中匹配精确身份代际，仅聚合后回传，不发送原始连接记录、地址或凭据；内部中继/出口不参与加总。Unix API peer PID 必须属于该受管实例；TCP-only API 当前不可用。单节点同时最多一次，Controller节点调用同时最多8次；每个订阅同时最多1次，整体8个，最多64条entry、4个节点worker。API请求ID内存缓存最多128项/10分钟，重启丢弃；完成重复ID幂等返回原时间，不再采样，失败/取消ID不可重新使用，新ID最少间隔2秒。错误400/401/403/404及409 BUSY/STALE/CANCELLED、429 RATE_LIMIT、503 CAPACITY 见 OpenAPI。部分或离线用200数据状态表达。

## 在原订阅中采用新版线路

`POST /api/v1/subscriptions/{subscription_id}/route-adoptions` 需要管理员会话、可信 Origin 和 CSRF。请求体包含 `expected_revision`、`idempotency_key` 以及 `route`，其中 `route` 是订阅现有线路的完整已发布 Pin。每次采用一条线路。目标版本必须比现用版本新，且提交时仍是该线路最新已发布版本。并发修改、另一条采用请求待确认或原版本已失效时返回 409。重复提交相同键和相同请求可读取当前进度。

HTTP 202 返回当前订阅详情。详情的 `route_adoption` 为 `null` 或包含候选 `revision`、原 `from_revision`、`route`、`state`、`task_id` 和 `confirmed_available`。在 `pending` 时，订阅详情与原下载链接继续使用已确认的版本。新入口经 Agent 确认后，Controller 原子切换下载修订并登记旧入口清理。候选失败后进入 `failed`，可用的旧修订继续服务。采用动作沿用同一个下载 token，并保留其他线路、规则和仍适用的分组初始选项。候选及详情响应均不包含下载 token。

## 历史估算用量

Agent 每个 UTC 分钟向现有节点 mTLS 接口 `POST /control/v1/usage/history` 报送网卡和订阅入口的聚合增量。Controller 从节点证书确定归属。请求带 Unix 分钟编号 `slot`，同一认证节点的同一分钟只入账一次，写入成功或重放均返回 204。网卡和入口分别使用 `network_ok`、`entries_ok` 表达是否读到来源。首次采样、跳过一分钟、计数器重置或切换入口的窗口用空计数对或缺样表达。连接 ID 和目标地址保留在 Agent 本机。`interfaces` 和 `entries` 各最多 128 行，请求体最多 64 KiB。

管理员可用 `GET /api/v1/traffic/history` 查询最近 1 小时、最近 24 小时、本月或创建以来。时间参数选用 `hours=1|24` 或 `period=month|lifetime`，默认最近 24 小时。本月以北京时间（UTC+8）自然月为准，跨月分页沿用首屏的 `end_slot`。`kind` 为 `node`、`subscription` 或 `route`，`sort` 为 `total_desc` 或 `total_asc`。响应按完整范围排序再分页，每页最多 50 行，续页使用 `next_offset` 和首屏的 `end_slot`。

分钟明细保留约 48 小时，清理前在同一事务汇总进月度账本。创建以来累计按对象 ID 汇总所有已保存的样本，本月和累计行可提供该范围的最早有效记录 `recorded_since`。以前已清理及采集开始前的用量无法回填，创建以来有数据时以 `partial` 表达覆盖不确定。月初第一分钟或累计尚无样本时，响应的 `started_at` 可以等于 `ended_at`。`received_bytes` 和 `transmitted_bytes` 在网卡维度表示收发，在订阅及线路维度表示下载和上传。`sample_count` 统计有效的节点分钟读数。业务短连接可能漏计，数据用于用量比较。

## Controller 定时脚本（迁移 021）

启用 V2 后，`GET /api/v1/scripts` 返回运行环境、联网开关和最多 64 个任务摘要。`GET /api/v1/scripts/{id}` 另含源码及最新的 20 次运行，按入队顺序倒序排列。时间为 Unix 毫秒，尚未发生时为 0。管理员会话必需，所有写入另检查 Origin 和 CSRF。接口不返回专用凭据。

`PUT /api/v1/scripts/{id}` 使用客户端生成的 `script_` 加 32 位小写十六进制 ID。创建时传 `expected_revision=0`，更新时传当前版本，保存完整配置与源码。可选字段 `secret` 省略表示保留，空串表示清除。默认只能保存未启用的任务。执行需配置 `secure.script_runtime`，联网还需同时开启 `secure.script_network` 和任务的 `network`。

`POST /api/v1/scripts/{id}/run` 手动入队，`POST /api/v1/scripts/{id}/cancel` 请求取消并暂停，`DELETE /api/v1/scripts/{id}` 删除空闲任务及记录。三种操作都使用 JSON 正文 `expected_revision` 与 `last_run_id`，后者传最近一次运行 ID，没有记录时传空串。任务版本和最近运行共同防止重复入队，冲突返回 409。删除成功返回 204，其他写操作返回 200 和当前详情。取消可能仍在进行中，需再读取记录确认。脚本运行独立于 Agent 任务队列。输出及回写约定见[部署指南](../../documents/deployment/QUICKSTART.md#启用定时脚本)。

## 节点月流量监测（迁移 020）

启用 V2 后，管理员用 `GET /api/v1/traffic/quotas?node_id=…` 读取节点的监测设置与当前用量。可重复传入 1 至 25 个不同的节点 ID，返回的 `items` 顺序与请求一致。单节点查询还返回最近 48 小时的网卡建议。关闭监测时 `policy` 和 `usage` 为 null。初始 `revision` 为 1，独立于节点的运行配置版本。

`PUT /api/v1/nodes/{node_id}/traffic-quota` 需要管理员会话和 CSRF。请求包含 `expected_revision`、`idempotency_key` 和完整 `policy`，或用 `disable: true` 清除监测设置。并发冲突和相同键不同请求返回 409，重放相同请求返回当前状态，不移动校准时间。方向 `rx` 为入站，`tx` 为出站，`both` 合计。计量范围仅限一张指定网卡。额度和可选的运营商读数 `set_used_bytes` 使用十进制字节字符串，最大值为 9223372036854775807。重置日为 1–31，按固定整小时时差 UTC−12 到 UTC+14 的当日零点计算，短月取最后一天。

每分钟区间使用左开右闭的结束编号。校准值覆盖截至保存时所在分钟编号的统计，此后只累计新样本。修改计量范围或账期会取消校准，修改阈值或额度会保留校准。分钟数据清理时按网卡额外汇总最近 33 天的小时数据，校准所在小时在校准点分开汇总。未校准的 UTC+8 自然月直接复用月度账本，其他账期使用小时数据，两者均加上尚未归档的分钟样本。

`sample_count` 与 `expected_samples` 表示从账期起点或校准点起的有效和应有分钟数。两者不等时可能少计。无有效样本且未校准时状态为 `unknown`，已用和剩余量均为 null。其余状态为 `normal`、`warning`（达到预警百分比）和 `exhausted`（达到额度，剩余量下限为零）。监测不影响线路和节点转发。

## V2 协议与业务 UDP（迁移 019）

节点准备、线路、入口及 V2 控制面接受 `tuic`（v5）和 `anytls`。TUIC 需要 UUID 和独立密码，外层为 UDP。AnyTLS 使用密码，外层为 TCP。两者的证书引用只指向节点本地材料。

线路的 `business_udp` 属于草稿，读取线路时可选的 `published_business_udp` 对应 `published` 所指版本。订阅入口的 `business_udp` 对应入口实际引用的线路版本。它们均表达配置意图。业务 UDP 默认为关闭，打开 `preferences.business_udp` 需要 `mode=tun` 且所有选中线路版本均启用。单独的 provider 不携带分流规则。

当前库存中的 `not_checked` 可在已准备的端口上发起实测。HTTP 出口不接受业务 UDP。启用 UDP 的入口只在本次发布的所有节点均应用、验证成功且无回滚或异常时确认；缺失、重复、错配的节点结果不会解锁下载。客户端偏好关闭时，不改变已发布的服务端入口权限。详见[协议与 UDP 转发](../../documents/deployment/PROTOCOLS-UDP.md)。

## B16 Settings → Logs 与限时 debug

`GET/PUT /api/v1/settings/logs` 查看/保存全局基础策略；`POST/DELETE /api/v1/settings/logs/debug` 显式启停1–3600秒的 debug。所有写使用管理员会话、可信Origin/CSRF、严格JSON且无查询串。PUT带 expected_revision、idempotency_key、policy；debug启动改为duration_seconds，停止仅CAS/幂等键。基础策略含level(error/warn/info)、file_bytes、files、total_bytes、retention_seconds，范围沿既有Writer上限见OpenAPI。复用现有settings日志列和revision，新增015迁移仅记录显式激活、debug绝对截止及最多1024项幂等回执。冲突409，不以保存期望冒充所有Agent确认。

首次显式保存前数据库默认值不覆盖启动文件；此后管理策略优先，组件将已接受的来源、修订、基础策略和debug租约持久化到自身私有日志目录（0600且拒绝链接/外来文件）。旧修订/不同来源不能回滚已接受策略。PUT基础策略清除debug，重放旧启动操作不延长截止。Writer原有字段过滤、单条限长、轮转、保留和总量约束仍有效。

组件本机使用绝对截止与Linux CLOCK_BOOTTIME双重检查；关闭页面、断线和重连不会续时。同一boot内进程重启保留原截止；跨系统boot或时钟来源无法证明时提前恢复基础级别并标restart_ended，需要新显式操作才能重开。到期由本机执行，不依赖Controller在线。Agent普通healthcheck的私有健康报告含log_policy，可离线核验。Mihomo继续silent，现有子进程输出约束不变；本批不修改宿主journald/容器/frp。

Settings DTO为meshstrata.log-policy.v1，区分configured/policy/debug_until等期望与controller.state/report实际。`GET /api/v1/nodes/{node_id}/logs/policy` 只读最近实际状态；显式POST同路径/refresh（body request_id）或新认证连接自动同步最新期望。新扩展.log-policy-v1显式协商，不向旧Agent发送未协商字段。Node DTO区分offline/unsupported/pending/confirmed/degraded/unavailable，离线缓存不冒称当前确认。当前session、修订、策略、截止与logging ready同时匹配才confirmed；IO/冲突保留实际旧报告及错误。单节点最多1个在途，全局最多4个，5秒截止；失败退避2–64秒，只同步最新策略，不上传全文。
