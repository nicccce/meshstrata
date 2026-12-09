# B16 日志策略与限时 debug（修复候选更新于2026-12-09）

生产 secure Controller 提供 Settings → Logs 的基础策略、限时 debug 和节点实际确认。HTTP端点、字段、CAS与错误见 [API契约](../../controller/api/CONTRACT.md#b16-settings--logs-与限时-debug) 及 [OpenAPI](../../controller/api/openapi.json)。Go入口为 `controller/internal/logpolicy`，组件本机执行位于 `internal/logging/managed.go`。

复用 `settings` 的日志列与 revision；015迁移新增显式激活标记、debug截止和有界幂等回执。未显式保存时保留各组件启动配置；保存后管理策略持久化并优先，旧修订/来源不能覆盖本机高水位。基础策略不接受永久debug，PUT清除旧租约。debug以UTC与CLOCK_BOOTTIME双截止约束，同一boot进程重启不续时，跨boot安全结束。页面或控制通道不负责到期恢复。

期望持久化与实际确认分开。Agent协商 `.log-policy-v1` 后报告策略、有效级别、租约截止、到期状态及日志健康；旧Agent明确unsupported。未收到同一认证会话的匹配报告不得确认，离线缓存明确offline。Agent普通 `healthcheck -config ...` 的 `log_policy` 字段可在Controller离线时核验。组件只改变自己的日志流；Mihomo继续silent，现有子进程输出和宿主策略不变。

开发候选的真实CLI/API冒烟验证了：未保存时启动级别保留；全局保存与两端确认；CAS/幂等；实际Controller及Agent文件限额；Agent重启保留基础策略与原debug截止；Controller停机期间Agent到期恢复；Controller重启后不续开已过期debug；重连确认及显式停止。151份实际served UI资产与同批冻结清单逐文件一致。双平台服务/签名包/旧恢复profile和正式浏览器组合验收由对应发布/验收批次完成，不据此声称全量发布。

针对新代码的管理器、协议、认证通道、存储/HTTP用例通过；完整API字段/引用检查（测试链接使用 `-ldflags='-s -w'` 减少临时空间）与vet通过。首轮包含 `controller/internal/controller` 的定向命令在大型测试可执行文件链接时遇到ENOSPC，历史失败记录保留。修复候选改在经批准的独立tmpfs构建后，该包测试已运行通过；其中显式要求浏览器环境的定位测试按原条件跳过。

复跑真实冒烟须在自有网络命名空间、新状态目录中进行，不安装服务或使用旧证据目录：

```sh
unshare --net /bin/sh -c 'ip link set lo up
exec python3 -B agent/integration/log-policy/local.py --controller /absolute/NEW-controller --agent /absolute/NEW-agent --ui-manifest /absolute/frontend-manifest.json --run /tmp/NEW-PRIVATE-LOG-POLICY'
```

修复候选的精确路径、摘要、源文件清单、资源条件与证据索引见本地 `.local/b16-log-policy-final-ready.json`；首版 `.local/b16-log-policy-backend-ready.json`、二进制和历史证据保持原样可复查。这些是本机开发材料，不是公开下载入口。既有安装不变，无Git写操作。


本次修复针对一处已复现的过期持久化遗漏：`Level()` 或报告先标记租约 Consumed 后，原后台逻辑可能跳过保存。UTC提前到期再回拨、同一boot重启可使旧租约复活。现在独立跟踪待持久化状态，首次观察到结束时同步尝试保存；失败保持基础级别与degraded报告，并按单调时间限频重试。后台与后续读取不会因Consumed已置位而漏保存。六组读取/刷新/后台/立即重启回归均由旧实现失败转为通过，另验证保存失败后的读取和后台重试。

策略文件加载增加类型预检、`O_NONBLOCK | O_NOFOLLOW` 打开及打开后权限/归属/普通文件复核；FIFO加载从阻塞转为有界拒绝。既有文件约束没有放宽，接口及持久化记录格式不变。新两角色复用首版同一151份UI资产，不覆盖首版产物。


修复版现有两角色在2026-12-09复核后直接复用，未再次编译。真实CLI/API冒烟用时30.481秒，验证策略保存、实际文件限额、Agent重启、debug重放、Controller停机期间本机到期、重连确认与显式停止；151份实际served UI资产均匹配冻结清单。开发脚本的原4秒debug窗口曾在异步下发等待中超时，失败记录保留；同一字节以12秒窗口并等待原绝对截止后通过。该测试时限调整不改变产品1–3600秒的输入范围。正式独立组合验收仍由主协调/QA执行。
