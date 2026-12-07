# B16：正式页面的一次真实 Agent 资源查询

本目录是独立组合验收夹具，不修改产品或已有服务。目标为正常 HTTPS 登录 → Nodes 侧栏 → 同一真实 Agent 的节点详情 → **Query Status 一次** → 真实 Controller/mTLS 控制连接 → Agent 短窗口采样 → 页面显示真实数据。

## 当前阶段

2026-12-07，独立夹具通过了一次从正式页面到真实 Agent 的资源查询。测试使用本机隔离网络中的 Controller 和 Agent，正式页面由 Controller 内嵌提供。前端提交为 `88873ba`，控制通道提交为 `84006e5`。测试未构建或替换签名发布介质。

最终复跑中，浏览器实际收到的首页与 26 个静态资源均匹配交接指纹。一次点击触发 1 个采样 POST，随后页面读取本次请求结果。实际窗口为 1004.07 ms，页面显示 2 个逻辑 CPU、34% 使用率，内存总量 1,820,090,368 B，Agent 状态盘 16,777,216 B，独立测得 Controller 状态盘为 910,045,184 B。测试环回流量的收发均约为 581,643 B/s。

进程追踪捕获 2 次 CPU 读取、2 次网络计数器读取、1 次内存读取和 1 次 Agent 状态盘查询。点击前 3.62 秒和完成后 3.50 秒内，Agent 对这些数据的读取均为零。角色进程正常退出，独占 cgroup 和测试挂载均已释放。

第一次运行在浏览器 TLS 握手阶段停止。第二次已更换测试代理证书，但管理员初始化仍使用旧信任根。夹具改用本轮生成的 ECDSA HTTPS 身份，并让 Controller、代理和初始化客户端使用同一测试信任配置。Agent 继续通过独立的 mTLS 控制通道连接。

## 续跑

```sh
# 只检查两方 ready 和实际文件指纹；未就绪返回3，不创建运行目录。
python3 -B scripts/integration/b16resources/run.py \
  --run .local/b16resources/run1 --check-only

# 双方就绪、空间允许后，在新的自有隔离网络/挂载环境实际运行。
python3 -B scripts/integration/b16resources/run.py \
  --run .local/b16resources/run1
```

已有运行目录不得覆盖，复跑使用新名称。可用 `--ui-ready`、`--backend-ready` 指定同一批新交接。UI 必须明确 `frontend_ready=true`，后端必须明确 ready，并提供 Controller/Agent 路径及 SHA256；`building_not_ready`、`built_runtime_validation_pending` 等状态不会启动实例。两方文件均核对实际字节；前端所有文件须匹配交接清单，浏览器实际加载资源还会逐项比对。

需要正常工具授权的命名空间、独占 cgroup、mount 与 ptrace/strace 权限。未就绪或资源不足不能降级为 mock 成功。运行前要求根卷至少24 MiB、既有 `/tmp` 至少64 MiB可用；不复制角色包或编译二进制。当前构建占用可能导致不满足，应待产物负责人释放自己的临时构建空间，不能删除历史产物或用户数据。

## 夹具与证据设计

- 复用普通 Controller 的 prepare-local / initialize-admin CLI、正常登录/CSRF、节点创建和 Agent enroll；这些只建立自有新身份与真实控制连接，不注入资源快照。Agent 采用现有 `control_only` 模式，无需安装 Mihomo。
- 仅在新的私有 mount/net 命名空间启动普通进程，现有安装/服务不变。Agent 状态置于自有16 MiB tmpfs；Controller 状态在既有 `/tmp` 文件系统。因此两者磁盘容量显著不同，可以辨认是否错误返回了 Controller 的磁盘。
- 如果实际 Controller 嵌入的 index 与 UI 交接一致，HTTPS 转发其真实嵌入资源；否则同一受信 HTTPS 入口提供交接的编译静态产物，所有 API 原样转发到真实 Controller。两段 HTTPS 都验证本轮 ECDSA 测试证书，浏览器固定其 SPKI；不关闭验证或修改宿主信任。既有 geolocation 设置必须为关闭。
- 浏览器仅正常导航并点击一次 Query Status。初始资源 GET 是读取状态；进入/完成各观察3.5秒，断言没有额外资源请求或 POST，也不通过测试代码轮询 API。只由页面在 pending 时读取本次 request_id。
- 对返回值核对 NodeID、request_id、completed 状态、实际时间/窗口、CPU范围及可见CPU数、精确十进制容量字符串和独立读取的内存总量/Agent文件系统总量，并核对页面显示。私有网络中的受控 loopback 流量用于取得真实非零网卡速率，不是业务转发或订阅流量。
- 对该真实 Agent 进程跟踪 `openat/statfs`。要求点击窗口内恰有两次 `/proc/stat`、两次 `/proc/net/dev`、一次 `/proc/meminfo` 和一次 Agent 状态目录 statfs；两个3.5秒空闲窗口均无这些采样读取。结合实际 `/proc/PID/exe` 摘要和不同文件系统容量，避免把 mock、另一节点或 Controller 的数字当作 Agent 结果。
- CPU/内存按契约表示当前 procfs 可见系统，未宣称容器quota或进程RSS；网卡属于当前网络命名空间；无空闲采样结论只覆盖记录的窗口及本次单次请求，不外推无限时长。

私有指针为 `.local/b16resources/RUN/private-output`，新运行数据直接保存在 `/tmp/meshstrata-br-*`。原样 DTO、截图、证书/身份、日志和 trace 保持私有。正常退出时停止角色/浏览器，保留小型 Agent 身份副本，卸载自有 tmpfs，并核对/移除独占 cgroup；异常残留只在该独占 cgroup 内收尾。协调文件为 `.local/b16-resources-qa.json`。本页仅记录汇总结果。
