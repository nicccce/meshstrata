# Alpine/OpenRC 从新版介质首装 Controller 和 Node

2026-12-04，在干净的 Alpine Linux 3.22.2 amd64 实例中，`b16-egress-observe-fix-v1` 介质顶层的正式安装入口完成两段安装。Controller 和同机 Node 均由 OpenRC 0.62.6 管理，正式页面显示新节点修订号 2 的有效 current ready。[机器记录](alpine-both-install-evidence.json)

| 步骤 | 结果 |
| --- | --- |
| 挂载与验签 | 介质只读挂载至 `/media/approved-release`，正式验签退出 0。开始时实例中没有两角色的账户、配置、状态、程序或服务脚本。 |
| 首次 `sh ./media.sh svc install --role both` | 15.42 秒后退出 3，回执 `node_setup_required`。安装器已写入并启动 Controller，HTTPS `/readyz` 返回 200。 |
| 页面交接、分步续装 | 从正式页面下载新计划和节点输入，按原字节交给同一介质入口，在终端认可策略。40.23 秒后退出 0，回执 `both_installed`。 |
| 原生服务与健康 | Controller 和 Agent 的 OpenRC 状态都是 started，分别使用 UID 100 和 101。介质顶层的 status 和两次组件 health 检查均退出 0。 |
| 页面确认 | 报告匹配原计划和新节点 ID。页面应用一次、观察一次，后端返回 202，同页读取两次后显示该节点的 current ready 和路线入口。 |

Controller 的安装落盘文件与实际服务进程 SHA256 均为 `76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869`，与签名候选相符。Agent 的进程摘要为 `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87`。全程 134.34 秒，最低磁盘余量约 91.5 MiB，最低临时卷余量约 179.4 MiB。验收结束后，两服务和私有 init 已停止，自有 cgroup 已移除。已核对原始介质和单链接属性后回收本轮安装的四个程序副本，共 148,265,254 字节；配置、状态和私有回执已保留。

## 复跑

从本项目 QA 工作区运行，给 `--run` 和 `--suffix` 选择尚未使用的值。复跑使用自有隔离资源，需要该测试机的命名空间、挂载、cgroup 和 PTY 权限。

```sh
python3 -B scripts/integration/coremedia/both-install.py \
  --platform alpine --run .local/coremedia/alpine-both-NEW --suffix NEW
```

本轮使用真实 Alpine 用户空间及 OpenRC，与宿主共享内核。覆盖范围为新候选在同一实例中干净首装双角色至页面确认节点就绪。Ubuntu 的同入口结果及受控 BUSY 分支另有记录。[Ubuntu 首装](BOTH-INSTALL.md) · [页面观测](OBSERVE-FIX.md)
