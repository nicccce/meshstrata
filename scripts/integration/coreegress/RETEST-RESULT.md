# Controller 增量：终态失败后原清理意向恢复，独立复验通过

本次可签收该本地专项：先保存旧任务真实 Applied / RELEASE_FAILED 终态，再只恢复同一出口，**22.826580 秒**内原逻辑意向经后继任务 cleanup confirmed，业务预留 released 且实际可重绑。A 仍拒绝，B 原身份继续转发，共享引用保留；最后合法引用解除后的真实回收也通过。

本轮仅运行这一条有判别力的终态失败用例，没有重跑短时 pending 对照。原 B16 失败、历史 D07/T03-R05 和旧状态原样保留；新结果不将历史失败文件改成通过。

机器证据：[run2/acceptance-result.json](/root/meshstrata/.local/coreegress/run2/acceptance-result.json)。调度观察：[core-egress-recovery-retest-observation.json](/root/meshstrata/.local/core-egress-recovery-retest-observation.json)。原 B16 结果见 [RESULT.md](/root/meshstrata/scripts/integration/coreegress/RESULT.md)。

## 候选与独立验证

复用已解包的小型 Controller 候选、原签名 B16 Agent/Mihomo，不构建、不复制系统根、不替换系统已安装服务。

| 对象 | 独立核对的 SHA256 |
| --- | --- |
| Controller 增量归档 | `79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee` |
| 新 Controller | `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0` |
| 本地审核公钥 | `d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781` |
| 增量 manifest | `e5319a49f9d2d7c55471e7ca06ffc4180d4f901f65f6acda9e7e612d2e549f2b` |
| 签名清单 | `a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce` |
| 原 B16 Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| 固定 Mihomo | `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa` |

信任来源为本轮交接中明确认可并在验收脚本独立固定的公钥指纹；不是仅信任随包公钥。系统 OpenSSL 验证 Ed25519 清单签名，再核对清单所有文件；归档、角色、manifest、清单摘要均与交接一致。运行前重新验证原 B16 签名包；增量 Controller 的签名证明与原包证明分列，不将新角色冒充原 B16 签名字节。

实际运行版本：Controller `i04-egress-recovery-controller-egress-recovery-v1`，commit `5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.13cb4a9be79e4b33`，build `2026-12-01T18:36:08Z`。Agent 保持 `i04-b16-local-rc1` / `5017722…+working-tree.4a4dd021056dc202` / `2026-11-30T14:32:27Z`。Mihomo 保持 `v1.19.33 linux amd64` / Go `1.26.10` / `with_gvisor`。

故障前及恢复后的 `/proc/PID/exe` 实际摘要匹配上述角色；Controller 与两台 Agent 的 PID、start、argv 摘要、执行文件 inode/hash 前后相同。不是只验证磁盘上的文件，也没有用重启触发恢复。

## 实际流程与时间线

UTC 日期为 2026-12-01，对应北京时间 2026-12-02 凌晨。新自有 namespace 和私有状态，每个阶段使用普通 Controller/Agent、真实 mTLS/worker、真实固定 Mihomo。一条双跳 SS2022 路线配认证 HTTP 出口，两个独立订阅 A/B，实际共享一个内部 link。两份正式 HTTPS 完整配置下载、语法校验和真实受控响应先取得阳性。

| UTC 时间 | 操作与持久事实 |
| --- | --- |
| 19:42:15.664452 | 停止自有 HTTP 出口监听；此前取得当前观测与两条真实客户端阳性。 |
| 19:42:16.158941 | 约 0.494 秒后唯一 DELETE A，原 body/key 保存；A 下载和 download-link 拒绝，B 业务因出口停机失败。此后没有重发 A DELETE。 |
| 19:42:19.244614 | 原 cleanup generation=0，原任务 `task_2c2d3ba7b90f249211c5114f9d631e49`，pending。 |
| 19:42:29.794486 | 原任务已失败，持久意向推进 generation=1、清空当前 cleanup_task_id，继续 pending；逻辑 cleanup ID 未变。 |
| 19:43:46.997968 | 出口仍关闭时，按确切旧 task ID 保存正式 DTO 与只读 SQLite 回执：failed、Applied=1、verification=failed、rollback=failed、cleanup=pending、RELEASE_FAILED。不是用 task_id=null 的 pending 代替前提。 |
| 19:43:47.526291 | 关闭窗口约 90.828 秒后，只恢复同一 HTTP 地址、端口和凭据；独立认证 CONNECT+echo 成功。 |
| 19:44:08.200712 | 同一 intent/cleanup ID、generation=1 取得后继任务 `task_0601e027925978f9965f83eb42e24008`。 |
| 19:44:10.351958 | 后继任务 succeeded、Applied=true、verification=verified、cleanup=confirmed。恢复至首次观察确认约 22.826580 秒。 |

原 intent 为 `intent_d55c760e5b51c678d97b585d1fec2bbb`，cleanup ID 为 `cleanup_a029407489288a485827e401c77f8169`，全程保持。原 identity/entry/listener/generation、grant digest 和 Origin task 绑定不变；原失败任务仍为 failed，未被改成 succeeded。合法后继 generation/task 与新 DELETE 意向明确区分。

故障期间 A 入口关闭、B 入口仍监听，独立证明 A 入口拒绝；恢复后 A 原完整配置三次新连接仍拒绝，原下载404，B 原配置真实转发及下载正常。B 的 identity/generation/port/install task 不变。原内部 link active，publication/B 引用与内部端口绑定保留。

A 的端口11383同时满足 `state=released`、真实 `cleanup_confirmed_at` 和实际 `SO_REUSEADDR` 重绑；没有只以无监听或工具停机替代业务回执。

测量阶段不写 SQL、不重启 Controller/Agent、不重新 validate 出口、不轮换原意向或创建替代身份。SQLite 只读查询同时记录节点 reconciliation/epoch/digest、grant Origin、认证 restriction 结果和目标 phase，保留于逐秒私有时间线。

## 最后引用与收尾

A 收敛及 B 幸存证明完成后，另行正常撤销 B，等待其真实确认，再归档原路线。最后一个内部 link 的 cleanup task succeeded、Applied=1、cleanup=confirmed、无错误且有 confirmed_at；一个 publication 引用、两个 entry 引用全部 released。三个业务预留全部 released、有确认时间且实际可重绑。旧失败任务的历史 pending 回执保留，不要求历史失败回执改写成成功。

业务释放证明取得后，才正常停止自有产品进程。停止 namespace 前已无本轮 Controller/Agent/Mihomo 进程；随后自有 PID namespace 和空 cgroup 删除。宿主 `/etc/resolv.conf`、`/etc/hosts`、网卡及完整路由前后相同；不访问外部目标，不改宿主 DNS/TUN/网络。

本轮开始时根卷约75 MiB、`/tmp`约324 MiB；结束时分别剩72396800和331194368字节。仍使用自有384 MiB内存限额与192进程限额；memory.events max=874、sock_throttled=316，OOM/oom_kill为0，实际条件如实保留。总用例约162.598秒，恢复确认耗时不包含后续授权对照、最后引用清理和工具收尾。

8份日志按60个非空已知敏感值模式扫描无命中；新公开源码/报告及机器结果另扫无命中。原 B16 报告、脚本和 run1 机器证据等8个保护文件摘要不变。新增脚本 AST 检查通过，无暂存、提交或 push。

## 复验材料和适用范围

私有目录：`/tmp/meshstrata-coreegress-sbch9gbg/terminal1`。其中 `terminal-failure-before-restore.json` 绑定恢复前确切失败回执，`timeline.jsonl` 绑定后继任务与逻辑意向，`after-restore.json` 与 `after-last-reference.json` 绑定引用、预留和实际回执；完整配置、原请求与秘密留在私有目录。

最短入口为 `retest.py <新私有run目录> --name terminal1 --mode closed --down-budget 90`。先用现有 `prepare.py`、`manage.py start ... server` 准备新的自有隔离环境，按 [README.md](/root/meshstrata/scripts/integration/coreegress/README.md) 的 namespace/cgroup runner 将脚本换为 `retest.py`；不要覆盖 run1/run2。候选与公钥摘要固定于脚本；若未到达真实终态前提，会在恢复出口前停止并报告，不计为该分支通过。

本结果足以签收**该 Controller 本地增量与固定 B16 Agent/Mihomo 组合下的终态失败恢复专项**。它不是完整发行包、管理员离线升级或 B18 恢复绑定的验收，也不代替外部 T04、独立内核主机、默认 TUN 或完整协议矩阵。
