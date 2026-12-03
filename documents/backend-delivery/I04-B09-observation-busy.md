# B09：OBSERVATION_BUSY 后继续读取当前观察

2026-12-03，Asia/Shanghai。仅修复正式节点页、扩展既有编译页面检查并记录结果。没有修改 README、数据层/API、签名介质或独立 QA；没有重跑安装、B18 或转发。

`observe()` 原先在 POST /observe 返回 409 OBSERVATION_BUSY 时直接退出。现在只对这个精确的状态和错误码继续使用既有 `pollUntil` 读取同一节点的 GET /setup；不重新 POST observe，也不将 BUSY 当作 ready。正常 202 走相同的状态读取，其他错误原样保留。

轮询仍限制为 60 秒预算、1500ms 间隔、最多 40 次读取，沿用取消/离开页面的请求作用域。读取绑定发起时的完整 plan Pin 与节点修订号；观察中计划或 revision 变化会撤下旧快照并报 SETUP_PLAN_STALE。服务端 stale/failed 是终态。只有既有 `readyPublicHop` 校验确认未过期计划和当前有效观察，才完成为 ready；过期证据继续等候，直到有效观察、终态、取消或原有超时。

验证通过：

- `bash controller/web/scripts/check-pages.sh`：基础、双语、数据/能力边界、TypeScript 与生产构建通过。日志：`.local/i04b09/observation-busy/check-pages.log`。
- 既有 `scripts/integration/i04b09/browser.mjs` 实际服务本次编译后的 index/JS/CSS，各资源逐字节匹配清单。20 组流程通过，零 pageerror/异常 console；结果：`.local/i04b09/observation-busy/browser/result.json`。HTTP 为受控夹具，不冒称真实安装或转发验收。
- 新增 7 项：BUSY → 至少两次 observing → 真正 current ready；过期 ready 证据不显示 ready且取消后停止读取；failed 终止；stale 终止；不同 plan 的 ready 被拒；其他 409 BACKOFF 原样显示且不轮询；没有有效证据时在原预算内 POLL_EXPIRED。正常 202 路径保留。每次 BUSY 操作都只发送一次 POST。

与冻结候选的区别：本次是已提交源码修复，**没有替换冻结候选/介质**。冻结 Controller SHA256 仍为 `6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016`，冻结 index SHA256 仍为 `da236a5f4d1f0b210649e83f3a0c93d0968a9400f2c2f22e55d318d18ba23779`；文件 hash 已复核。当前源码编译 index SHA256 为 `9e81550c8bdc9eac5e6445697c96fc1e14d3fdf7a5005418e81dd95c55de5d94`，用于上述页面回归，没有生成新的签名安装介质或 Controller 候选。

本次检查的源码基线是 `e424d81fd1c095f60b7903657b2528ec7b4eda9c`；提交只选择正式节点页、该浏览器检查和本记录三个路径。实际提交号以 Git 和交付回复为准。
