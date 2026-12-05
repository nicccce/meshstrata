# B16：Agent 按需资源快照

设计依据为产品设计 2.2/2.8。第一批交付 Linux Agent 本地调用；后续批已接通
经协商的认证控制通道及 Controller Query Status API，见
[控制面契约](../documents/backend-delivery/I04-B16-resources-api.md)。页面由独立前端线接入。
未增加数据库迁移、资源历史持久化、监听端口或改写已冻结安装包。

```sh
meshstrata-agent sample-resources -config /etc/meshstrata-node/agent.json
```

命令复用既有 `ResultActions`、配置校验和 SIGINT/SIGTERM context。默认等待一秒，
只输出一次 JSON；不要求服务在线，不读取 stdin、不创建或锁定 state、不接触
身份/令牌、Mihomo、健康 socket 或业务连接。中断时退出非零，stdout 不发布半份
快照；既有日志层将取消编码为 `CANCELLED`。正常命令结束后没有采样任务；Agent
启动、健康检查及空闲循环均不触发采样。
配置的 state 目录不存在时磁盘不可用，不创建它或改用另一个文件系统。

本地 Go 入口为 `agent/internal/resources.Sample(ctx, Request)`，请求中的 `DiskPath`
只能由可信本机配置提供。`Window=0` 默认一秒，允许 250ms–5s，越界或非规范绝对
路径返回 `RESOURCE_SAMPLE_INVALID_REQUEST`，不静默调整。读取均有上限；等待可取消，
读取之间也检查 context。没有常驻 ticker、goroutine、监听端口、落盘缓存或流量探测。

## 输出约定

`contract` 为 `meshstrata.agent.resources.v1`。`started_at/finished_at` 是 UTC 请求时间；
`interval.started_at/ended_at/elapsed_ms` 是两批 CPU/网卡计数的实际采样区间。
速率除以实际单调时钟间隔，不能除以请求的一秒；两批读取是顺序读取，不是原子
系统快照。`memory.measured_at`、`disk.measured_at` 分别标记单次读数完成时间。
`requested_window_ms` 是请求的等待时间，实际经过时间可能更长。

`state` 为 `available`、`partial` 或 `unavailable`。某一来源缺失不抹掉其他有效值；
数值不可用时为 JSON `null`，有稳定的 `reason`。**null 不是零**，不要绘制为 0。
网卡结束累计计数仍可能有效，但计数器重置时两个速率均为 null，不能从新计数猜速率。

| 字段 | 单位、范围与含义 |
| --- | --- |
| `cpu.usage_percent` | 0–100%，所有 procfs 可见 CPU 的归一化忙碌比例，非每核 100% 累加。两次总计数差中排除 idle/iowait，guest/guest_nice 不重复累计；steal 包含在非空闲时间内。 |
| `cpu.logical_cpus` | `/proc/stat` 可见逻辑 CPU 数；不是进程 affinity 或 cgroup CPU 配额。拓扑变化、计数倒退（包括 iowait）或没有新 tick 时不猜值。 |
| `memory.*_bytes` | 无符号字节数，`used=MemTotal−MemAvailable`；MemAvailable 是内核估计，缺失时不拿 MemFree 冒充。`used_percent` 为 0–100%。 |
| `disk.path` / `disk.*_bytes` | Agent state 目录所在文件系统的容量，不是 Agent 占用。`total=Blocks×Bsize`、`free=Bfree×Bsize`、`available=Bavail×Bsize`、`used=total−free`；used 不将保留给特权用户的空闲块当作已用。`used_percent=used/total×100`。 |
| `network.interfaces[].rx_bytes/tx_bytes` | 结束时驱动/内核的累计收发字节，含整张接口的其他程序流量；不是订阅账本。 |
| `network.interfaces[].rx_bytes_per_second/tx_bytes_per_second` | `counter_delta / elapsed_seconds`，非负 bytes/s；不是 bit/s、最大带宽、测速或业务吞吐。无增量且计数有效才可返回 0。 |

字节及累计计数使用 uint64，范围为 0–2^64−1；后续接线需保留整数精度，不能将
大计数无条件窄化为 JavaScript Number。百分比/速率是有限浮点数。比例、单位和
来源范围随 contract 固定，`scope` 同时给出机器可读的来源边界。

CPU/内存来自当前 procfs 可见系统，不代表容器 CPU/内存配额或单进程 RSS；磁盘
来自 `statfs`；网络来自当前网络命名空间的 `/proc/net/dev` 与接口 index/name。
包含 loopback/虚拟网卡，**不做跨接口总和**，避免回环、隧道、veth 重复计量。
接口出现、消失、改名、任一方向计数倒退或缺失时，该接口速率不可用；其他接口
可以继续有效。接口 index/name 是本次两端点身份，不是可跨重启持久化的设备 ID。

主要 `reason`：`cpu_counters_unavailable`、`cpu_topology_changed`、`counter_reset`、
`no_cpu_ticks`、`memory_available_unavailable`、`disk_stat_unavailable`、
`network_counters_unavailable`、`interface_appeared/disappeared/changed`、
`interface_counters_unavailable`、`invalid_interval`。格式/溢出也拒绝，不截断或归零。

实现口径参照 [Linux procfs 文档](https://docs.kernel.org/filesystems/proc.html) 的
stat、meminfo、net/dev 描述，以及
[Linux 网络统计文档](https://docs.kernel.org/networking/statistics.html)。设备统计口径
取决于驱动，不对外推算服务商带宽或每订阅历史流量。

## 控制面与 UI 接线

沿现有已认证的 Agent 控制通道，由节点详情打开或 `Query Status` 显式产生一次
请求；可携带请求 ID 与 `window_ms`（默认 1000，250–5000 的整数）。不允许远端
指定 proc 路径、磁盘路径、读取其他文件或任意命令。Agent 从自己的配置取得
`DiskPath`，为请求派生有界 context，返回本 contract 的快照；请求取消、通道断开
或 deadline 传播至 context，不在后台接续采样，不将已取消结果当作成功。

Controller 负责节点身份、请求归属、并发/频率限制、取消和陈旧结果区分；UI 显示
最近成功查询及时间，页面离开取消在途请求，缺失显示不可用，不按定时器持续拉取。
资源控制消息和三个 HTTP 入口现已实现；两端未协商扩展时不发送资源帧。
不使用原 `query_status` 执行任务，也不将快照写入结果 outbox/发布状态。
页面接入与正式 UI 验收由前端/验收会话负责；没有新增数据库列。
资源快照不能推进 route ready，也不能代替节点转发验证或 B13 订阅用量统计。

若执行环境禁止 netlink 枚举或隐藏 procfs，对应来源仍返回不可用；不绕过权限、
不将接口集合错误当成“零流量”。普通部署需允许读取相关内核统计。

## 定向检查

```sh
go test -mod=readonly -count=1 ./agent/internal/resources ./agent/internal/agent -run 'TestSample|TestCPU|TestMemory|TestNetwork|TestWait|TestResource'
go vet -mod=readonly ./agent/internal/resources ./agent/internal/agent ./agent/cmd
go build -mod=readonly -trimpath -buildvcs=false -o /OWN_DIRECTORY/meshstrata-agent ./agent/cmd
```

覆盖实际间隔换算、guest 双计数、重置/溢出、CPU/网卡变化、有效零值、部分缺失、
内存口径、磁盘保留块、取消后不再读数及 null 输出。实机命令和 SIGTERM 检查用
自建的最小配置/目录，证据位于本机 `.local/resource-sample/`，不是公开下载或发布包。

本机最终实跑时间为 2026-12-05 21:19:44–21:19:45（Asia/Shanghai），实际窗口
1001.163514ms：CPU 23.0769%（2 个可见逻辑 CPU），内存 60.9558%，state 所在
文件系统已用 94.6928%；eth0 收/发分别 43387.5180 / 25037.8681 bytes/s。
这些是该次系统/接口观测，不是 Agent 独占资源或带宽能力。

开发版二进制 SHA256：`3cf749e0ab49fe8faba362a64d14fdbce6d5a6e05b17039526978b5df0aec3e7`；
完整快照 `.local/resource-sample/run3/sample.json` SHA256：
`05ad6eb2019de4e7722336f46467a518d4b592ccb678a4cbb74c13f7492304ef`。
SIGTERM 后 0.002001s 返回 exit1/`CANCELLED` 且无快照；空目录/配置未改变，缺失
state 路径未被创建。最初受限沙箱的网络不可用样本另存 run1，未改写为成功。

```sh
python3 -B agent/integration/resource-sample/check.py --binary .local/resource-sample/meshstrata-agent --run .local/resource-sample/NEW_OWN_RUN
```

该检查只读本机统计并使用新建自有目录，不开端口、不生成探测流量、不操作服务。
本批没有重装，也没有把新命令追写进原签名发行包。
