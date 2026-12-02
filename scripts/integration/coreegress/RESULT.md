# B16：出口故障后原撤销意向恢复的本地验收

结论：**存在本地签收阻塞。已 Applied / RELEASE_FAILED 的旧清理任务之后，只恢复原受控出口，原意向在 90 秒窗口内仍 pending，预留未释放。** 短时 pending 的对照正常收敛，不能代替失败任务分支。两条用例结束，不扩大矩阵，也不推断永久无法恢复或唯一根因。

执行时间为 2026-12-01 UTC（日志含 +08:00 时间戳，比较时统一转换）。机器结论：`/root/meshstrata/.local/coreegress/run1/acceptance-result.json`；调度交接：`/root/meshstrata/.local/core-egress-recovery-observation.json`。

## 固定候选与隔离

归档 `meshstrata-b16-local-rc1`，已锁定 SHA256 `48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e`。本轮重新使用独立固定公钥、固定校验器验证签名和签名载荷，角色文件 hash 与实际运行进程 `/proc/PID/exe` 绑定；无构建或产品源码修改。

| 角色 | SHA256 |
| --- | --- |
| Controller | `50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa` |
| Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| Mihomo | `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa` |
| 独立信任公钥 | `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678` |
| 校验器 | `01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2` |

实际双 CLI 版本 `i04-b16-local-rc1`，commit `5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.4a4dd021056dc202`，build `2026-11-30T14:32:27Z`。Mihomo `v1.19.33 linux amd64`，Go `1.26.10`，`with_gvisor`。

两条用例串行，在同一个自有 PID/mount/network namespace 内各用新私有状态，只有私有 loopback、无外部路由。每例普通 CLI 管理一个 Controller、两台 Agent；一条双跳 SS2022 路线、同一认证 HTTP 出口、两个独立订阅 A/B，实际保留同一个内部 link 的两个入口引用及 publication 引用。使用正式 HTTPS/CSRF/mTLS/API/worker，不写 SQL，不使用 seed。SQLite 查询只读取持久事实。

两份正式入口下载的完整配置均经固定内核校验，且各自完成真实受控响应。客户端沿用既有释放验收的 TUN-off、显式 loopback mixed-port、仅客户端 `test.local` 映射；完整原始默认 TUN 配置另外保留。该设置不作为新的 DNS/TUN 验收，不访问历史远端或外部目标。

开始时根卷可用约 211 MiB，`/tmp` 约 341 MiB，MemAvailable 649168 kB。复用只读角色，不复制系统根目录。自有 cgroup 设置 memory.max=384 MiB、pids.max=192；记录 memory peak 达到该额度、memory.events max=277、sock_throttled=61，OOM/oom_kill 均为 0。对照也使用相同资源边界；结论限于该实际环境，不隐去限额和回收压力。

## 用例一：终止失败后的原意向，仅恢复出口

| UTC 时间或测量 | 实际行为与证据 |
| --- | --- |
| 14:08:27.496567 | 关闭自有 HTTP 出口监听，地址/认证材料保留；此前已取得当前出口观测及双客户端阳性。 |
| 14:08:28.002307 | 约 0.506 秒后发出唯一 A DELETE；保存原请求及幂等键，此后测量阶段不重放、不轮换。A 下载和 download-link 均404。B 业务因出口不可用失败。 |
| 故障窗口内 | A TCP 入口关闭，B 入口仍监听。这是独立于出口不可用的 A 入口拒绝证据，不能仅凭业务超时归因撤销成功。 |
| 14:09:56.892002 | 在出口仍关闭时，按已经出现过的确切旧 task ID 只读保存失败回执：`state=failed, applied=1, verification=failed, rollback=failed, cleanup=pending, error_code=RELEASE_FAILED`。 |
| 14:09:59.797114 | A DELETE 后观察约 91.15 秒，只恢复同一 HTTP 地址、端口、用户名/密码。独立认证 CONNECT+echo 成功。Controller/两台 Agent 的 PID、start、argv 摘要、执行文件 inode/hash 均与故障前一致。 |
| 恢复后观察 90.815 秒 | 原 intent 的 ID、cleanup ID、entry/identity/listener、generation、revoked_at 均保持；cleanup pending，当前 cleanup_task_id 为空，未取得新的确认回执。没有再次 validate 出口、DELETE、重启或新授权。 |
| 观察窗口结束后、工具收尾前 | B 原身份真实转发成功，原 identity/generation/port/install task 不变；A 原配置三次新请求拒绝、原下载404。共享 link active，publication 与 B 引用仍在，内部端口仍 reserved 且实际绑定。 |

旧失败 task 为 `task_4fd58d0b527a8acbef67e3d6e8752444`。旧回执既有明确时间窗，也有此前正式 API 返回该 task 的关联，符合本轮需要的已 Applied / RELEASE_FAILED 前提。

首次产品断点为**只恢复出口后的 90 秒原意向观察未收敛**。A 的入口端口 29459 实际可用 `SO_REUSEADDR` 重绑，但其 `port_reservations.state=reserved`、`cleanup_confirmed_at=null`，所以物理端口已无监听，业务预留仍未释放；不能称为完整释放通过。

Controller 安全日志出现 `GRANT_ORIGIN_UNCERTAIN`，并有 observation busy/backoff/unavailable 事件。第一条该码发生于出口关闭期间；这里只保留时间关联和码，不将日志共现当作已确定的唯一根因。

## 用例二：任务终止前恢复的对照

独立新状态，保持同候选、同双跳结构、同两订阅及相同限额。14:14:21.971384 关闭出口，14:14:22.459378 唯一 DELETE A；故障观察约 5.105 秒后，于 14:14:27.901964 仅恢复原出口。原进程不变，未重放 DELETE 或重新验证出口。

恢复后约 **2.141 秒**，原 cleanup task `succeeded`，Applied=true、verification=verified、cleanup=confirmed；A 端口 29970 的业务预留 released、有 confirmed_at、实际可重绑。A 拒绝，B 原身份与实际转发正常，共享 link/publication/B 引用保留。后续单列正常 B 撤销及路线归档，均完成后才做进程收尾。

该用例未达到终止失败的 RELEASE_FAILED 前提，结果保留为 `pass_pending_branch_terminal_failed_task_prerequisite_not_reached`。它支持短时 pending 恢复，不能反向关闭用例一。

## 夹具限定、原件和复跑

用例一最初 API 采样器只查询当前 intent 引用的 cleanup task。worker 清空该引用后，采样器漏掉旧任务的终态，导致 raw result 两个分支布尔值为 false。**未将 raw 文件改成通过或覆盖。** 在同一故障窗口、恢复前，另按原已返回 task ID 查询只读 SQLite，保存完整限定回执，证据为：

`/tmp/meshstrata-coreegress-_oasm45p/closed1/old-task-down-independent.json`，具体绝对路径在机器结果中。

本轮启动时脚本字节另存 `/root/meshstrata/.local/coreegress/run1/run-at-launch.py` 及其摘要。当前 `run.py` 已修正为始终观察所有已出现的旧 task ID，并将出口关闭保持到指定预算结束；没有为修正采样器而重跑同一产品输入。用例二实际使用修正采样器。

私有状态包含原请求、HTTPS 日志、完整配置、逐秒意向/任务/引用/端口时间线、实际进程字节证明和故障后的原数据库；外层0700。公开不输出配置、密码、token、私钥或订阅能力 URL。

最小复跑需一个新的自有 namespace/cgroup、相同已验签 B16 字节和可用内存/空间。运行入口为：

```text
python3 -B scripts/integration/coreegress/run.py <新私有run目录> --name closed1 --mode closed --down-budget 90
```

必须先用本目录 `prepare.py`、`manage.py start ... server` 准备隔离，进入该私有 mount/net/PID namespace 并将 runner 放入其 cgroup。完整命令见 README。该脚本创建自己的受管节点/路线/订阅并走正式 API；不修改历史现场、不冷重装替代恢复、不使用数据库注入。比较步骤的关键是故障前双阳性、单次 DELETE、旧失败任务回执、同地址凭据恢复和保持全部原 PID。

## 收尾与签收范围

用例一在首次断点之后，独立的 B 正规清理也在其90秒预算内保持 pending；raw failure 指向该收尾等待，原 product_breakpoint result 与首次失败证据保留。这不覆盖或替换此前 A 断点。

两条用例的自有 B16 产品进程均先通过正常工具停止，随后 PID namespace 与空 cgroup 删除。宿主 resolv.conf、hosts、网卡与完整路由前后相同；未改宿主 DNS/TUN/网络。进程退出导致的端口关闭不计作业务清理成功。结束时根卷可用 193691648 字节、`/tmp` 可用 343318528 字节；所有小型私有状态及旧报告保留。

16份日志按114个非空敏感值模式扫描无命中；7份受保护旧报告/证据 hash 不变。脚本 AST 检查通过，无暂存、提交或 push。

可接受本轮授权拒绝、幸存身份保护、共享引用保留及短时 pending 恢复；**不能签收终止失败任务仅恢复出口后的清理收敛门槛。** 下一步应由产品方基于保存状态排查并给出修复候选，再定向复验该分支；不需要重跑整个协议/平台矩阵，也不构成外部 T04 结论。
