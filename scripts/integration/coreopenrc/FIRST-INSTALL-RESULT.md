# Alpine 固定候选的干净 both 首装

2026-12-02（Asia/Shanghai）。**本轮通过**：产品空白的 Alpine 原生 OpenRC 实例直接首次执行 `--role both`，正常退出3；由正式 HTTPS 页面生成新节点计划并下载输入后，文档第二段续装退出0；两服务及 HTTPS 健康。未重演旧超时，未运行 B18、业务转发或其他平台矩阵。历史 [RESULT.md](RESULT.md) 和原证据不改写。

## 固定字节与环境

同一 `b16-egress-controller-v1` 签名交付归档 SHA256 `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb`；bootstrap `9e507c13…`，服务工具 `83a82e2e…`。沿用独立批准的工具/公钥/角色 pin，目标内正式 verify 的 addon、Controller delta、B16 产品、Recovery 验签均通过。

运行中的 Controller 为 `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0`，版本 `i04-egress-recovery-controller-egress-recovery-v1`；Agent 为冻结 B16 `18e89436…` / `i04-b16-local-rc1`。精确版本、模板、安装 manifest、served index/assets 和各摘要见 [first-install-evidence.json](first-install-evidence.json)。原 Node 包内的旧 Controller 辅助程序保持原字节，未替换。

Alpine Linux 3.22.2 / OpenRC 0.62.6；BusyBox 原生 init、真实 `rc-service`/supervise-daemon。隔离 PID/mount/net/UTS/IPC/cgroup，共享宿主 Linux 内核，属于本地隔离验收，并非独立 VM。目标没有 OpenSSL 或 Python CLI。宿主浏览器、Python、测试 CA/TLS 只负责受控夹具，不在目标安装依赖。

干净实例中无 Controller/Node 配置、数据库、服务、账号、角色程序，预安装角色字节为0。只读复用发行版静态目录和签名输入，**未预挂载角色程序**；本次正式安装实际写入 146,786,598 字节角色程序到自有磁盘 `/opt`。配置/状态、临时文件和私有 `/run` 在自有 RAM 根。管理员、管理 CA、Node 身份均由新实例正常创建；新 Node ID 与历史身份不同。

## 实际步骤与耗时

通过用例自身只有两次 install 调用，二者都是 `--role both`；没有先装 controller-only、没有重复尝试同一安装状态。命令采用文档的自动化批准和管理员受限 stdin，不将凭证放 argv/env。

| 正式步骤 | 退出码 | 耗时 |
| --- | ---: | ---: |
| verify | 0 | 3.41秒 |
| check-input/openrc | 0 | 3.34秒 |
| 干净实例首次 install/both | **3** | **5.41秒** |
| 下载新节点输入后的 install/both 续装 | **0** | **65.73秒** |
| health/controller | 0 | 7.08秒 |
| health/node | 0 | 9.17秒 |
| status | 0 | 7.44秒 |

首段实际回执 `node_setup_required`：Controller 已初始化并受管运行、HTTPS200，Node 目录尚不存在。正式页面通过正常登录与侧栏创建新节点、认可选择、生成计划、下载原样受限输入。输入的 plan/token 与页面响应严格相等；节点 CA 的 DER 摘要独立核对。只安全转移文件，第二段按正式入口参数执行，没有手改输入、角色、配置或数据库。

续装回执 `both_installed`。页面明确 refresh/report、认可 report、apply、observe 后返回 **current ready**。最终正常 health/status 均退出0，Controller/Node 均 active，HTTPS `/readyz` 返回200。Controller UID/GID100/101、Agent101/102；实际 `/proc/PID/exe` 摘要和两个 OpenRC 模板匹配固定候选，stdout/stderr 均 `/dev/null`。

从首次 both 命令开始至两服务和 HTTPS 同时成立 **80.81秒**；至 UI current ready 及全部最终 health/status 检查完成 **117.07秒**。整个 runner 含验签/输入检查和收尾为125.92秒。这是自动化单次实测，包含浏览器交接等待，不表示人工操作速度或生产 SLA。

## 保留的首次异常与夹具修正

先前产品空白探针 `alpine-openrc-first2` 的首次命令退出1、4.94秒，报 `B17_EXISTING_RESOURCE_CONFLICT`；窗口内 Controller 精确进程和 HTTPS200 已出现，管理员尚未初始化。原始退出码、状态输出、PID/摘要、权限、时间线保留；未在该状态上重试安装。

公开字节探针实证本机 util-linux 2.41.3 的 `nsenter --join-cgroup` 调用将 stdin 从管道换成目标 cgroup 的 proc 文件：收到空内容 SHA256 `e3b0c442…`。同一网络/挂载/PID 参数去掉该选项，管道与输入摘要保持正确。修正为执行前写入**自有 cgroup.procs**，再 nsenter，并保留独立会话；独立对照收到原公开探针字节，仍进入正确自有 cgroup。

修正后另建全新产品空白实例 `alpine-openrc-first3`，获得上述首次退出3、分步退出0及完整安装结果。产品/签名包未修改。该输入通道问题与先前已修正的 supervisor 会话生命周期、恢复视图文件子挂载问题分别记录；本轮不据此改写历史续认或旧超时结论。

安装前另有两个准备探针错误：挂载前读取 os-release 链接、空默认运行级别没有 starting 目录。两者均在正式安装调用前修正，保留记录，不计作产品失败或通过。

## 空间与收尾

222 次资源采样：最低磁盘余量857,481,216字节，最低 tmpfs 余量211,349,504字节，均高于本轮64MiB/128MiB保留量。没有构建或复制完整包。三个本轮自有实例的产品进程、init、cgroup 均已停止。仅核对摘要后回收本轮新安装的可重建程序182,146,431字节；所有配置、身份、模板、状态及失败/通过证据保留。未操作产品会话实例、宿主服务或远端目标。

结论只覆盖**该固定候选的一次实际干净 Alpine both 首装与文档分步续装**。不证明多次安装的统计可靠性，不新增 Ubuntu、B18、转发、外部 T04 或历史续认结论。
