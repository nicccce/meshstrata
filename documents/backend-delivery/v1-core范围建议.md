# v1-core 范围：快速配置与双 REALITY 国内中转

> 2026-11-26 I04-P1复核：本文件保留P0规划上下文，当前实现/共享接口以[I04-P1](I04-P1.md)和[正式阶段4交接](阶段4交接.md)为准；自动安装/REALITY公开准备仍待[I04-Q1](I04-Q1-spec.md)，全局live未启用。用户已明确客户端平台不重要：首版门槛是标准HTTPS完整订阅由记录实际版本/模式的Mihomo加载并真实转发，不要求先选GUI品牌/OS或GUI原生URL导入。现有v1.19.33证据为明确内核/显式代理模式，不能推及任意旧版或全部OS的TUN。保留生成默认TUN，平台TUN覆盖单列；不再把客户端选择当开发阻塞。T03-R06 A完整历史通过；D回收到新Pin24.486572秒后Unix peer取证断言失败且实际peer未保存，完整共享末段和持续出口故障后原意向恢复未验，旧fail不改pass。


2026-11-25（Asia/Shanghai）。用户已确认核心优先：“能够快速配置我的代理，同时能适配至少一个特征安全的协议来做国内跳转”，并确认**客户端→国内中转机、国内中转机→境外出口机两段都需要支持**。因此首要旅程收敛为：添加国内/境外节点→选择固定二节点线路→两段VLESS/REALITY/Vision→发布→复制标准订阅→客户端实际导入转发。可选直达境外出口作为同一流程的简化路径。

**本文件仍是实施草案，不是实现/验收报告。** 核心方向及frp/自动证书/IPinfo/测速推荐/本地配对/高级统计后移已确认；默认TUN保持；客户端平台不作为阻塞，不把未验功能改为已交付。代码/证据基线见[I04-P0](I04-P0.md)，前端实施见[阶段4交接草案](阶段4交接-草案.md)。原[产品设计](../Meshstrata_产品设计_v1.0.md)第4节及[完整剩余流程](../Meshstrata_剩余开发流程_v1.0.md)保留，复杂规则和高级设置先安全默认/高级入口，并不删除已有代码。

## 为什么首选现有 VLESS / REALITY / Vision

项目当前`internal/mihomo/config.go`的VLESS入站用户设置`xtls-rprx-vision`并绑定REALITY材料；`internal/mihomo/routeconfig/config.go:nextProxy`的VLESS下一跳设置TLS、TCP、相同flow、servername、`client-fingerprint: chrome`、REALITY public-key/short-id。`controller/internal/clientconfig/builder.go`生成客户端第一段，亦写入Vision、chrome、REALITY公钥/short-id且`skip-cert-verify:false`；不能只检查入口而遗漏国内到境外的下一跳。

官方[VLESS字段](https://wiki.metacubex.one/config/proxies/vless/)和[TLS/REALITY字段](https://wiki.metacubex.one/en/config/proxies/tls/)说明了Vision、客户端指纹、公钥和short-id的配置关系；[REALITY项目说明](https://github.com/XTLS/REALITY/blob/main/README.en.md)给出其TLS相关设计目标。这里据项目已有实现**推荐**该组合，不宣称绝对不可识别、保证不封或已实证国内可用。官方当前页面可能包含新字段，不能直接搬进锁定Mihomo v1.19.33；不新增Xray、不换核，不照抄示例关闭证书校验。

`agent/internal/runtime/real_protocols_v2_test.go:TestRealV2NextHopProtocols`有VLESS下一跳实核用例，历史[T03](T03.md)有VLESS入口和混合三跳证据；这些不等于连续两段均VLESS/REALITY的用户旅程通过。后续另做双REALITY专项：两段参数/真实认证转发、错误公钥/short-id/SNI、撤销隔离、恢复、普通订阅原生导入及实际国内路径。当前T03-R06仅补既定A/D，不追加此项。

## 建议保留的核心闭环

| 必保留项 | 核心版可 review 的交付要求 | 当前事实 |
| --- | --- | --- |
| 单管理员与节点信任 | HTTPS、真实会话/退出/改密码、Origin/CSRF；本地可信初始化；一次性token、mTLS入网/续期/撤销；node/control/proxy地址分离 | B01/B02已实现；浏览器仍demo，正式安装接入未交付 |
| 国内中转两段保护 | 首先交付客户端→国内VLESS/REALITY/Vision→境外VLESS/REALITY/Vision，完整Pin、真实认证与转发；可选直达出口 | 已有各段实现与单段/混合链证据；连续双REALITY及真实国内网络仍待专项验收 |
| 已有高级协议/多跳 | 保留SS2022、Trojan/TLS、Hy2及已有任意固定路径能力；不重写、不删代码 | 四协议全组合和额外三节点新页面流程不再作为首版新增工作；既有回归/正确性要求继续保持 |
| 安全默认及高级规则/出口 | 最短流程先用明确的境外Node Default与安全默认Profile；保留HTTP CONNECT、SOCKS5及有序CIDR/MATCH、Profile/DomainSet、完整配置/provider实现，复杂编辑可先高级/禁用 | 已有实现与实测不轻率删除；匹配目标失败不回退、非空select、唯一MATCH、DNS正确性继续必需 |
| 订阅隔离和生命周期 | subscription×route独立身份、有效期、续期新代次、撤销/删除；Copy URL普通HTTPS能力链接、刷新再复制、旧链接失效，下载token与代理身份独立 | B08已实现，CLI完整HTTPS下载后由Mihomo加载有证据；标准HTTPS完整订阅已有明确内核加载/转发证据；真实浏览器与完整首版旅程仍待验，GUI原生URL不是必需门槛 |
| 快速准备与可解释错误 | 每台节点复制一条安全安装/入网命令，材料/准备自动化后回到页面；分节点Applied/Verified、task失败、离线Pending、rollback/cleanup，必要受限日志可见 | 一条正式安装命令、节点本地REALITY生成/公开元数据回传、非敏感准备桥接仍缺；不是把多条CLI/JSON手工步骤换成说明就算“快速” |
| Ubuntu与Alpine | Ubuntu/systemd、Alpine/OpenRC均正式支持controller/node/both；独立程序/目录/服务/socket，预编译无Node/Go运行依赖 | 双OS运行目标路径有实证；尚无正式三角色安装/服务验收，不把Alpine降为仅node或测试平台 |
| 可恢复部署 | 可执行安装/重复安装、基础升级校验/失败回退、数据库一致备份及所有必要密钥恢复、恢复后不复活旧身份 | B17/B18未交付；可以先提供受支持的人工命令及操作手册，不能只有计划、源码压缩包或“复制DB即可” |

## 已确认后移方向与可用替代路径

| 后移项 | 核心版入口如何处理 | 替代路径和必须补的实际工作 |
| --- | --- | --- |
| B12 frp反向出口 | 保留设计/页面；live新增Reverse禁用并解释未交付，已有demo可演示；both仍为独立Controller+Agent+Mihomo | 核心用可入站Direct节点。没有公网入站的节点不能冒充支持；普通包不下载/启动frp，也不把reverse_tunnel schema当运行能力 |
| B13 Cloudflare DNS-01自动申请/续证 | 证书自动化入口禁用；管理mTLS的既有自动续期保留，两者不混淆 | 现有`internal/config/config.go:Secure`通过`tls_cert_file/tls_key_file`加载Controller HTTPS；Agent `runtime.materials`按本地材料引用加载TLS/REALITY，解析见`agent/internal/agent/runtime.go`和`agent/internal/authorization/resolver.go`。这是运维文件供给，**没有已实现的导入UI/ACME任务**。B17需给安装材料、权限、SAN/链/有效期/匹配性验证和到期提醒/手工续换步骤；不得靠skip verify或只给指纹忽略CA来替代。浏览器与目标客户端所需信任必须实际建立 |
| B13 IPinfo | 自动查询与批量补全禁用，位置可显示不可用；节点名称/地址足以管理核心线路 | 现有Node PATCH只改name，demo的country/city/manualLocation不是真实API。默认建议核心不承诺位置编辑；若需要手工位置，独立补最小持久化与读取API，不能声称现成 |
| B14测速推荐/浏览器HTTPS参考 | 保留四步向导结构，手工选择固定路径与协议；不显示假RTT/最优排名，缺测为Not Measured | 已实现发布所需的真实认证/小流量验证必须保留；把`Recommend Routes`禁用或明确进入手工选择，不把拓扑候选排序标为实测推荐。强/弱监管偏好可作为用户偏好，但无真实推荐服务不能承诺效果 |
| B15浏览器本地配对/重连与广泛出口检查 | 配对、Apply New/Reconnect、Test Destination/DNS覆盖类操作禁用并保留说明 | 用户手工在锁定客户端更新订阅；可用B06的target当前TCP canary，明确Target-only及TTL，不能称整条线路/DNS/WebRTC检查。已有本地secret内存约束继续保留 |
| B16高级统计/资源历史图表 | Usage/历史资源无数据时Not Queried/Unavailable，不能0填充、不能把活跃快照当累计 | 精简B16仍须交付基本任务状态/错误及必要限额日志；若无可靠订阅累计来源可以明确Unavailable，不为做曲线连续上传或采集浏览历史 |
| 非核心容量/100+分页积压/断电扩展矩阵 | 记录延期和实际规模/上限 | 用户已授权延期；基础分页不能截断冒充全量，正常重启/持久恢复/撤销不复活仍是必需项。原T02 partial/interrupted和受保护草稿不重试、改名重建或追认 |

上表落实用户已确认的核心优先方向；不删除已有后端实现或UI设计，不自动从原完整v1清单移除未验项目。复杂规则编辑、丰富Overview和全Settings先不阻断最短旅程，安全默认的值、来源和限制必须可查看。

## “快速”的核心必要差距

现有普通CLI为Controller的`prepare-local/initialize-admin`和Agent的`enroll/prepare-runtime/import-materials`（`controller/cmd/main.go`、`agent/cmd/main.go`）。`agent/internal/agent/materials.go:ImportMaterials`只接受本地stdin导入已有材料，并不自动生成节点REALITY身份；当前安装向导仍是注释预览。现有测试依赖配置JSON、材料导入、准备CAS、显式观察，不能称现成的一键节点准备。

最小新增自动化由I04-P1冻结，再由一个串行后端/CLI小接线批次实施，不能让三个前端各造方案：

1. 验证来源/摘要的安装入口，每节点一条可复制命令；完整CA信任先于token发送，敏感token以安全stdin/受限临时文件注入，不放URL、日志、持久草稿或进程参数；命令失败能继续同一节点身份，重新发token有明确到期语义。正式installer仍由B17归并，不复用测试助手当安装器。
2. 节点本地生成并以0700目录/0600文件保管REALITY X25519私钥，重复安装不随意轮换；仅公开公钥、short-id、材料公开引用及准备状态，经认证通道上报。前端和Controller普通DTO不接收节点私钥；不能把“导入私钥JSON”当用户默认操作。管理mTLS与REALITY用途隔离。
3. 用户显式填写/认可握手目标host:port、SNI、代理接入地址与端口范围；对目标的适配和连通性做有界验证，公开公钥/short-id与本地材料对应并进行真实握手。两台节点分别配置，不能将同一公网IP或test.local测试材料当正式默认；不暗选第三方目标或扫描全网。
4. 后端/本地CLI统一生成规范组件Pin，建立安全公开的准备草稿→本地批准→观察→可发布状态。现有`PUT preparation`只选择已本地批准内容，不能取消allowlist/topology/canary保护来图快。需要新增认证公开元数据/受限准备流程或扩展控制消息时，先由串行集成审契约与兼容性，不由页面生成私钥或猜Pin。
5. B09消费准备状态和公开元数据，B10自动填入两个hop的node_config/DNS/REALITY公共字段并锁定两段协议，用户只需选节点/名称、审阅影响后发布。B11使用安全默认Profile、有效期、Copy URL，保留高级配置入口但不要求先学完整规则编辑。

这些是**尚未实现的核心缺口**；可先做已准备节点的页面读取及路线接入，但完整“快速配置”验收必须覆盖干净机器安装到页面可发布，不把专家手工准备的演示当完成。

## 网络与客户端首发边界

| 能力 | 原产品要求 | 已实现/实测边界 | 建议核心首发约束及待决策 |
| --- | --- | --- | --- |
| IPv4业务TCP | 默认网页/API场景，固定线路与解析正确 | T03-R05固定IPv4/TUN-off、受控test.local映射及真实TCP业务有证据 | 保留并补真实域名常规解析测试；不是仅IP回显或hosts映射通过即可上线 |
| Hy2外层UDP | 四协议之一，不等于开放应用UDP | C同号SS TCP/Hy2 UDP及真实转发通过，SS显式udp=false | 保留现有高级能力，核心默认双VLESS/TCP不再新增Hy2组合流程；不删除Hy2实现或把已有UDP证据混称应用UDP |
| 应用业务UDP | 原默认显式REJECT，高级开启要全路径/DNS验证 | 当前V2业务UDP未验，node准备拒IPv6；有UDP守卫与能力字段不代表可开启 | 核心只开放业务TCP，明确拒绝应用UDP，不开未验能力；默认拒绝本身必须实测，不能因外层QUIC通过就勾Verified |
| IPv6 | 原默认IPv4，`ipv6:false`不等于防旁路；可选IPv6须端到端验证 | 当前管理准备`prepareNode`拒DNS.IPv6，IPv6客户端覆盖未验；通配/双栈冲突仍是资源正确性要求 | 首发不宣称IPv6业务可用；对支持客户端明确IPv6接管/拒绝或Limited Coverage。若实测存在绕过但声称全覆盖则不放行；不能省去必要绑定冲突检查 |
| 常规DNS | 节点级Target DNS、目标/节点域名/bootstrap分开；域名规则推导客户端DNS组，无启动循环，TLS校验 | B07生成与本地检查存在；跨机当前主要用显式映射，公网/三层真实DNS链未验 | **必须补**默认境外出口下正常域名、代理服务器域名、加密DNS启动、失效拒绝的实际路径证据。若开放多个出口的域名分流，再补各组解析路径；复杂多出口编辑不阻断最短旅程，常规解析正确性不能省 |
| 复杂DNS/IP分流 | 不承诺每线路独立服务端DNS；外部代理可二次解析，IP分流不保证DNS与最终公网出口相同 | 代码支持节点统一DNS/规则及HTTP/SOCKS策略；真实广泛覆盖未验 | 可先声明不承诺任意进程/IP/端口规则均能推导DNS出口、不承诺外部代理二次解析IP锁定。不删现有有序规则；未验的复杂组合分项限制，不静默DIRECT fallback |
| 默认TUN/fake-IP | 原默认完整配置TUN+fake-IP，System Proxy仅Limited Coverage | 生成代码有默认TUN，T03只做`-t`；真实宿主路由/DNS接管未验 | **保留生成默认TUN选项**。普通完整订阅/明确内核模式可先验，平台TUN/DNS/IPv6旁路覆盖分列，不用未验TUN阻塞普通内核加载转发，也不将默认暗改system_proxy；未验平台不承诺全覆盖 |
| 标准订阅URL | Copy URL无需自定义Header即可导入完整配置，刷新仍可复制 | CLI通过正常HTTPS校验下载完整配置再加载；不是GUI原生URL导入 | 核心以标准HTTPS完整订阅、记录实际Mihomo版本/模式和信任方式的加载/转发及失效检查为门槛；不要求先指定GUI品牌/OS或GUI原生URL导入。单纯curl或-t仍不能代替加载转发，平台TUN覆盖分列 |
| 指定网卡出口 | 原支持已有接口绑定，验证权限/路由/回环 | API类型/渲染已实现；指定接口真机未验且无接口列表API | 可先live禁用新建interface目标，保留已实现类型与后续验收；HTTP/SOCKS5/Node Default不受此项阻断。若核心要开放interface，先补目标平台真实绑定/失败无回退证据 |

核心优先与两段保护已确认，不再反复问范围。下一步按已验证Mihomo版本/明确模式及实际国内节点网络安排专项测试；不再向用户询问GUI客户端，主协调可结合已有环境收敛，不能推断用户已同意只提供显式代理。无该信息时继续源码/adapter工作，真实国内可用性保持未验。TLS验证、规则生成、身份隔离不因范围选择降低。

## 不能降级成可选增强的正确性

- 凭据、身份、节点权限及不同订阅隔离；到期/撤销旧链接与旧入口拒绝；token重置不轮换代理身份。
- 合法CAS与幂等；旧用户Pin需明确重新review；HTTP丢响应只重放同请求/键，不自动升级Pin或创建新发布意向。
- Pending/Failed/Applied/Verified/rollback/cleanup分别展示；离线节点无假确认。端口无活跃引用且真实清理确认后才回收；历史published不等于当前占用。
- 已匹配出口失败、DNS失败、空组、未支持UDP不能静默落入DIRECT/COMPATIBLE。TLS/CA/SAN验证不能关闭。
- 正常持久恢复、回滚/重连不能复活撤销/到期身份或退休link；数据、密钥、墓碑及原任务恢复有执行证据。
- Alpine正式支持；不能只验Ubuntu或只验Alpine node来签双平台三角色。

尚待测的基础正确性必须继续测或明确阻断对应功能，不因为改叫“核心版”而变成延期可选。

## 拆掉扩展依赖后的安装/升级设计提案

这是B17/B18的输入，当前没有该manifest或安装器实现。两项先串行冻结共同格式，不修改001–011，不因迁移槽预留生成012–021占位。

1. manifest按角色列必需artifact：controller→Controller（含前端）；node→Agent+锁定Mihomo；both→三者及可信本地入网编排。每项固定版本、OS/架构、摘要/来源验证、配置/状态格式兼容矩阵。保留frp为可选组件段，核心产物可不包含该段。
2. 默认能力清单明确`reverse_tunnel=false`、自动证书/位置/测量/本地配对未交付。用户显式选reverse时，若模块缺失，**在写状态/安装前报不支持**；不隐式补装frp，不用空文件通过校验。未启用reverse时不要求frp二进制、证书、服务模板或B12数据库对象。
3. B13缺席时Controller HTTPS和节点TLS/REALITY走本地受限材料步骤；验证路径、权限、证书链/SAN/有效期和公私匹配。材料不进入普通manifest、日志或UI草稿；本地allowlist、topology、canary和审阅的非敏感准备包作为明确安装输入。自动续换未交付则操作手册列可执行更换/验证流程。
4. 安装分预检→写独立目录→可信初始化/入网→平台服务启用→健康/控制/业务分层确认；失败保留已完成阶段并可复试，不重置CA/重复入网。Ubuntu和Alpine分别用systemd/OpenRC，服务生命周期互不联动，不覆盖原Mihomo。
5. 基础升级可由管理员手动发起：验证manifest/版本兼容，独占组件升级锁，备份一致状态和密钥，再原子切换受支持版本；失败保留旧二进制与状态。涉及不可逆数据库变化不能只换旧binary宣称回滚，必须验证恢复路径。明确V1/V2配对，不混用不兼容端。
6. 备份范围至少含Controller一致SQLite/CA及Cipher key版本、Agent身份/材料及独立checkpoint加密所需密钥/墓碑、相关配置和已验证兼容产物索引；恢复过程先过滤撤销到期再转发。实际清单以B18逐文件/用途审计为准，不复制运行中的DB文件冒充一致备份。加密备份的解密资料必须可另行恢复。
7. 核心T07按两OS的三角色验安装、重复安装、独立停止/重启、日志限额、升级失败/回退、备份恢复；可选frp生命周期待B12正式开启后补。不能把“不安装frp”的核心通过追认原完整T07全通过。

## 原完整 v1 后续清单及恢复依赖

| 保留工作 | 依赖与增量交付 | 后续验收 |
| --- | --- | --- |
| B12 frp | B02身份、B04/B05编排、B06路径、B17/B18可选组件manifest；先固定版本/授权机制，再做两端生命周期 | T05两端mTLS、逐节点映射授权/撤销、只回环、离线/重连/引用真实释放；T07补frps/frpc |
| B13证书与位置 | B01安全凭据、B02本地CSR/材料、B04发布；B09仅交接UI增量 | Cloudflare真实签发/续期与手工导入、IPinfo不覆盖手工位置；缺真实域名/凭据记Blocked |
| B14测量/推荐 | B02/B03/B06；浏览器HTTPS依赖可被信任的证书（可手工供给，也可B13），不必硬等Cloudflare品牌实现 | T06口径/采样/缓存/取消/CORS/TAO、无后台扫描，null不为0，不据测量自动改线 |
| B15配对/完整检查 | B06/B07、B14方法/范围；本地Mihomo独立浏览器访问，不上传secret | Test Destination/规则/DNS/IP/IPv6/UDP范围独立；人工更新、新连接、立即重连分别验 |
| B16剩余观察 | 核心基本日志后，补入口一次计量/覆盖期/重置及按需资源采样 | 指标可靠来源、Unavailable、低磁盘轮转、stdout/监督器同限额；不新增持续历史图表的无需求采集 |
| 客户端/网络剩余项 | 默认TUN选项保留；平台TUN覆盖、IPv6可选方案、业务UDP高级开启、interface出口及更广GUI/OS矩阵分列 | 普通配置/明确内核模式可先验；平台TUN/DNS/旁路与核心退出行为按实际平台分项补证；未执行不写Verified |
| 完整B17/B18/T08 | 扩展能力和产物稳定后，合并各模块兼容/升级/恢复矩阵 | 从干净安装与恢复库逐产品第4节验收，保留原T02和T03历史结果；仅全部必需项实证通过才签完整v1 |

核心短路径为既定T03补证→I04-P1（含快速准备契约）→串行最小后端/CLI桥接与B09/B10/B11按冻结接口实施→I04/T04及双REALITY专项→精简B16与B17/B18→干净安装/恢复后的核心验收。安装脚本和节点材料自动化应前置给B09复用，再由B17归并正式双平台服务。批次以可review产物/风险推进；不虚报工期，不将后移扩展当成已删需求。
