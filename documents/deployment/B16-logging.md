# B16 本地运行日志

Controller 和 Agent 的普通 `run -config …` 使用各自 `state_dir/logs/` 下的 JSON 行日志。默认 `warn`：单文件 5 MiB、最多 4 份含当前、文件长度合计最多 20 MiB、最长 7 天。限额按组件独立计算；同机 `both` 的两个私有状态目录分别限额。数据库、密钥和业务 checkpoint 不属于日志配额。

以下字段直接放在既有 Controller/Agent JSON 的顶层，无需新增初始化步骤：

```json
{
  "log_level": "warn",
  "log_file_bytes": 5242880,
  "log_files": 4,
  "log_total_bytes": 20971520,
  "log_retention_seconds": 604800
}
```

首次在管理页面保存策略前，组件使用本地启动配置，包括已有的显式 `info`、`debug` 或 `error`。`check-config` 只校验配置。管理员在 Settings → Logs 保存后，运行中的 Controller 和支持策略下发的 Agent 应用管理配置。页面分别显示期望策略和组件最近一次实际确认；离线节点重连后同步。Activity → Node Logs 可按需读取所选 Agent 的公开日志。

管理页面的基础级别可选 `error`、`warn`、`info`。排查故障时可启用 1–3600 秒的临时 `debug`，也可提前结束。组件在本机执行到期恢复；关掉页面或断开控制通道不影响到期。保存新的基础策略会结束之前的临时覆盖。[日志设置接口](../../controller/api/CONTRACT.md#b16-settings--logs-与限时-debug)

所有限额必须为正；单文件最多 1 GiB、文件数最多 1024、合计最多 1 TiB、保留时间 1 秒至 3650 天。单条记录另限 16 KiB；超过记录或文件预算的记录被丢弃，并在健康信息中显示原因。实际配置建议至少为一条 JSON 记录保留空间。

## 保留、重启和错误

文件名为 `controller.<创建时刻的 Unix 纳秒>.log` 或 `agent.<创建时刻的 Unix 纳秒>.log`。最新文件为当前文件。普通重启会继续使用未满、未过期的当前文件；首次记录的期限来自文件名，不能由追加 mtime 或服务重启延长。任一大小/文件数/总量条件达到时，先删除最旧的自有日志再创建或写入；过期文件在启动及后台期限检查时清除。新文件会唤醒期限调度，即使服务先前一直无日志。明显来自未来的文件时间戳在时钟回退时保守清除。

目录为 0700，日志为 0600，组件有独立排他日志锁。只管理自身格式的日志文件；不跟随日志符号链接、不接受硬链接、不清理其他文件。文件写满、配额/权限或 I/O 错误不会把记录转存到 stderr、内存队列或另一个文件。部分写入会回退文件长度，之后成功写入会恢复状态。日志问题本身不关闭正常服务；业务数据库或整个状态卷不可写仍可能使对应业务操作失败，不能由日志功能保证其可用。

Controller 的 `/readyz` 和 Agent 既有本地健康接口增加可选 `logging` 信息，例如：

```json
{"state":"degraded","code":"LOG_NO_SPACE","dropped":1}
```

常见代码包括 `LOG_NO_SPACE`、`LOG_FILE_LIMIT`、`LOG_PERMISSION_DENIED`、`LOG_PATH_UNSAFE`、`LOG_RECORD_TOO_LARGE`。丢弃数仅属于本次进程的日志诊断，不是累计流量或持久指标。Agent 可继续使用 `meshstrata-agent healthcheck -config …` 读取。文件写入恢复后状态为 `ready`，本次进程的丢弃数仍保留。

日志只保留公开的任务/节点/请求 ID、修订、错误码、阶段及耗时。一般错误全文、请求 URL/正文、任意嵌套对象、口令/token/私钥字段、原始内核输出不会被序列化。标准 HTTP 错误日志同样经过过滤。既有 setup CLI 的五个公开失败码保留。普通任务的鉴权、响应和持久状态未改变。

## 按需读取组件日志尾部

本机 Go 接口 `logging.TailOf(ctx, logger, maxLines, maxBytes)` 从正在运行的组件 logger 取得文件 writer。调用方指定 1–200 行和 1–65536 字节。Controller 与 Agent 使用各自的 logger。读取跨轮转文件，按写入顺序从旧到新返回。每次只扫描最近的指定字节数，必要时多读一个字节确认行边界。返回的公开记录按 JSON 行编码也受同一字节上限约束。

`records` 包含时间、级别、公开消息以及可用的错误码、阶段、任务、节点和请求 ID。`truncated` 表示行数或字节上限截断了可读范围，`skipped` 记录读取范围内因损坏、格式无效或末尾写入不完整而略过的记录数。空日志返回空数组。读取时重验每个自有文件的身份、权限和链接数，并再次过滤字段。过期文件在后台清理前也会从读取范围排除。在 secure Controller 的 Activity → Logs 中选择节点并提交上限可触发一次 Agent 读取。仅当前已协商日志扩展的节点可提供结果。管理端的状态码和兼容范围见[节点日志接口](../../controller/api/CONTRACT.md#b16-节点-agent-日志尾部)。

## 平台输出

当期 `installer/templates/meshstrata-node.service` 明确使用 `StandardOutput=null` 和 `StandardError=null`；应用内容只写上述受限文件。OpenRC 模板使用 `output_log=/dev/null`、`error_log=/dev/null`，变量由现有 `supervise-daemon` 支持，参见 [OpenRC 的启动脚本](https://github.com/OpenRC/openrc/blob/master/sh/supervise-daemon.sh)。未修改宿主全局 journald 配置，也不读取或清理既有 journal 或其他应用日志。平台自身的服务生命周期消息仍由平台管理。

受管 Mihomo 继续使用已支持的 `silent`、独立私有 API 及丢弃的 stdout/stderr；不新增内核日志文件。其配置检查输出原本也已丢弃。短时协议探针只在内存保留固定长度的认证拒绝标记，不持久化原始输出。必要失败由 Agent 的检查状态和错误码提供。

新模板必须与新版 Agent 一并进入下一份验证、签名的安装候选。不要单独改写已冻结交付包，也不要将模板中的路径替换应用到非 Meshstrata 实例。当前源码只有已接入的 node 服务模板；Controller 普通运行入口同样已接入文件限额，不新增未接线的三角色安装流程。

## 本次验证边界

真实系统为 Ubuntu 26.04.1 LTS / Linux x86_64。单机隔离验证使用实际 Controller/Agent CLI、真实私有文件、生产 JSON logger、独立 Unix/TCP 监听和锁定 Mihomo；没有宿主服务启停或跨机器操作。

- 文件 writer 重放 40 MiB，实测 4×5 MiB = 20 MiB；再启动时仍满足限额。
- 普通 CLI/logger 夹具重放 100000 条真实 JSON：4 个文件，合计 17275921 字节，最大 5242622 字节；SIGKILL 后普通重启继续当前流。
- 子进程真实 `RLIMIT_FSIZE` 触发 EFBIG，验证部分记录回退、健康服务可用、解除限制后恢复；ENOSPC 使用实例级部分写入故障注入，并检查实际文件长度回退。未填满宿主磁盘或修改其他进程资源限制。
- 实际一秒策略验证无请求时的过期清除；完整七天、追加 mtime、重启和时钟回退边界由注入的 writer 测试时钟验证，没有修改宿主时钟。
- 实际 Controller/Agent 健康检查及普通重启通过，三种进程的 stdout/stderr 副本均为 0 字节。重放夹具不是生产 Agent 的业务 API。
- 锁定 Mihomo 实际受管启动及重接管后 fd1/fd2 都为 `/dev/null`、配置为 silent、没有文件日志。没有开启历史多协议或多机矩阵。
- systemd 使用 `systemd-analyze verify` 校验模板；OpenRC 完成 shell/变量静态检查和官方源码核对。本次没有以 systemd/OpenRC 真实服务运行新产物，Alpine/OpenRC 运行仍须在下一部署候选中验证。
