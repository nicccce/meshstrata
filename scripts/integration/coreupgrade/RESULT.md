# RC4/Q1B → B16 Node 离线升级独立验收：运行依赖阻塞

2026-12-01。**未签收；没有完成跨版本升级、失败恢复或回退。** 当前断点是正式入口所需的目标机依赖，不能据此认定升级状态机有回归，也不能把只读验签成功计作平台升级通过。

固定候选为 `node-rc4-b16-v2`，归档 SHA256 `a862425ef8c3ca04c2f867145e61632fb34919728be93426d39b19b654707abb`；工具 SHA256 `03ca62a77c37a2cb07e79dff9e23d2acce2f919241e9ff8b784f926ef502efb9`。v1（`153ad2da…`）仅在准备期间被观察到，未用于本轮平台结论。两平台使用同一 v2 角色字节和原样入口；交接后增加的 `compatibility_review` 元数据另存快照，角色、命令、签名和运行依赖保持一致。

| 检查 | 实测 |
| --- | --- |
| 独立信任 | 由发布交接固定公钥、入口、工具、manifest、签名清单和归档摘要；宿主 OpenSSL 独立验证 Ed25519 签名及每个列出的文件，通过 |
| 两个原签名版本 | RC4、B16 各自原外层入口及全部角色验签通过；未重建或修改原包 |
| 同候选只读 `verify` | 在具备 Python/OpenSSL 的宿主通过；只执行 verify，无宿主安装、账号、预检、升级或服务操作，不算平台实测升级 |
| Ubuntu 24.04.3 / systemd 255.4 | 私有 PID/mount/net/cgroup，原生 systemd；正式 `sh /upgrade/candidate/upgrade.sh … verify …` 退出 **127，python3: not found**。OpenSSL 存在 |
| Alpine 3.22.2 / OpenRC 0.62.6 | 同类私有隔离、无 OpenSSL；同入口退出 **127，python3: not found**。Python、OpenSSL 均不存在 |
| 写入边界 | 两次 verify 前后受管配置、程序和已有身份摘要不变，无升级事务；未添加依赖或替换执行工具 |

Ubuntu 已用 RC4 原签名安装器，从全新状态完成正式旧 Node 安装、report、显式 apply、当前 ready、普通路线发布。实际运行 Agent SHA256 为 `5c63723bab2d9fa8f639786711759314a9a1fe85ecd4a1803fc87dcac05ba6c2`，版本 `i04-q1b-offline`，build time `2026-11-29T15:24:15Z`。固定控制夹具使用 RC4 正式 Controller `6c0d9f2a…`。这些是**旧版本准备证据**，不是升级成功证据。创建订阅时旧 API 夹具收到 HTTP400/INVALID_ARGUMENT，未取得有效和撤销配置的原生转发基线，归因未定；本轮不将其当作新升级候选的产品缺陷。Alpine 在正式候选 verify 的依赖断点停止，未安装旧 Node。

支持范围仅为正式 RC4/Q1B Node → B16 Node：目标 Agent `18e89436…`，Mihomo 固定 `19cbe7ba…`。Controller、both、B17 固定成员、同版本重装、无事务任意降级、schema/runtime 迁移和自动快照倒退均不在候选支持范围。新版本没有启动过。本轮未运行故障点、resume/rollback、升级前后有效/撤销身份转发一致性、未知安装或错误包的目标平台写入前拒绝；发布者轻量用例不能替代这些待验项。

复跑正式入口的最短方式（由正常工具审批执行，`OUT` 必须为 `.local/coreupgrade/run1` 下新的目录名）：

```sh
python3 scripts/integration/coreupgrade/manage.py start .local/coreupgrade/run1 ubuntu-old2
python3 scripts/integration/coreupgrade/candidate.py .local/coreupgrade/run1 ubuntu-old2 --output .local/coreupgrade/run1/ubuntu-v2-reprobe1
python3 scripts/integration/coreupgrade/manage.py stop .local/coreupgrade/run1 ubuntu-old2
```

Alpine 改用 case `alpine-old1` 和新的输出目录。当前原样复跑仍会到达同一缺少 Python 的断点。继续实质升级需要受信离线 Python3>=3.8；候选还明确要求 Ed25519 OpenSSL，因此原有**无 OpenSSL Alpine** 范围需要兼容的正式入口，或明确变更依赖前提。本轮没有安装 OpenSSL 掩盖差异。具备依赖后还需先修正/定位订阅输入夹具，并持久保存控制夹具登录资料，建立有效与撤销身份的真实转发基线，再按同候选升级、正式失败恢复和保留当前墓碑的回退路径验收，禁止手换程序或写库。

机器证据为 `/root/meshstrata/.local/coreupgrade/run1/acceptance-result.json`；供协调读取的消毒副本为 `/root/meshstrata/.local/core-upgrade-platform-observation.json`。平台原样命令、退出码、依赖和未写入证据分别在 `ubuntu-candidate-v2/candidate-probe.json`、`alpine-candidate-v2-retry1/candidate-probe.json`；私有原始输出未公开凭据。初始夹具 `/var` 父目录0700、收尾进程路径前缀误判和无关交接元数据断言均保留原记录并定点修正，未改产品。

自有服务/init 全部停止，cgroup 全部移除；6套旧自有模型的已登记用户状态摘要均未变。私有 RAM 根和证据保留以供后续，不删除旧数据。收尾根卷可用512MiB，`/tmp` 可用616MiB；没有并行大构建、大包复制、宿主安装、远端或 kernel/T04 操作。没有暂存、提交或推送。
