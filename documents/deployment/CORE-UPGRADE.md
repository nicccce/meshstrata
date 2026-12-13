# RC4 Node → B16 Node：已验本地离线升级

固定候选 **`node-rc4-b16-static-v6-r1`** 已通过本地独立验收：Ubuntu24.04.3/systemd255.4 与 Alpine3.22.2/OpenRC0.62.6 均完成正式 preflight、upgrade、新版服务重启和直接 rollback，保留原身份、批准配置、已发布线路及**初始备份之后的新撤销**。**只有 Alpine** 做过部分切换真实 SIGKILL 后的正式 `resume --finish new`，不能写成两平台均完成中断矩阵。逐项结果、保留的超时/恢复过程见[独立最终报告](../../scripts/integration/coreupgrade/STATIC-V6-R1-RESULT.md)。

这是 Linux amd64 本地 RC 的 Node-only 交付，不是全量 v1、生产签名或外部发布。包及包内说明保持冻结时的原字节；当前签收状态以本指南和独立最终报告为准，不重打包更新签名内文。

## 选择正确入口

| 操作 | 固定输入与入口 |
| --- | --- |
| 新装独立 Node | 使用 [B16 RC1 Node 安装入口](B16-RC.md)，由页面提供 setup plan/enrollment_token 受限输入 |
| 新装 Controller-only / both | 使用 [B17 controller-service-v1 + 固定 B16 RC1](B17-controller-service.md)；两角色为独立服务 |
| 原 RC4/Q1B 安装器受管的独立 Node → B16，以及本事务回退 | 使用本页 v6-r1；原完整 RC4 与 B16 目录都须保留 |
| 独立 Controller 从版本 12 到 15 的维护评估 | 先用[只读预检](../../scripts/release/controller-upgrade-preflight/README.md)核对两版介质、服务归属及空间。原版 Recovery 还原的停机库可另做[离线副本演练](../../scripts/release/controller-upgrade-rehearsal/README.md)。两个入口均不放行原位升级。 |
| 加密冷备、空目标灾难恢复 | 使用归档认可的原版本/profile，见 [B18 恢复范围](B18-recovery.md)、[B16 与 RC4 分开的恢复路径](B16-RC.md)和 [RC4 组合入口](LOCAL-RC.md) |

本页 v6-r1 不支持 Controller、整套 both、B17 固定节点成员、同版本重装、无本次事务的任意降级、跨 schema/runtime 迁移和自动快照倒退。v6-r1 不领养未知安装，不把包内 Controller CLI 当作已安装的 Controller 服务。

[单 Controller 维护演练](../../scripts/integration/controllerupgrade/maintenance/README.md)已在隔离 Ubuntu 实例验证加密冷备、空目标恢复、新版在还原副本上启动及原服务恢复。原安装和数据库仍保留版本 12。生产主机的持久切换和写入后的回退仍未开放。

## 本机离线文件与信任

下列路径相对本工作机仓库根；`.local/` 由 Git 忽略，是本机离线交付缓存，不是公开下载地址。经批准的离线介质转移完整包并保持各版本目录，不能混换其中的二进制、UI、模板或清单。

| 本机归档 | SHA256 |
| --- | --- |
| `.local/core-upgrade-release/node-rc4-b16-static-v6-r1.tar.gz` | `b1eb8db22b06e35f29809f226878085bbc803d12dc827bcd030b81592ede3dbf` |
| `.local/localrc-delivery/meshstrata-local-rc4.tar.gz` | `d7c93de8ee4231bf7a61e903c570ac861a35280f2fd0d60402d58f956211e597` |
| `.local/b16rc-delivery/meshstrata-b16-local-rc1.tar.gz` | `48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e` |

| v6-r1 独立认可项 | SHA256 |
| --- | --- |
| `review-key.pub` 公钥文件 | `f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713` |
| `upgrade.sh` 入口 | `06d6a66fc712de5e2a3d394e2490300d22d359ca0c5b7dde144309bdc5998050` |
| `meshstrata-upgrade` 静态工具 | `565db55bdfe186ac49ee01747f06ed4a85a6f61677f1d435e36718657dc97afa` |

这些值须先通过独立本地审核渠道认可。随包公钥不自证信任，只有 checksum 匹配也不代替 Ed25519 签名核验。工具固定旧、新两版各自的原校验器、公钥、完整角色清单和 Node 签名清单；不重签原产品。精确角色/模板/来源索引及 argv 也保留在本机 `.local/core-upgrade-handoff.json`，独立最终结果索引在 `.local/core-upgrade-platform-observation-v6-r1.json`。

从本机仓库根核验（在目标机使用转移后经认可的绝对路径替换公开路径变量）：

```sh
ADDON="$PWD/.local/core-upgrade-release/node-rc4-b16-static-v6-r1"
RC4="$PWD/.local/localrc-delivery/meshstrata-local-rc4"
B16="$PWD/.local/b16rc-delivery/meshstrata-b16-local-rc1"
KEY="$ADDON/review-key.pub"
KEY_SHA=f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713
TOOL_SHA=565db55bdfe186ac49ee01747f06ed4a85a6f61677f1d435e36718657dc97afa
printf '%s  %s\n' b1eb8db22b06e35f29809f226878085bbc803d12dc827bcd030b81592ede3dbf "${ADDON}.tar.gz" | sha256sum -c -
printf '%s  %s\n' 06d6a66fc712de5e2a3d394e2490300d22d359ca0c5b7dde144309bdc5998050 "$ADDON/upgrade.sh" | sha256sum -c -
upgrade() {
  sh "$ADDON/upgrade.sh" --tool-sha256 "$TOOL_SHA" "$@" \
    --trust-key "$KEY" --trust-key-sha256 "$KEY_SHA" \
    --rc4 "$RC4" --b16 "$B16"
}
upgrade verify
```

`verify` 只核验包，不安装或停止服务。静态目标入口无需 Python、OpenSSL CLI、动态链接器或额外在线仓库。普通管理员不用手编 JSON；操作细节随包在 `入口说明.md`，以下保留最短正式命令。

## 正式升级与恢复命令

仅在目标节点以 root 执行。先从 Controller 核对原节点当前观察、已批准配置和已确认撤销，安排维护窗口并隔离业务流量；远端并发写入不能由本机安装锁保证一致。恢复密钥与归档分管，密钥目录 root:root 0700，密钥0600，不放进包或工作目录。工作目录须尚不存在，父目录 root:root 0755，绝对路径不超过56字符；预检按状态大小和同设备合并空间预算，并要求至少256MiB可用内存。

```sh
# 首次生成新密钥域；重试同一事务时复用原密钥，不能覆盖生成。
mkdir -m 700 /var/lib/ms-upgrade-keys
upgrade keygen --backup-key-file /var/lib/ms-upgrade-keys/rc4-b16.key
upgrade preflight --role node --work-dir /var/lib/msu-a1
upgrade upgrade --role node --work-dir /var/lib/msu-a1 \
  --backup-key-file /var/lib/ms-upgrade-keys/rc4-b16.key --ack-maintenance-window
upgrade status

# 已完成升级后，验证当前状态并切回原程序；保留最新撤销。
upgrade rollback --backup-key-file /var/lib/ms-upgrade-keys/rc4-b16.key --ack-maintenance-window

# 发生中断时，使用同一签名入口、事务和原密钥选择完成方向。
upgrade resume --finish new --backup-key-file /var/lib/ms-upgrade-keys/rc4-b16.key --ack-maintenance-window
# 或需要恢复到旧程序时，将 --finish new 改为 --finish old。
```

升级先检查原意向、UID/GID、批准配置/CA、文件摘要、模板和服务加载路径，锁原 `install.lock`，写入持久事务并正常停 Node/owned runtime。用原 RC4 B18 组合制作加密冷备、在新的空目标验证原 Node ID、原状态路径及六项核心材料，再持 `process.lock` 分阶段切换。启动后校验服务、本地 Agent healthcheck 和实际 `/proc/PID/exe`；重新开放前仍须确认 Controller 当前观察、有效订阅真实转发及已撤销配置被拒绝。

| 角色/材料 | 原 RC4 | 目标 B16 RC1 | 行为 |
| --- | --- | --- | --- |
| 正式 Node Agent | `5c63723b…` / `i04-q1b-offline` | `18e89436…` / `i04-b16-local-rc1` | 不同版本和运行字节，按事务切换 |
| Node 包内 Controller 检查 CLI | `55c92c6b…` | `50ca5ce8…` | 必须未运行，按完整 Node 包切换；不创建 Controller 服务 |
| 实际 Controller | 本次验收固定 RC4 UI `6c0d9f2a…` | 保持原实例 | 未升级数据库、CA 或 Controller 程序 |
| Mihomo | `19cbe7ba…` / v1.19.33 | 同字节 | 只核验，不换核 |
| 配置、CA、身份、材料、检查点/墓碑 | 原批准配置与当前状态 | 保留当前状态 | 不重新入网、不重编配置、不倒退快照 |
| Node 模板 | 原 RC4 systemd/OpenRC | 原 B16 systemd/OpenRC | 对应原签名模板，采用 B16 有界文件日志 |

回退先用原 RC4 profile 对**当前**状态冷备并做空目标恢复验证，接受后只回退程序、模板与安装意向；不把初始备份覆盖回当前状态。错误密钥、损坏/不兼容状态、未知文件或意向会拒绝继续并保留现场。事务在 `/etc/meshstrata-node/.core-upgrade/transaction.json`，不要手改标记或用普通安装器覆盖来续办。

## 冷备与旧快照边界

每份 B18 归档绑定自己的原完整产品包、Agent/Controller 指纹和清单。恢复按**收据的 profile**选择原工具；它描述验证工具组合，不能单凭备份时运行的 Agent 版本猜测。RC4 profile 继续用原认可 RC4 组合，B16 profile 用原 B16 组合；不能更换 manifest、混用 Recovery 或放宽绑定。

Controller 冷备要有一致 SQLite（含提交 WAL）、匹配的当前/历史主密钥、管理 CA、TLS 和配置；Node 要有同恢复点的身份、setup/REALITY 材料、checkpoint/API keys、加密 checkpoint/initialized、撤销墓碑与时钟地板。节点逻辑状态路径必须匹配原路径；读取恢复收据的 `node_views`，仅在独立空目标映射，不覆盖健康部署。B18 不保存安装 xattr，服务重新接线还须按原版本、UID和安装意向单独审核。

灾难恢复旧快照不等于本事务的程序回退。旧快照没有之后的新撤销、密码/token 变更及未观察到的远端写入；恢复后保持隔离，按独立维护记录与 Controller 对账并施加后续撤销，验证真实拒绝后才开放。详细采集/空目标恢复命令见 [B18](B18-recovery.md)和 [B16/RC4 对应路径](B16-RC.md)。

## 验收证据与适用范围

[独立最终报告](../../scripts/integration/coreupgrade/STATIC-V6-R1-RESULT.md)记录两平台升级/回退、原身份及发布路线保留、初始备份后的新撤销不复活；Alpine 另记录真实 `switching` 部分切换 SIGKILL 和 `resume --finish new`。Ubuntu 没有同项 SIGKILL 证据，其他全部故障点也未因本结论自动通过。Alpine 最初200秒夹具等待超时与正常 `resume --finish old` 保留，后续600秒有界预算下直接 rollback 再验通过（78.156秒）；这些不是对所有机器的 RTO 保证。

生产者8项定向测试/vet、9项交付检查、两平台受控冷还原 preflight 证明与独立全链结果分列：前者本机索引为 `.local/core-upgrade-handoff.json`，后者为 `.local/core-upgrade-platform-observation-v6-r1.json`。生产者冷还原夹具的缺失验证端点、OpenRC 收尾残留及处理保留在本机原记录，不用它们替代独立最终签收。v5 的两个真实拒绝及旧失败保持在[原报告](../../scripts/integration/coreupgrade/STATIC-V5-RESULT.md)，不覆盖或追认。

本轮为**单宿主共享内核隔离系统**，真实客户端使用显式本地 HTTP 代理、TUN off、客户端独占 `test.local → 127.0.0.1` hosts 映射，无 DIRECT 后备；完整默认 TUN 配置只做原生语法检查。当前批准的 DNS 配置/本地映射不代表正常外部 DNS、加密 DNS 启动与失效路径、独立主机 T04、实际国内/公网/NAT、OS TUN/IPv6/业务 UDP 已验。历史持续出口故障后原意向/共享策略最终恢复仍按 [T03-R06](../backend-delivery/T03-R06.md)和[历史范围清单](../backend-delivery/v1-core范围建议.md)保留待验，不由本次 Node 升级回退替代。

复跑构建命令继续保留：`python3 -B scripts/release/package-core-upgrade.py --name NEW_UNIQUE_CANDIDATE_NAME`（从仓库根执行）。构建机使用锁定 Go、原 B16 go.mod/go.sum、缓存模块、Python3/OpenSSL 与独立本地审核签名密钥；包内 `source.tar.gz` 含本工具源码/测试、原锁文件、入口/说明及构建脚本。脚本把 main.go/main_test.go 放到冻结模块根构建，不重编 Controller/Agent，已存在候选拒绝覆盖。该命令不是目标机安装步骤，本次文档收尾未重打包、修改签名内文、启动大构建或对外发布。
