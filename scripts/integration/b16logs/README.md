# Activity 页手动读取节点日志

在 Linux 本机复用真实 Controller 的 HTTPS 初始化、管理员登录和 Agent 入网流程，测试 Controller 内嵌页面。运行需要本机可用的 Chromium/Playwright、临时 PID 和网络命名空间以及同批次的编译产物。脚本核对运行中的两个二进制、浏览器收到的首页和加载的静态资源指纹。每次生成新的私有临时目录，进程仅使用隔离的环回网络。

```sh
python3 -B scripts/integration/b16logs/run.py \
  --backend-ready .local/b16logs/backend-ready.json \
  --ui-manifest .local/b16logs/frontend-manifest.json
```

脚本从 Activity 进入 Node Logs，选择本次入网的节点，验证越界输入禁用按钮。观察 3.5 秒后点击一次 Load Agent logs，核对请求数、管理员 CSRF、返回结构及每行页面文本，随后观察 3.5 秒是否自动刷新。脚本还会独立读取 Agent 状态目录的实际日志，核对每条返回记录和真实启动消息，并验证超过 200 行的 API 请求返回 400。运行结果以脚本输出的私有目录下的 result.json 为准。

## 2026-12-07 实测

在本机隔离环境中，浏览器使用 Controller 内嵌页面完成一次手动读取。页面显示两条记录，两条的时间、级别、消息均与同一 Agent 的文件相符，包括启动记录。一次点击发出一个 POST，读取前后各 3.5 秒均未自动拉取日志。首页和 21 个实际加载的静态资源已核对摘要。请求 201 行返回 HTTP 400，Agent 断开后返回 HTTP 409 和 `LOG_OFFLINE`。
