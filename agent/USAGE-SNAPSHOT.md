# 按需订阅用量快照

管理员入口为 `POST /api/v1/subscriptions/{subscription_id}/usage/query`，请求体只含 `request_id`。完整 HTTP 契约见 [Controller API](../controller/api/CONTRACT.md#b16-订阅-query-usage活跃连接快照) 与 [OpenAPI](../controller/api/openapi.json)。该接口显示当前活跃代理连接数及这些连接从建立以来传输的字节；连接关闭后记录消失，历史上传、下载及累计连接建立次数均不可用。空闲不采样，不新增监听端口、逐请求记录或后台轮询。

Controller 从自己的当前订阅 desired revision 解析 ENTRY 节点、entry、identity、generation 和 route pin，按节点合并后经认证控制通道查询；请求者不能指定节点、listener 或文件路径。显式协商 `.resources-v1[.logs-v1].usage-v1` 扩展，旧 Agent 不支持时该条目不可用。节点、连接 session、内部一次性 wire ID 和全部身份代际严格匹配；取消/断线/超时后迟到结果不能用于后来查询。控制帧结构见 [control-usage.schema.json](../controller/api/control-usage.schema.json)。

Agent Runtime 在激活/恢复共用的 gate 内，核对当前 Applied/Candidate、Verified/Startup、受信 artifact/effective digest 和当前授权过滤结果；读取前后再次核对受管进程、checkpoint、撤销 epoch 和授权集合。checkpoint 的时钟推进和回执确认可改变 CAS revision，本身不代表运行身份改变，不能单凭该 revision 误拒。已到期/撤销/未确认/代际不匹配的入口不补零；只有当前可信 listener 的完整空快照才为零。

固定 Mihomo 使用入口独立的 `inboundName -> listener_id` 映射；SS2022 没有通用 inboundUser 身份值，不能依赖它。共享中继/出口的内部 listener 没有订阅身份，不能汇入订阅总量。Agent 仅在内存保留有限计数投影，本地聚合后返回，不输出连接 UUID、目的地址、域名、凭据或进程信息。未知 listener 使本次范围不可证明，不猜测归属。

当前采样实现限 Linux 受管内核 Unix API；对同一请求连接使用 SO_PEERCRED 核对实际内核 PID，读取前后核对进程 start time，校验配置和锁定文件。TCP-only API 无法提供相同归属证明，返回不可用。内核响应沿既有大小上限（默认1MiB），最多4096个当前连接；超出上限或字段缺失/损坏不会转换成0。所有字节和计数用规范 uint64 十进制字符串传输，溢出不可用，禁止浮点中转。

单次 HTTP 最多10秒，最多64个条目、4个节点 worker；全局最多8个订阅查询和8个节点读取，每节点最多一个在途读取。节点读取最多8秒。HTTP中止会取消节点等待并发出精确取消，Agent也有绝对截止时间。每个订阅新请求最少间隔2秒；API request ID 内存回执最多128个/10分钟。同一完成ID返回原时间，不重新采样；取消或失败ID不能自动复用。Controller重启丢弃短期结果，不持久化为账本。

部分覆盖保留逐条结果，`totals=null`；离线、旧 Agent、未知绑定都是缺失，不是0。全部覆盖时总量只在各 ENTRY 计一次。不同节点在本次有界窗口内分别采样，不保证跨节点原子瞬时视图。

开发验证入口（要求显式指定锁定内核和自有 network namespace）：

```sh
I03_MIHOMO_BINARY=/absolute/path/to/pinned/mihomo \
  go test -mod=readonly ./agent/internal/runtime -run TestRealUsageTwoEntriesSharedThreeHop -count=1 -v
python3 -B agent/integration/usage-snapshot/local.py \
  --controller /absolute/path/to/controller --agent /absolute/path/to/agent \
  --mihomo /absolute/path/to/pinned/mihomo --ui-manifest /absolute/path/to/frontend-manifest.json \
  --run /tmp/NEW-PRIVATE-RUN
```

上面两个入口均应在自有 `unshare --net` 且已启用 loopback 的环境中执行；不得进入已有部署或其他任务的命名空间。Go真实内核用例覆盖共享三跳后缀的两入口，Python冒烟用正常 CLI/API 创建两份同线路订阅、真实客户端连接、完整空/活跃/关闭/断线，以及实际 served UI 资产校验。其余协议、UDP、完整默认TUN/DNS和公网条件不由该冒烟声称通过；组合页面独立验收使用同批固定角色和UI字节。
