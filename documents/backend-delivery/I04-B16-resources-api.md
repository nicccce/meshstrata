# B16：经认证的按需节点资源查询

本地采样器通过现有 mTLS WebSocket 返回同节点、同请求的资源快照。资源查询与
原 `query_status` 执行任务完全分开，不更改节点配置修订、恢复证据、发布/ready、
持久化 outbox 或订阅统计。没有新增监听、数据库迁移或持续采样任务。

## 管理员 API

仅正常安全 Controller 组合提供。GET 使用原管理员 Read guard；POST/DELETE 同时
要求可信 Origin、CSRF 和管理员会话。全部 no-store。不存在/已删除节点返回404。

| 方法/路径（前缀 `/api/v1/nodes/{node_id}`） | 行为 |
| --- | --- |
| `GET /resources` | 读取当前能力、查询和快照，不采样。 |
| `POST /resources/query` | 一次采样，返回202。 |
| `GET /resources?request_id=resq_...` | 精确读取本次查询；非当前ID返回409 `RESOURCE_QUERY_STALE`。 |
| `DELETE /resources/queries/{request_id}` | 精确取消。重复取消当前ID幂等；已完成不抹掉快照；旧ID不影响新查询。 |

请求示例（合成ID）：

```json
{"request_id":"resq_0123456789abcdef0123456789abcdef","window_ms":1000}
```

window_ms 省略时1000，整数250–5000。null、未知字段、重复JSON键和路径/命令参数
均拒绝。同一保留ID/参数不再采样；同ID不同参数409 `RESOURCE_REQUEST_CONFLICT`，
已替换/取消ID409 `RESOURCE_QUERY_STALE`。未知ID的取消也保留短期墓碑，防止取消
先到、POST后到仍启动；非当前ID取消的响应仍是409。

每节点1个在途请求，不同ID并发返回409 `RESOURCE_BUSY`。全局8个在途查询，
最多保留128个节点记录；容量不足503 `RESOURCE_CAPACITY`。同节点新查询起点
至少间隔2秒，否则429 `RESOURCE_RATE_LIMIT`，Retry-After:2。终态闲置10分钟后
惰性回收，保留最近64个旧/取消ID；Controller重启丢弃这份短期内存态。

POST离线409 `RESOURCE_OFFLINE`，旧/未协商Agent为501 `RESOURCE_UNSUPPORTED`；
不向旧Agent发旧任务做替代。旧Controller缺少本API，前端应按功能不可用处理。
保留ID的幂等回执优先于当前连接状态，只返回原查询而不重新发送；离线拒绝针对新请求。
GET的 `connection` 为 online/offline，`capability` 为 supported/unsupported/offline。
离线时可读上次完成快照，但必须连同时间及离线状态展示，不称为当前值。

DTO（合成示例，未发起查询）：

```json
{"contract":"meshstrata.node.resources.v1","node_id":"node_0123456789abcdef0123456789abcdef","connection":"online","capability":"supported","query":null,"snapshot":null}
```

query 含 `id/state/window_ms/requested_at/deadline`，终态另有 `completed_at`，失败可含
`error_code`。pending 后终态为 completed/cancelled/timed_out/disconnected/failed。
每次最多10秒。新查询的snapshot为null；完成时才关联本次快照，取消/断线/超时
不接受迟到结果。客户端应以精确ID有界读取，关闭详情时取消，不在空闲时定时刷新。
POST断开不能保证它尚未被接受，前端应同时用已知request_id发精确取消。

## 数据精度及可见范围

snapshot contract 为 `meshstrata.resources.v1`，保留采样起止、实际单调时间间隔、
内存/磁盘读取时间与明确scope。CPU归一化0–100%，内存使用MemTotal−MemAvailable；
磁盘为Agent state所在文件系统，不是Agent目录占用。网卡为当前网络命名空间
各接口的 bytes/s，不汇总loopback/veth/隧道，不冒充测速、容量或订阅历史用量。

对外所有 `*_bytes` 是规范十进制uint64字符串或null；如
`"9007199254740993"`、`"18446744073709551615"` 不得先变成JavaScript Number。
百分比/速率是有限浮点值。省略本机磁盘路径、原始CPU tick和接口累计字节。
接口名为Linux合法UTF-8可打印名；解码不应额外限制ASCII。最多128个接口，超限时
network不可用，其他有效指标保留。缺失/计数器倒退/接口变化保留null和reason，
有效零增量才显示0。`completed` 不保证所有指标都可用，snapshot可以partial/unavailable。

完整类型与边界见 [资源schema](../../controller/api/resources.schema.json)、
[协商帧schema](../../controller/api/control-resources.schema.json) 和
[OpenAPI](../../controller/api/openapi.json)。原本地CLI的uint64表示不变，详见
[Agent采样说明](../../agent/RESOURCE-SAMPLING.md)。

## 连接及安全边界

在现有v1/v2/observation-status/setup-v1 subprotocol后附加 `.resources-v1`，仅两端
显式支持时选择。v1扩展使用resource_welcome取得Controller session，v2沿用原welcome。
原hello、恢复、观察和setup包不增加未协商字段。新Agent可回退旧Controller，旧
Agent连接新Controller仍为unsupported，不会因资源功能断开或获得业务执行能力。

resource_query/cancel/result严格绑定管理证书节点及当前连接session。Controller为
每次意图生成独立wire nonce，再关联浏览器request_id；旧结果不能覆盖重用浏览器ID
后的新查询。Agent最多一个采样worker，取消和资源结果使用独立有界路径，不阻塞
既有业务worker；数据写入共用WebSocket写锁。采样路径始终来自本机cfg.StateDir。

## 验证与本地交接

协议/Agent控制/Controller控制完整回归，资源HTTP guard/输入回归及vet通过。
真实Controller+新Agent在自有网络命名空间通过普通HTTPS登录、正常入网、一次
采样、重复/冲突/并发/限频、精确取消、cancel-before-start、实际10秒超时、
SIGSTOP/SIGCONT恢复后的新查询及断线终结。原RC4 Agent实际连接后被明确标为
unsupported，仍在线，未走旧query_status降级。未冒称系统服务/转发/订阅或正式UI验收。

实跑也发现旧B16的control_only白名单拒绝公共CLI预先创建的logs目录。本批仅接纳
同UID、0700、逐级不可链接的私有logs目录；陌生runtime状态仍拒绝，正反例通过。
原B16签名字节保留；旧Agent实测选用实际已发的RC4，未伪造旧控制服务。

本机 `.local/b16-resources-backend-ready.json` 记录二进制路径/摘要、构建与实跑日志、
私有UI夹具及来源。它不是公开下载。二进制是当前开发候选，不是新签名RC或原位升级。
可以复跑下述脚本，必须使用新的自有目录；无须另编大型产物：

```sh
unshare --net sh -c 'ip link set lo up; exec python3 -B agent/integration/resource-sample/channel.py --run /OWN_NEW_PRIVATE_RUN'
# 另用 --serve 保持普通私有Controller/Agent夹具供UI验收，receipt给出holder PID。
# 用 nsenter --target HOLDER_PID --net -- COMMAND 进入；不使用 --join-cgroup。
```

夹具凭据仅在0700目录内0600的private-session.json，不放argv/env或交接正文。
SIGTERM holder会按PID启动身份停止自己的子进程。宿主及历史部署从未安装/启停。
