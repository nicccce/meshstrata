# 新签名候选：同页 Observe 定向验收入口

本入口复用上轮 node-handoff，增加新 Controller 的独立签名/前端绑定检查，以及仅一次 Observe 后的同页自动读取断言。旧候选的 [NODE-HANDOFF-RESULT.md](NODE-HANDOFF-RESULT.md) 和原私有运行记录保持原样。

## 本轮结果

2026-12-03 **本地定向范围通过**。交接达到 `ready_for_QA` 后才启动真实实例：新签名 Controller 版本 `i04-observe-fix-controller-v1`，实际进程 SHA256 `76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869`；来源归档 SHA256 `2229b83ecff15bfa7104fbcc16c1c57fd75ecef2c9e7fcfc992a0f52324c88e1`。公钥沿用已独立批准的 `d3c3ca78…`，签名索引 `85c99499…` 与全量文件核对通过；新完整介质的正式 `media.sh verify` 退出0。

实际由该 Controller HTTPS 提供的 index 为 `9e81550c8bdc9eac5e6445697c96fc1e14d3fdf7a5005418e81dd95c55de5d94`；setup chunk 为 `/assets/LiveNodeSetupPage-DzfmM2PI.js`，SHA256 `bac82d5720e1c3be96eb2c412cc6f776e00ce38f8a391277fdf41ca395f4b0cc`。浏览器实际加载的资源逐份匹配签名前端清单。真实与受控分支都使用该 HTTPS 服务与相同 setup 字节；只有新建节点分支额外加载 enrollment chunk，不要求两条流程的资源集合完全相同。

Controller 与新独立 Agent 均为真实 OpenRC started / UID100。Agent 仍是冻结的 `18e89436…`。原样 clipboard 命令和原样下载输入安装退出0，耗时7.73秒；真实 report 与原下载 plan、NodeID 一致，然后通过页面认可并 apply 一次。

| 分支 | Observe admission | Observe POST | 本浏览器 Apply POST | 页面自动 setup GET | 结果 |
| --- | --- | ---: | ---: | ---: | --- |
| 真实服务 | 202 | 1 | 1 | 2 | 原节点、revision2、原计划 current ready |
| 独立受控响应 | 409 OBSERVATION_BUSY（注入） | 1 | 0 | 3 | 两次 pending 后取得真实 backend ready |

两条分支在 Observe 后均没有手动刷新、额外节点详情读取、再次 apply、重装或同页导航；都确认 readyHelp 和路线入口实际可见。受控分支明确注入一次 BUSY，并将前两个 setup 响应暂标 observing，第三个响应来自真实后端。这不是一次真实后端 BUSY 的复现。本次真实服务没有产生 BUSY，不据此推断竞争已消失，也不把合成 admission 算成真实 BUSY 整链通过。

真实浏览器阶段16.64秒，独立受控浏览器阶段6.33秒，含正式验签、实例准备/启动、安装、两次页面检查及收尾总计43.28秒。Controller/Agent 在这两条检查之间未重启。记录见 [observe-fix-evidence.json](observe-fix-evidence.json)。原始数据保留在 `.local/coremedia/observe-run1` 指向的私有目录。

原生服务、私有 init 与 cgroup 均已收尾，并独立核对没有自有根的残留进程。只回收本轮已核对摘要、单链接的可重建程序副本148,265,254字节；保留配置、身份、状态、旧失败与旧验收记录，原冷 Controller 内容摘要未变。没有修改宿主信任/DNS/服务或跑外部 T04。此结论不替代新安装器全链、恢复、转发或其他平台矩阵。

## 准备阶段

2026-12-03 的轻量预检已核对新 Controller 归档、已独立认可的 Ed25519 公钥、签名索引、索引内所有文件、manifest 角色与构建版本、前端归档及逐文件清单。将 Controller 公开指纹换成错误值会在启动实例前拒绝。主交接尚未 ready 时，runner 返回3，连输出运行目录都不会创建；此状态不记为产品失败或服务通过。

预检原始记录保留于 `.local/coremedia/observe-preflight1`。该准备阶段没有启动浏览器、Controller、Node 或服务管理器，没有新装服务。预检不代替真实候选 HTTPS 页面验收。

## 最终运行

等待 `.local/offline-media-observe-fix-handoff.json` 为 `ready_for_QA`，然后使用未占用的输出目录和短 suffix（本次 `observe-run1` / `of1` 已使用，复跑须另选）：

```sh
python3 -B scripts/integration/coremedia/node-handoff.py \
  --run .local/coremedia/observe-run1 --suffix of1 \
  --candidate-handoff .local/offline-media-observe-fix-handoff.json \
  --automatic-observe
```

替换候选只需交接文件指向新完整介质、归档目录和对应公开摘要。公钥仍须匹配此前独立批准的 Controller 公钥；若更换签名信任根，必须另行独立批准，不能把同包自报公钥当作批准。runner 会校验所有 Controller 签名文件、前端清单和归档，核对完整介质的批准入口/清单/元数据摘要，并执行该介质正式只读 `media.sh verify`。正式运行不接受 `preparing` 的中间产物。

运行时重算容量，使用新的自有 Alpine/OpenRC 薄根和冷 Controller 恢复副本。复制的 Controller 程序来源绑定已验新介质角色，检查实际 `/proc/PID/exe`，逐份核对真实 HTTPS 提供的 index 与资源内容摘要。Node 安装器、Agent、公钥和 Mihomo 保持原 B16 冻结指纹。旧夹具网页证书已于2026-12-03 07:26:53 UTC过期，因此新副本独立生成测试 web CA/证书；不修改原状态、宿主信任或测试时钟。新 Node 控制 CA 仍由原有 Controller 身份产生。

页面继续执行新 Node 创建、计划、真实 clipboard、原样输入、正常终端认可、report 和一次明确 apply。新断言从 apply 返回后接管：只点击一次 Observe，记录 admission，等待**页面自身**发出的 setup GET。夹具不点击 Refresh、不发第二次 Observe、不重装、不再次 apply。要求每次返回均属于原 NodeID、apply 后 revision 和原 plan Pin；最终观测 current、未过期，真实 backend ready、页面 readyHelp 可见，并且同页未导航。

若真实 admission 确为409 `OBSERVATION_BUSY`，将其单列为真实 BUSY 分支。若实际只收到202，真实结果仅记为 accepted 的自动读取成功；随后在**同一服务和同一打包页面**开启独立浏览器检查：拦截仅一次 Observe 返回受控 BUSY，不把此写请求发送给后端，并把前两个 setup GET 的真实响应暂标为 observing。第三次起返回真实 backend 响应。此检查不再次 apply；只用于证明已打包页面在 BUSY 后继续读取，明确记录为**合成 admission/两个合成 pending 状态 + 真实 ready**，不冒充真实后端曾产生 BUSY。

受控分支的 `route.fetch` 通过该浏览器子进程的 `NODE_EXTRA_CA_CERTS` 信任独立测试 CA；没有关闭 HTTPS 验证，也没有修改宿主 CA。浏览器对实际页面证书仍使用明确 SPKI。

## 输出与边界

自有私有输出由运行目录的 `private-output` 指针定位。普通阶段保留原始私有输入/截图/安装日志；每个自动 Observe 检查仅另写消毒后的 `automatic-observation-progress.json`、`automatic-observation.json`，包括 admission、自动读取次数、同身份/计划匹配、revision、current 与单次请求断言。`.local/offline-media-observe-fix-qa.json` 供协调读取，最终必须把真实/受控分支分列。

真实业务调用由页面触发；Python 只做安装转移和只读复核。Controller 通过既有正式 OpenRC 模板在自有恢复副本运行，这不是新安装器/恢复全矩阵的再次签收。所有服务、fixture 和私有 init 由 runner 收尾，旧冷 Controller 内容摘要应保持不变。实测后若回收了自有程序副本，不能直接将旧实例当成仍可启动；可从同一只读签名介质重新准备新的自有实例。测试源码/脱敏结果按路径单独提交；原始运行数据与凭证不入 Git。
