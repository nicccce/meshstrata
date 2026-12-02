# 第二批独立组合验收

**2026-11-30：通过。** 结果见 [RESULT.md](RESULT.md)，机器证据见
[evidence.json](evidence.json)。这是本批新 UI 节点、新正式服务、新线路/订阅
及新客户端转发的组合证明，没有引用第一批转发作为本批通过。

复用已审 Q1B 隔离方式：两套干净发行版根目录，分别运行真实 systemd/OpenRC，
独立 PID/mount/cgroup/UTS，共享本轮私有 loopback 网络及宿主 Linux 内核。
不在工作主机或既有公网机器安装服务，不是 VM/T04 多机/公网 NAT 证明。
所有动作使用正常工具审批；旧根目录、旧状态和失败结果保持不覆盖。

新目录的复跑步骤（每条需要的 namespace/network 权限均走正常审批）：

```sh
python3 scripts/integration/i04installjourney/environment.py prepare .local/i04installjourney/run-next
python3 scripts/integration/i04installjourney/prerequisite.py .local/i04installjourney/run-next
python3 scripts/integration/i04installjourney/manage.py start .local/i04installjourney/run-next
python3 scripts/integration/i04installjourney/stage.py .local/i04installjourney/run-next
python3 scripts/integration/i04installjourney/launch.py .local/i04installjourney/run-next
```

`launch.py` 无论结果如何都执行本轮 stop；若在 launch 之前失败，执行
`manage.py stop <本轮目录>`。只定位 owner 标记、根路径、专属 cgroup 和
namespace PID1 全部匹配的实例，不操作主机 PID1 或其他聊天资源。
`prepare` 要求新目录；不会重置已有数据。`stage` 只接受固定包及独立指纹。

`prerequisite.py` 仅为缺少 sudo 的最小 Ubuntu 基底取得真实 Ubuntu24.04 包，
验证原已审基底中的 APT 公钥签名、Packages SHA256 和包 SHA256；仅在隔离
Ubuntu 中安装。Alpine 使用 Q1B 最终无 OpenSSL 基底，不安装 OpenSSL 或
用代理脚本替代标准工具。节点包、公钥、安装器与 bootstrap 以协调明确批准
的独立指纹为信任输入；包内公钥不自证受信。

`browser.mjs` 通过正式 UI 新建/计划/复制命令/下载输入，所有业务写入只由
按钮触发。`installer_pty.py` 在验证目录中执行剪贴板原文，不补参数；输入
转为 0700 目录/0600 文件，真实 `/dev/tty` 提示后输入 APPROVE。安装成功后
仍由原页面读取 report，明确 apply 并 observe 当前 ready。随后由本轮新节点
执行线路发布、订阅复制、匿名 HTTPS 完整下载及锁定 Mihomo 实际转发。

初次 Ubuntu 根目录因本夹具 mkdir/umask 留为0700，导致专用 UID 连冻结
Agent version 都无法 exec；保留 `journey1` 及差分诊断。只改自有克隆根 `/`
为正常0755，外层仍0700；sudo/非sudo 的相同只读探针随后都成功。
`manage.py start --resume` 与 `launch.py <run> <prior-journey>` 只供这种已证明
的自有夹具定向恢复；旧页面命令和输入字节均核对原 SHA256，不写手工 JSON，
不替换 token、计划或 Pin。实际成功组合为 run1/journey1 的已验证 Alpine
前缀加 run1/journey2 的 Ubuntu 安装和完整新业务链，旧失败不改为 pass。

私有输入、口令、token、私钥、完整订阅和原始配置仅留在对应0700的 `.local`
目录。消费完的安装输入删除；公开交付与日志做敏感值扫描。UI 计数仅为
成功的顶层自动化 click/fill/check/selectOption 调用，包含明确刷新；不是
人类最低操作数或生产 SLA。跨诊断过程无法可靠复原的首次总时长明确留空。
