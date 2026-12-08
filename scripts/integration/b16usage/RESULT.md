# 2026-12-08 订阅用量真实组合验收

**本轮范围通过。** 使用真实 Controller、两个受管 Agent、冻结 Mihomo 和 Controller 实际内嵌的正式编译页面完成8阶段。未用模拟响应或合成订阅映射代替产品链路。机器摘要见 [evidence.json](evidence.json)，可复跑入口见 [README.md](README.md)。

## 实际候选和交付边界

| 对象 | 实际 SHA256 |
| --- | --- |
| Controller /proc/PID/exe | `dcea6473f3776fdfeaa5a3903802252bd75d9cd5b4d124185c33dc3cbefbb993` |
| 两个 Agent /proc/PID/exe | `c50b02938c0188cd1ae6aec51b6bc9cf52cb0f19d6bb1927ab8f51e155514aca` |
| Mihomo v1.19.33 /实际进程及Unix peer | `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa` |
| 实际 HTTPS index.html | `caefd24e155d973096085d695370cdf49f088a8189b41755a96578f6f20945ba` |
| 前端完整146文件清单 | `a098f0632a88e90e48b277f154090ead66c2906511afbcc23fe3afa903501c42` |
| 本次API约定快照 | `d1014a0fb1f04aab2a2213f16891bc581e8a1a5ce6b327233a84f3c6354fce14` |

两方 ready 交接明确后启动，角色、清单和全部146文件均独立重算。每个浏览器实际加载26个资源文件及index，逐响应核对摘要；使用本地受信测试CA/SPKI和HTTPS透传真实内嵌页面/API，没有替换页面或mock。Controller/Agent版本命令均为 `dev / unknown / unknown`，因此以上摘要标识实际候选；**这是未签名开发组合的行为验收，不是冻结签名介质或安装入口签收。**

## 真实结果

A/B共用双节点线路R，拥有真实且独立的entry、listener、identity及generation。A另有合法单节点线路D，其入口同时是R的出口。普通API建立对象和发布，真实工作任务confirmed，匿名HTTPS下载完整配置。只读数据库审计和公开详情相互核对归属，无SQL写入。使用实际下载的认证材料建立两个真实TCP echo会话。

| 显式页面查询 | 活跃连接 / 上传 / 下载 | 覆盖与断言 |
| --- | --- | --- |
| A初始 | 0 / 0 / 0 | complete；R、D均为真实零 |
| A、B同时活跃，查询A | 1 / 65,536 B / 65,536 B | complete；D保持0，内部/出口流量未重复计数 |
| 同时活跃，查询B | 1 / 32,768 B / 32,768 B | complete；未混入A |
| 只关闭A会话，查询A | 0 / 0 / 0 | complete；连接关闭后从活跃快照消失 |
| 查询仍活跃的B | 1 / 32,768 B / 32,768 B | complete；关闭A未影响B |
| 关闭B会话，查询B | 0 / 0 / 0 | complete；真实零 |
| 实际停止R入口Agent，查询A | R不可用；D为0 | partial；R原因offline、计数null，totals=null |
| 同一离线状态，查询B | 全部不可用 | unavailable / none；计数、采样时间、totals均null |

每阶段均通过管理员正常HTTPS登录、Subscriptions侧栏进入真实详情，**点击一次 Query Usage**；8次共8个同步POST，每次只有request_id和正常CSRF，没有后台Usage轮询或自动重试。产品共10次内核`/connections`读取，恰为各次查询的在线入口节点各一次；B不会额外查询共同出口。

16个页面空闲窗口分别至少3.5秒，既无浏览器Usage请求，也无任何Agent读取`/connections`。观察器只持久化匹配实际Agent线程的读取时间/节点，不保存含本地认证材料的原始syscall。QA的原生参考读数在浏览器启动和空闲窗口前单独执行；它们未冒称产品读数。每次API结果与这些真实内核参考和页面数值相符。

逐条校验原始订阅/revision/desired_revision、entry/node/identity/generation/route pin、十进制uint64字符串、总数与字节数、覆盖、历史null、禁止泄漏的原始metadata字段。补充读取保存的8份响应核对Controller查询时间及每入口实际采样时间顺序，离线采样时间为null。页面查询时间、状态、计数、缺失值及历史不可用均已断言；无页面异常或外部请求。

## 失败保留、收尾和未验项

私有索引 `.local/b16usage/run1` 保留第一次夹具错误：分别创建两个默认出口策略，订阅编译器拒绝歧义；复用同一策略pin后解除。`run2` 保留第二次夹具错误：本地QA客户端将日志级别写为`warn`而非内核支持的`warning`；原始完整订阅检查已通过。两者不记为用量产品失败。

通过记录为 `.local/b16usage/run3`，总耗时200.34秒；每次点击到响应约0.10–1.72秒。本轮未发现用量产品断点。所有自有角色/客户端进程退出，三个运行的自有cgroup均已移除；通过运行无需强杀或容量中止，隔离netns随进程退出销毁。保留私有凭证/数据库/截图及原失败证据，公开文件不包含它们。未安装或替换既有服务，未改宿主DNS/TUN/网络，未执行Git写入。

受控客户端关闭TUN、仅本轮hosts映射test.local到隔离loopback、MATCH显式选择下载的真实R proxy；原始完整TUN配置另经锁定内核语法检查。本结果不覆盖OS TUN、正常DNS、签名包安装、其他协议/平台、外部T04、撤销/恢复等既有矩阵。历史累计用量并非当前内核契约支持项，本轮仅验证它明确返回null，不将活跃快照解释为累计账本。
