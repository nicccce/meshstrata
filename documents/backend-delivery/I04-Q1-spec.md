# I04-Q1：快速入网与 REALITY 公共准备桥接契约

2026-11-26（Asia/Shanghai）。**尚未实现。** 本文冻结下一小接线任务的输入、输出和验收，不是已有 endpoint/CLI 的使用说明。P1 只提交编译可用的 `src/data/quick-setup.ts`，`quickSetupAvailable=false`、`requireQuickSetup()` 明确抛 501；OpenAPI 不给以下新接口写 `x-implemented`。Ubuntu/systemd 与 Alpine/OpenRC 均为正式目标。Q1 接入最小安装入口，B17 归并正式服务，不构建额外安装/升级平台。

## 用户结果与现有代码

从干净 Direct 节点执行一条经过信任校验的安装/入网命令，由安装器接收页面生成的一次性输入，完成身份、锁定内核、节点本地 REALITY 密钥及批准配置；回到页面显示可解释的准备状态。用户填写或认可两台节点各自的 destination/SNI/端口、DNS 和拓扑，不手写 JSON、不导入私钥、不拼多条专家 CLI。完整旅程后续还须两段 VLESS + REALITY + Vision 真实认证转发；本任务不以安装成功替代转发证明。

复用：`POST /api/v1/nodes` 及 `POST .../enrollment` 的既有短期 token/CA 材料，`GET .../enrollment`；`POST /enroll/v1` 的 CSR/mTLS；`agent enroll/prepare-runtime/import-materials` 内部服务；`control.ComponentDigest`；`PUT .../preparation` 的实际校验/事务与 `POST .../observe`。**不取消** `config.Provisioning` 的 DNS/socket/目标/canary/拓扑 allowlist，不把管理用户授权变成宿主任意命令授权。

## HTTP v1 提案（全部待 Q1 实现）

共同：同源 HTTPS，Guard.Read 或 Guard.Write，写请求精确浏览器 Origin + 当次内存 CSRF，JSON 严格拒绝未知/重复字段。Mutation `expected_revision` 为当前**节点**修订，完整 Pin 不可替换为 ID。下面的 schema 与 `quick-setup.ts` 同名；所有 ID 用现有 domain.ID，Pin 为 `{id,revision,digest}`，摘要为 Go typed JSON 的 ComponentDigest，而非浏览器 JSON.stringify。计划/报告的公共输入不含秘密。

| 新接口 | 请求、响应及语义 |
| --- | --- |
| `POST /api/v1/nodes/{node_id}/setup-plan` | W；`{expected_revision,idempotency_key,contract:'meshstrata.setup.v1',choices:SetupChoices}`。200 `SetupPlanWire={contract,node_id,node_revision,plan:Pin,expires_at,choices}`。计划仅首次准备、最长30分钟；不推进业务节点修订，不表示已安装。按操作+节点+原 key+请求摘要持久幂等，同键同体原计划；同键异体409 IDEMPOTENCY_CONFLICT；过期原计划仍可读取但不可重新激活，用户明确新建意向。 |
| `GET /api/v1/nodes/{node_id}/setup` | R；200 `SetupStatusWire`。存在节点而无计划为`unplanned`，非现存节点404。字段见下文；即使旧Agent不支持，也明确unavailable/failed，而不生成假材料。 |
| `POST /api/v1/nodes/{node_id}/setup-apply` | W；`{expected_revision,idempotency_key,contract:'meshstrata.setup.v1',plan:Pin,report:Pin}`。202 `SetupStatusWire`，为同步保存期望准备，不是Task。服务端核对当前计划/认证报告/本地批准摘要与节点修订后，调用提炼后的既有 preparation 校验及同库事务，规范DNS/socket Pin并将节点修订推进一次。必须保存原结果/结果修订便于原键重放，不能再次+1。随后由B09显式调用现有observe并读setup/preparation；不偷偷创建持久Task。 |

`SetupChoices` 必填：`protocol:'vless'`、`listen_address`、`requested_port`（0为池内分配）、`pool_first/pool_last`、`advertise_host`、`reality_destination`（显式host:port）、`server_names`、`dns:{bootstrap,resolvers,ipv6:false}`、`canary:{host,port}`、`allowed_next_nodes:ID[]`。端口1–65535/池有界，目标/SNI数量有界，节点最多8，DNS使用明确配置来源。不得默认选择第三方握手目标、DNS、443或公网扫描。canary最终必须解析并绑定受批准的数值endpoint，Controller的实际允许集合也须覆盖；不能把任意host放进控制请求作为探针。

`SetupStatusWire`：

```ts
{
  contract: 'meshstrata.setup.v1', node_id, node_revision,
  plan: Pin | null, report: Pin | null,
  state: 'unplanned' | 'awaiting_install' | 'awaiting_report' |
         'reported' | 'observing' | 'ready' | 'failed' | 'stale',
  issue?: { code }, observed_at: Timestamp | null, expires_at: Timestamp | null,
  candidate: { dns: DNSInput, sockets: PinnedSocket[], endpoint: PublicVlessEndpoint } | null,
  prepared: { preparation: PreparationWire, hop: PreparedRealityHop } | null
}
```

`candidate` 只在有认证报告时存在，表示待审阅公共输入；`prepared` 只在已apply且当前观察满足相同node revision/DNS/socket/材料/计划时存在。`PreparedRealityHop={node_id,node_revision,node_config:Pin,dns:Pin,socket:Pin,endpoint:PublicVlessEndpoint,dial_ip}`。`node_config` 必须等于从现有 Infrastructure.NodeSnapshot.Sockets 中选出的 SocketSpec 完整 Pin（也等于本投影的 `socket`）；它不是节点ID/节点修订或artifact Pin；`endpoint` 只含host/port/protocol/cipher/server_name/reality_public_key/short_id，protocol固定vless；不自行构造NodeSnapshot摘要。没有真实分配的入口端口仍是计划，订阅实际端口由既有分配生成，不能冒称已监听。过期、材料变更、重命名或其他节点修订推进使旧ready失效，需要重新读取/审阅；不升级旧route Pin。

计划冻结的是公开选择；enroll/身份步骤若实际推进节点revision，不得偷偷改原CAS：GET返回最新revision与`stale`原因，用户确认同一公开计划后以新mutation重新计划，安装器复用已持有身份/私钥。Q1应将这个正常流程做成可恢复的显式状态，不要求用户反复抄命令或手动调整数字。setup-apply须原子核对活跃依赖；有业务身份或socket/DNS被引用时409 DEPENDENCY_IN_USE，排空后重审。初版不支持对活跃节点原地轮换材料。

错误：400 INVALID_ARGUMENT（白名单字段/line/column）；401 UNAUTHENTICATED；403 FORBIDDEN/LOCAL_POLICY_DENIED；404 NOT_FOUND；409 REVISION_CONFLICT（current_revision）、IDEMPOTENCY_CONFLICT、DEPENDENCY_IN_USE、SETUP_PLAN_STALE、SETUP_REPORT_MISMATCH；429 RATE_LIMITED + Retry-After；501 SETUP_UNSUPPORTED；503 SETUP_UNAVAILABLE。请求丢响应保持原body/key，只能重放上述持久写；observe是短期admission，BUSY/BACKOFF/UNAVAILABLE只在当前总预算内等待。无原意向时先GET，不重新生成key自动写。服务端只返回安全错误码，无文件路径/原始错误/URL/body。

兼容能力协商提案：默认 `GET /api/v1/capabilities` 继续返回P1的 `meshstrata.frontend.v1`（setup unavailable），保持旧客户端行为。Q1新客户端显式请求 `GET /api/v1/capabilities?contract=meshstrata.frontend.v2`，这也是**尚未实现**的受认证版本选择：Q1实现后返回 `{contract:'meshstrata.frontend.v2',instance_id,api:<原八项>,journeys:{node_setup:'available',dual_reality:'unavailable',cleanup_status:'unavailable',bounded_logs:'unavailable'},setup:{contract:'meshstrata.setup.v1',control_protocol:'meshstrata.control.v2.setup-v1'}}`。node_setup只在安装入口/HTTP/Agent支持全部接好时available，具体node仍须当前ready；没有扩展返回501 SETUP_UNSUPPORTED。未知contract400，不静默降级成功。Q1须串行扩展HTTP受控query白名单、Wire/decoder/context并测试旧P1 v1请求不变；不得直接给旧v1严格decoder发送新enum。dual_reality仍等待完整旅程专项后另审，不因setup可用自动开启。

## 节点控制扩展与材料所有权

新增独立协商子协议提案 `meshstrata.control.v2.setup-v1`，通过当前WebSocket标准子协议选择确认；节点只在Controller明确选中它后发送新增字段。基础v2、v2.observation-status与v1字节/schema保持原样，旧strict端不接收setup消息。新扩展覆盖既有observation-status语义，再添加严格typed envelope；未协商则CLI/HTTP显示SETUP_UNSUPPORTED，不偷偷发给旧端。

新增消息 `setup_report` / `setup_receipt`（尚未实现）：保留现有 `{version:2,type,message_id,node_id,sent_at,session_id}`，分别携带单一 `setup_report` / `setup_receipt`；不得混入command/result/hello/observation。report字段固定为 `{contract,plan:Pin,report:Pin,node_revision,approved_choices_digest,reality:{material:MaterialRef,pubkey,short_ids},endpoint_public,approved_dns,approved_sockets,topology_digest,canary,created_at}`。receipt为 `{contract,plan:Pin,report:Pin,state:'accepted'|'rejected',code?}`。没有私钥、宿主路径、PEM、用户名密码、安装token或任意JSON/YAML。short-id不作为管理凭据；X25519公钥必须与节点本地保存的私钥对应。消息有1MiB现有上限，列表使用现有更小限制，拒绝重复字段/无效Pin/过期计划。

控制认证：节点mTLS绑定node_id，Controller生成的当前session_id绑定连接；计划归属该node且未过期，报告node_revision和Controller实际一致。Node端把公共报告和原report Pin保存在自身检查点/outbox，断线后可在**新认证session**重新包同一公共report；只有匹配plan+report的receipt才清除待发，旧连接迟到receipt无效。Controller按node+plan+report digest持久去重，同Pin异体拒绝；并发新计划使旧报告stale，不覆盖新计划。报告接受只等于公共元数据已登记，既不等于Applied/Verified，也不批准超出本地allowlist的准备。

Node本地生成X25519，0700父目录/0600文件，原子落盘/fsync。重复setup、重启、重复token输入不重置身份/私钥；显式材料轮换是后续单独操作。安装器根据用户认可计划与本机实际接口生成批准配置，先核验mesh/control/API/TUN/fake-IP/本地服务保护拓扑、实际canary和端口冲突；不能为通过loop检查清空保护列表。文件已存在但格式/用途/公钥不匹配则失败，不覆盖。若持久化需数据库，Q1只提真实下一槽012并由唯一共享写者审阅安装；001–011冻结，不预装013–021。

## 可信产物与一条命令

新增普通CLI提案 `meshstrata-agent setup -config <local-config> -input-stdin`，由受信安装器调用，不要求用户调用底层enroll/import/prepare多个命令。stdin是一份有界（≤256KiB）页面生成的BootstrapInput：`{contract,release_id,manifest_sha256,controller_origin,web_ca_pem,control_ca_pem,node_id,enrollment_token,plan:SetupPlanWire}`。安装器TTY隐藏读入/或受限stdin，清零可变缓冲；不将token放argv/env/URL/日志/命令history/临时世界可读文件。浏览器仅保留当次复制输入，完成/关闭/离页/登出清空。

新增静态公开下载提案：`GET /install/v1/releases/{release_id}/manifest.json`、`GET .../installer.sh`、manifest列出的固定artifact路径。只服务经过发布审核的固定文件，不接受任意URL/路径代理，不含token。manifest固定schema版本、产品完整commit、两CLI/锁定Mihomo的OS/arch/hash、安装器摘要、签名及内嵌验证公钥key-id；拒绝redirect和未知签名/平台，不从Controller动态提供的任意key信任自己。

页面生成的**非敏感**单次安装命令下载到私有目录，逐项验证固定manifest/签名/hash后才执行安装器；不能`curl | sudo sh`。具体shell模板由Q1按现有支持工具验证，须无管道执行未验证内容；本轮不输出不可执行的假命令。公开TLS使用系统受信CA；私有CA模式必须先通过用户认可指纹/离线包建立完整CA信任，禁止skip-verify、只凭服务端同时返回的指纹或未校验curl获取CA自举。命令随后提示粘贴页面生成的一次性输入（无需用户手写JSON，隐藏TTY不进shell历史），再执行整个setup。B17归并此入口及正式systemd/OpenRC服务；若实现改用安全文件描述符，仍须满足一次粘贴、秘密隔离与受信来源。

安装阶段状态：verified_artifacts → identity → local_material → approved_policy → runtime → report → receipt。每阶段失败退出码非0、只输出阶段/稳定code及公开node/plan ID；同一输入可继续未完成阶段。enrollment token消费后重跑复用持久mTLS身份，不再消费旧token；失效且未持有身份时页面显式重发。不得下载/覆盖既有Mihomo实例；目录、Unix socket、监听与服务名独立。不同plan须重新核对本地批准；不得用无交互自动批准替代用户确认。安装器成功表示本机准备及报告receipt，不称线路发布成功。

## B09/B10/B11 与最小验收

B09取setup-plan/材料，显式复制输入/命令，跟踪状态、apply、observe、当前准备。B10只消费ready的两份 `PreparedRealityHop` 与 `DualRealityChoices`，两hop均vless、既有渲染锁定Vision；已有手工批准且准备好的节点可继续走现有API，但缺公钥公共投影时不能从demo/seeds补。Node Default由B10真实创建/复用target Pin和单MATCH policy Pin；不清空egress。B11真实POST默认Profile `MATCH,All-Proxies`并使用返回Pin，DNS必须有明确配置来源，保留默认tun；不覆写已有用户规则。

Q1最小测试：两OS clean install与重复执行/每阶段中断恢复；信任/签名/hash错拒绝；token过期/已消费恢复；私钥生成与幂等/权限/公钥对应；协商旧端拒绝/新端成功；跨node/session/旧plan/异体report拒绝；原mutation重放/真实409/依赖保护；公开DTO/日志/浏览器storage无秘密；当前观察与过期失效；错误SNI/key/short-id的实际握手失败。最终“双REALITY快速旅程”仍交I04/T04及专项验证，不把Q1单测当国内网络或抗识别验收。

独占提案：Q1唯一串行共享写者持有 `agent/internal/agent/setup*.go`、`agent/cmd/main.go`、`internal/control/setup*.go`、`internal/config`必要字段、两端control的协商接线、`controller/internal/business/setup*.go`及secure注册、`controller/api`、必要SQL/生成项、新 `scripts/install`最小入口和 `packaging/{systemd,openrc}`必要服务（B17后归并）、`data/quick-setup.ts`、本任务交付记录。先审具体文件清单，禁止B09/B10/B11碰这些共享路径。Q1可与B10、B11并行，B09核心快速setup等Q1必要接口落地后再接；最多三个业务聊天，统一Git/生成/构建仍归集成。若B10/B11提出共享变更，由Q1/集成串行审核归并，不直接跨目录修改。
