# 独立验收交接：正式 UI 的发布后导航阻塞

2026-11-28，Asia/Shanghai。本轮结果为 **未完成闭环**。最终实际运行
`.local/i04journey/run5/result.json`，汇总见本目录 `evidence.json`。
没有把等待、夹具预检或 API 旧结果计为完整 UI 通过。

首个阻塞步骤：正式页面已完成登录、两台 ready 节点选择、Node Default
目标/策略创建、线路保存、审阅、显式发布。任务实际有两台 Applied=true、
verification=verified，之后经 UI 读回非空 published Pin。接着点击正式侧栏
Subscriptions，20 秒后仍是线路编辑页，没有新的订阅列表 GET，也没有可见的
Discard and leave 按钮、原生确认框或 pageerror。预期是显示订阅页并请求
`GET /api/v1/subscriptions`。根因尚未确定，未修改产品代修。

最短完整复跑命令（新私有目录，正常 loopback 工具审批）：

```sh
python3 scripts/integration/i04journey/local.py --private-root .local/i04journey/repro-next --wait-seconds 60
```

读取的是 `.local/i04-batch1-ui-ready` 所公告的正式产物；实际 HTTPS 返回
index.html SHA256 为
`a283e84fd796f4d5d4e85b9d333462a0c3d2e57f2541e3ed6dacfa14f7bacee3`。
仅在第一次需要时用现有 backend 锁构建 Controller，源码小型私有目录和完整
frontend 输入 hash 留存；其后复用二进制并重新验证 hash 与实际 served index。
Controller SHA256：
`40806b1802488a1c566a0011399321c879de132b54114431068d17505b72efb1`。
该 Go-only 嵌入构建的 version 实际为 dev/unknown，未伪称提交版二进制。
Agent 复用固定 5017722 正式产物，版本及 hash 在 evidence.json。

UI 实际触发：登录/session/capabilities、节点目录、两台当前 setup ready 公共
材料读取、显式 test.local 目的地主机名确认、Node Default target 与 MATCH
policy、草稿保存、validate、publish、任务有界跟踪、published Pin 读回。
没有 API 代点这些业务按钮、mock 响应、注入上下文或替代静态页面。
节点创建及单次普通 setup CLI/apply 是 UI 前的明确本地测试夹具。

**尚未执行**：创建订阅、Copy URL、完整配置下载、客户端加载转发及逐节点
断开因果证明。因此不宣称本轮取得 Mihomo 客户端转发响应。已核对锁定内核
Mihomo Meta v1.19.33（go1.26.10；SHA256
`19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`）。
预定沿用 Q1-A 的原默认 TUN 配置语法检查，实际客户端 TUN-off/显式本地 HTTP
代理及仅客户端 hosts 映射 test.local=127.0.0.1；不等于 OS TUN/真实国内网络。

保留的前序事实：preflight2 两台普通 ready 与收尾通过；run1 在表单前被
Chromium 不支持的 Ed25519 TLS leaf 阻塞，之后通过正常配置明确导入 ECDSA
本地测试 HTTPS 证书；run2 是夹具 exact 标签匹配错误；run3 首次到发布成功
但交接未完成；run4 修正了草稿 digest 不应等同于端口分配后 published digest
的夹具假设。最终 run5 独立核对实际 published Pin 后再次遇到导航阻塞。
未覆盖这些失败记录或将它们改为 pass。

所有已启动的本轮自有 Controller/Agent/浏览器进程都已停止，普通 stop-runtime
后 Unix API 不可连接；各次私有日志扫描无敏感值命中。这是本地测试收尾，
没有声称业务 cleanup receipt/端口释放。全部输入、密码、会话、私钥、截图及
私有诊断均留在 0700 的 `.local/i04journey/` 下，未暂存、提交或推送。
源码修改仅在 `scripts/integration/i04journey/`。
