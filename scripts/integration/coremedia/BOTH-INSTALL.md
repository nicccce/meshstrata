# 新介质顶层入口：Ubuntu/systemd 干净 BOTH 首装

2026-12-03（Asia/Shanghai）。**本轮限定范围通过**：在干净 Ubuntu 隔离实例，从新签名介质顶层执行正式 `svc install --role both`，完成文档规定的退出3及续装退出0。新 Controller 确由正式安装器落盘并启动；同机新 Node 使用真实页面生成的原样输入，report 被接收，经明确 apply 达到本节点 current ready。

这补齐上轮冷副本启动 Controller 的不同入口。[OBSERVE-FIX.md](OBSERVE-FIX.md)、[observe-fix-evidence.json](observe-fix-evidence.json) 和更早验收记录保持原样。本次不替代 Alpine/BUSY、B18、转发、旧版矩阵或外部 T04 的既有边界。

## 环境、介质与新身份

实际运行时为 **Ubuntu 24.04.3 LTS amd64，systemd255（255.4-1ubuntu8.19）**。私有 PID1 为真实 systemd，使用自有 PID/mount/net/UTS/IPC/cgroup 命名空间，共享宿主内核，不是独立 VM。既有 Ubuntu 系统目录与介质只读绑定；只复制3,531,549字节可变 OS 文件，产品 `/opt`、配置和状态均在自有可写目录。

安装前没有产品程序、两角色账户、配置、状态或服务 unit，没有导入旧 Controller/Node 身份、数据库或配置。管理员密码为本次新生成，通过受限 stdin 传递。节点 ID 与此前两次通过实例不同；新 Controller 的管理 CA 也与此前已验 Controller 不同。自有测试 web CA/证书单独生成，采用正式 import TLS 参数；未改宿主信任、DNS、服务或网络配置。

使用完整 `b16-egress-observe-fix-v1` 介质，只读挂到 **`/media/approved-release`**。独立核对原已批准公钥、新 Controller 归档、Ed25519 签名索引、manifest、全量签名文件及前端清单，再从该介质运行正式 `media.sh verify`，退出0。入口 SHA256 `fdf6d265006d5ccb1d0a91ea715b56469881bade7e767d577de52f3566047eb5`；顶层清单 SHA256 `edf13637dae24487ec75baf89f8d54e78172a75a97bdc237c804371def0c3c12`。

## 正式分步安装与实际进程

所有 svc 命令的 cwd 均为介质顶层，使用 `sh ./media.sh svc …`。首段声明本地数字地址、受控 canary 和 import TLS，使用正式 `--admin-input-stdin --approve-local-policy` 自动化认可明确的本地策略。此阶段不是页面复制的独立 Node 命令。

1. **`svc install --role both` 首段**：退出 **3**，返回 `node_setup_required`；Controller installed/initialized 为 true，Node installed 为 false。耗时 **12.73秒**。
2. **真实 HTTPS 页面输入**：正常登录，经 Nodes 侧栏创建新节点，选择 systemd、认可计划，下载原样 setup 输入。文件以0700目录/0600文件安全转移，不把 token 放 argv/env。
3. **`svc install --role both --node-input …` 续装**：使用原下载输入和真实控制 CA，经过自有 PTY 的正式 `APPROVE` 交互；退出 **0**，回执为 `both_installed`。耗时 **34.57秒**，输入字节在转移和安装后保持一致。
4. **真实 report / apply / ready**：本地 accepted outbox 与 Controller 所见报告一致，绑定原下载 plan/NodeID；页面明确认可并 apply 一次。只发送一次 Observe（真实202），页面自动读取2次后达到同一节点/revision2/原计划的 current ready，readyHelp 与路线入口可见。
5. **正式状态/健康**：介质顶层 `svc status` 与两个 `svc health --component …` 均退出0；两服务 active，Controller HTTPS ready 为 true。另在实例内实际执行两个角色的 version。

| 角色 | 实际账户 / UID | 实际 `/proc/PID/exe` SHA256 | 正式 unit SHA256 |
| --- | --- | --- | --- |
| Controller | meshstrata-controller / **997** | `76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869` | `64b31f0067d24072e41fc40b2193ff29889bc313cc00d1d81f4dbc365d4ed029` |
| Agent | meshstrata-node / **996** | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` | `d05c4df75e260538e321e5ae3dfec28fc64526e40d6ca3c21eb62f6dae92631c` |

两服务均为 systemd active/running，账户与实际进程 UID 匹配，stdout/stderr 为自身 `/dev/null`。Controller 版本是 `i04-observe-fix-controller-v1`，Agent 是冻结的 `i04-b16-local-rc1`；实际版本/commit/build_time 全值见 [both-install-evidence.json](both-install-evidence.json)。安装器创建的 Controller install-state 摘要、落盘程序摘要及正式 unit 指纹均已记录。

真实 HTTPS index SHA256 为 `9e81550c8bdc9eac5e6445697c96fc1e14d3fdf7a5005418e81dd95c55de5d94`；实际 setup chunk `/assets/LiveNodeSetupPage-DzfmM2PI.js` 为 `bac82d5720e1c3be96eb2c412cc6f776e00ce38f8a391277fdf41ca395f4b0cc`。页面实际加载资源逐份匹配同一签名候选清单。

首段开始到最终两角色正式 health 成功 **106.68秒**，含独立验签、薄根准备、启动和收尾的本次 runner 总计 **122.40秒**。前两次写入前夹具拒绝单独保留，不并入本次成功时长。current ready 只代表当前本机监听和认可材料，不作为本轮未测试的业务转发证明。

## 首次拒绝、空间和收尾

保留两次写入前的夹具记录：`both-run1` 的私钥父目录0755触发 `B17_TLS_INPUT_UNSAFE`，修正为0700；`both-run2` 的无 TTY 自动化缺少明确认可参数，触发 `B17_LOCAL_APPROVAL_REQUIRED`，按正式参数补齐。两次均没有创建 Controller 配置、落盘角色程序或启动产品服务，cgroup 均已收尾。介质输出会先包含验签 JSON，因此夹具读取最后一行实际操作回执；产品未修改。

本次运行前根卷可用246,910,976字节、tmpfs264,114,176字节；计划程序148,265,254字节。425个周期采样的最低可用值为根卷98,336,768字节（约94 MiB）、tmpfs190,435,328字节（约182 MiB），均高于预设64/128 MiB安全余量，未触发空间中止。因此没有将 controller-only 部分结果当成 both 通过，也未发生 Node 容量缺口。

两服务正常停止，私有 init 与 cgroup 已清除，并独立确认没有该根的残留进程。仅回收本轮单链接、摘要已核对的可重建程序副本148,265,254字节，保留所有身份、配置、状态、回执及前两次拒绝记录。未清理其他任务或用户材料。

## 可复跑入口

脚本 [both-install.py](both-install.py) 复用已有系统目录、原生 init 模板、cgroup/session/stdin 入口及浏览器。以下目录/suffix 必须未使用；已有通过实例因程序副本已回收，不能直接当成仍可启动：

```sh
python3 -B scripts/integration/coremedia/both-install.py \
  --run .local/coremedia/both-run-NEW --suffix NEW
```

需要本机命名空间、cgroup、真实 systemd 和 PTY 权限，仅限认可的自有隔离资源。脚本每次重算空间并持续监测；若只容得下 Controller 首段，会返回明确的 `partial_controller_only_environment`，记录 Node 所缺字节，不返回 both pass。私有运行指针为 `.local/coremedia/both-run3/private-output`；协调结果在 `.local/offline-media-both-qa.json`。公开只有必要脚本和脱敏记录，原样输入、私钥、密码、URL、token 和截图不入 Git。
