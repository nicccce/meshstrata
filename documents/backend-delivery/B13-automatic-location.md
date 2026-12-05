# B13：IPinfo 自动定位

2026-12-05，基于手工元数据 `a1f25c4`。Controller/DB/API/正式中英文页面已接通；真实 IPinfo 供应商凭据联调仍待验。本批没有向 IPinfo 或 Cloudflare 发送用户节点地址，没有重跑安装、双平台或双节点整链。

实现复用既有管理员会话、Origin/CSRF、purpose=`location_api` 的凭据加密、节点身份和独立显示元数据CAS。连续实际迁移014只增加位置服务设置、按IP缓存和节点查询状态；013的手填国家/城市、显式空值、监管、自定义标签均保留。自动写回只推进显示元数据revision，不修改 nodes.revision、updated_at、身份/吊销代次、准备配置或ready证据。已有手填flag始终优先，不提供隐式恢复自动覆盖的动作。

2026-12-05 查阅的当期官方文档：[认证及地址参数](https://ipinfo.io/developers)、[Core API 与 geo.city](https://ipinfo.io/developers/core-api)。采用支持城市的Core/Plus lookup schema；Lite无城市字段，不会被当作城市查询成功。生产固定 `https://api.ipinfo.io/lookup/{ip}`，Bearer头鉴权，不支持自定义provider URL。8秒超时、64KiB响应上限、拒绝重定向和不匹配的返回IP；对鉴权、限流、网络和格式错误返回固定状态码，不向页面或日志透传provider响应。

查询地址只取管理员登记的数字控制公网IP（可附端口）；控制地址不是合格数字公网IP时，使用已经认证的实际控制连接来源公网IP。不会解析节点域名、读取转发头、查询代理域名/私有/保留/文档/多播/转换地址，也不声称这是代理实际出口。IPv4/IPv6规范化后查询；特殊用途地址保守拒绝。

Settings可启用/禁用并替换IPinfo凭据，留空保留已有凭据。凭据不回显、不入草稿或浏览器存储，提交时立即清空；设置独立CAS，未知提交结果需先重新读取，避免自动重发凭据。开启后后台处理注册/入网、已认证来源地址变化、过期与排队任务；按IP持久缓存24小时，自动失败退避10分钟，显式请求可重试。地址不匹配或过期结果不会作为当前自动位置呈现。

节点详情的 Update Location 携带显示元数据revision及当前服务端所选IP；相同幂等key/body重放读取当前结果，不重复排队。202只表示排队/当前状态。数据库事务外请求provider，完成时重新核对地址、显示revision、设置revision和手填flag，晚到结果无法覆盖并发手改或新地址。Controller统一取消并等待定位worker；重启恢复持久queued/pending。页面只等待60秒/40次，可取消，离页/退出停止等待，刷新重读服务端。

正常UI验收路径：登录 → Nodes → 已登记节点 → 自动定位区 → Settings → 填Core/Plus凭据并启用 → 返回详情读取来源、查询IP、状态、缓存时间 → Update Location → 当前结果/错误。Nodes列表可“补全本页节点位置”（当前页最多25个）；API单批上限50，逐节点显示手填保护、无公网IP、排队结果或错误。位置与标签表单继续支持显式清空和并发409后保留草稿/主动重读。中英文和390px布局均有真实页面检查。

定向结果见 [B13-automatic-location-evidence.json](B13-automatic-location-evidence.json)。可重跑入口为 `controller/internal/controller/location_integration_test.go::TestLocationCompiledPages`：需要已有编译页面与固定本地Chromium，设置 `MESHSTRATA_B13_BROWSER=1` 以及新的私有 `MESHSTRATA_B13_OUTPUT`。它创建真实HTTPS Controller组合、SQLite、管理员及本地TLS provider，仅在测试组合中注入transport，将固定官方目的地址改送自有回环服务。产品没有测试provider配置开关。

本地覆盖：缓存共享/到期、按地址失效、并发手改/改址/关闭设置的晚到响应、显式清空/监管/标签保护、429/401/403/重定向/异常响应、设置密文与CAS、请求幂等冲突、持久pending恢复、已认证来源与转发头隔离、013→014无损迁移、正常worker取消；真实ready夹具验证自动与手动修改前后setup响应和批准pins逐字节不变。编译双语页面通过真实认证、Settings密钥保管、Update Location、批量、刷新/重开、手工覆盖和窄屏；另有受控阻塞provider的真实页面场景，停止等待并保存手工字段后再放行晚到响应，仍保留手填。浏览器无外部请求/页面异常。

首个真实服务断点：尚无独立测试Core/Plus凭据，因此未证明真实账号授权、配额、官方网络可达及返回城市字段。下一步应由管理员提供独立测试凭据，明确认可一个专用测试公网IP，在Settings保存后对该专用节点更新位置，核对服务端状态和城市。不要默认使用用户现有节点作外部联调。Cloudflare自动证书仍不属于本批交付。
