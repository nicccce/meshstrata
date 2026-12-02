# run5 后的独立导航诊断

2026-11-28，Asia/Shanghai。原失败记录 `RESULT.md`、run1–run5 的结果和
截图保持原样。新结果为：**诊断已完成，等待产品负责人交接后续跑闭环**。
当前没有新增订阅/复制/客户端转发通过声明。

三个小型真实浏览器案例均复现了静态 chunk 404：

| 侧栏订阅点击前的页面 | 实际结果 |
| --- | --- |
| 空白、未修改的新线路编辑页 | hash 保持 `#/routes/new`，JS 404，无离页弹框 |
| 已有 published 线路的干净编辑页 | hash 保持原 edit 页，JS 404，无离页弹框 |
| 只改名称、再明确点击 Discard and leave | 离页弹框能正常出现并关闭，随后仍为 JS 404，hash 不变 |

三次失败资产均为 `/assets/SubscriptionsPage-qDjf4QYR.js`，实际 HTTP 404、
`net::ERR_ABORTED`，console 中出现模块加载类错误；未记录 console 原文、
API 响应正文或任何 token。该文件在公告产物和原嵌入目录中都存在，字节 hash
相同。实际 served index 仍与原公告
`a283e84fd796f4d5d4e85b9d333462a0c3d2e57f2541e3ed6dacfa14f7bacee3`
一致。点击前后标题、hash、侧栏 href、可见对话框按钮及静态资源状态都在
`nav-evidence.json`；完整消毒观察按明确要求写入
`.local/i04-batch1-nav-observation`。

只读源码关联：`controller/internal/subscriptions/http.go` 的
`SensitiveTemplate` 会小写化 URI，并把 `/api/v1/` 外含有 `subscriptions`
的路径归为敏感订阅请求。`secure.go` 在静态文件服务之前进行该分派。
这与实际存在的 SubscriptionsPage JS 返回 404 相符，交由唯一产品写者确认
并修复；本验收没有更改产品代码或放宽鉴权/离页保护。

最小复跑命令：

```sh
python3 scripts/integration/i04journey/navprobe.py .local/i04journey/nav-next
```

该夹具只复制本人已停止的 run5 Controller 测试库到新的私有目录，并使用新
loopback 端口；没有 Agent、业务 API 写入、直达业务路由、刷新或路由注入。
三个案例结束后自有 Controller 和浏览器全部停止。不会启动或停止产品
负责人排查环境的任何进程。

续跑已准备为 `resume.py`，要求先存在 `.local/i04-batch1-nav-handoff`。
它会备份约 1.6 MiB 自有旧状态，经普通重启恢复已发布线路与两台 Agent，
复用 run5 实际通过的 UI 安装/发布证据，再从可见线路链接进入编辑页并点击
侧栏 Subscriptions，随后创建订阅、真实复制、匿名 HTTPS 下载及固定 Mihomo
双节点转发。不会以直达 URL、刷新或 API 写入替代失败的侧栏步骤。

二进制复用现在同时核对后端源码指纹、完整前端清单、index 和二进制 hash；
后端修复而 index 不变时也会重新选择/构建必要 Controller。浏览器加载的
JS/CSS 字节须逐项匹配公告清单。订阅下载使用真实剪贴板值和受信 CA，
不带管理员 cookie。全部测试临时材料仍只在私有 `.local/i04journey/`。
