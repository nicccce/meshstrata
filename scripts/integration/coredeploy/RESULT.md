# 修复版实际交付链：Ubuntu 通过，Alpine 服务状态分歧待定位

**不能整体签收当前候选的双平台/both 声明。** Ubuntu/systemd 的新正式入口、实际 both 安装、有效/撤销业务、新 B18 profile 冷备与空目标恢复通过。Alpine/OpenRC 的 Controller 首装、同输入续装回执和 Controller-only 数据恢复已有阳性，但正常操作后的 OpenRC 状态与真实 Controller/HTTPS 不一致，保留为本地签收阻塞；未唯一归因于产品或隔离夹具，未代修产品。

机器结果：[acceptance-result.json](/root/meshstrata/.local/coredeploy/run1/acceptance-result.json)。产品交接：[core-egress-deploy-observation.json](/root/meshstrata/.local/core-egress-deploy-observation.json)。私有运行状态在 `/tmp/meshstrata-coredeploy-r4_rhf0i`，索引为 `/root/meshstrata/.local/coredeploy/run1`。

本轮不重复已接受的22.83秒终态恢复故障专项，不做跨主机或已有安装原位升级。旧 B16/B17 工作情况、旧原始报告和原组合证据不替代本轮新组合。

## 交付与版本绑定

使用已解包 `egress-service-profile-v1`，原 B16 完整包与 Controller 增量分别只读引用，没有复制整包、改签名清单或替换系统安装。先独立固定交接公钥指纹、入口/工具/清单/manifest/归档摘要，验证 Ed25519 签名及所有签名文件；两个平台内又实际执行新 bootstrap 的 verify，分别验证 Node、Controller delta、Recovery 三个原始输入。

| 对象 | SHA256 |
| --- | --- |
| 新交付归档 | `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb` |
| bootstrap | `9e507c13a1ac9f7dce3d76943611e0f1b65f2c71fe4ccbbf680b832d81efd543` |
| 新服务工具 | `83a82e2eff609dadb61858557081997512460145a6905fb85e0a813adbe6ac4b` |
| 独立本地审核公钥文件 | `f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14` |
| 新签名清单 | `f4ee673f8ad6f58b9f37de5e20ac1dee6faa9f216f96d3b834a8d513b0f4b24b` |
| 新 manifest | `f04b329cc33731fe0e18c61baa6f314a3791dd33e6afb85710a466f86baa2f7e` |
| 实际 Controller | `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0` |
| 固定 Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| 固定 Mihomo | `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa` |
| 固定 B16 Recovery | `e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21` |

本地审核信任来自明确交接并独立固定的指纹，不是仅因公钥随包存在而认可，也不宣称生产发布信任。新 manifest profile 为 `b16-egress-controller-v1`：原 Node 清单 `7babec43…`、Controller 增量清单 `a53228cf…`、原 Recovery 清单 `d166c2f7…`，与编译适配器的固定角色一致。

实际版本：Controller `i04-egress-recovery-controller-egress-recovery-v1` / `5017722…+working-tree.13cb4a9be79e4b33` / build `2026-12-01T18:36:08Z`；Agent `i04-b16-local-rc1` / `5017722…+working-tree.4a4dd021056dc202` / build `2026-11-30T14:32:27Z`；Mihomo `v1.19.33 linux amd64`、Go1.26.10、with_gvisor。版本命令输出与实际运行进程 exe 摘要分列绑定，完整值在机器结果。

## Ubuntu/systemd：完整组合通过

Ubuntu24.04.3/systemd255.4，独立 RAM 薄根与 PID/mount/net/cgroup/UTS/IPC，旧发行版静态目录只读共享。实际执行正式 controller-only 安装、HTTPS CA/SAN 验证和管理员登录，再执行 both 首段退出3，准备新节点的正式 setup plan/独立认可的控制CA/0600受限输入，经新入口调用冻结 Installer 续装。真实 report 接受、显式 apply、current ready 均完成。计划由正式 API 生成；本轮未新跑浏览器 UI，原 B17 UI 输入行为仅作为未变部分的独立旧证据。

安装服务实际 Controller UID997、Agent UID996，角色进程非root、stdout/stderr为null，模板与原 B17 指纹一致。运行中 `/proc/PID/exe` 分别匹配新 Controller 与固定 Agent；原生节点 Mihomo 实际进程匹配锁定字节。Node 包中附带的旧 Controller 字节保持原样，未拿补丁替换 Node 包文件。

一条单节点 VLESS/REALITY/Vision 路线、两个独立订阅均由正式 HTTPS 入口下载完整配置，固定 Mihomo 取得受控响应。之后正常撤销一条并等待真实 cleanup confirmed；其 URL404、原凭据拒绝，另一条实际转发正常。该已撤销状态与有效状态一起进入同一冷备点。

经正式新入口停止 Controller、Node及其owned runtime，核对选定进程消失后调用 `recovery-keygen`、带 `--agent-config` 的 backup；源配置/数据库/身份/checkpoint等摘要不变。综合归档 components=2，backup_id `b1045ab83b10419bf94ec8a089f4c355`，SHA256 `2d7f0f25dd244e3a68445aaa6739978aa902398c9b901246763b5777745b411d`。内层 B18 回执 backup约3.038秒、restore约2.172秒，不作为整个维护窗口或RTO。

错误角色（将合法签名 Recovery 目录当 Node 目录）被新入口拒绝；同一有效归档、同一恢复钥匙交给原 B16 Controller profile 的普通 Recovery restore 亦被拒绝。两者都未创建目标，源关键文件摘要相同；这是目标/业务状态的写入前拒绝，工具自身的私密验证暂存不算业务目标。

正常新 profile 恢复到原先不存在的 `/srv/recovered`。随后在独立空恢复视图中按 receipt 的原逻辑 Node state 路径映射恢复 image，以原 Controller/Agent UID运行同一验证角色的普通CLI。管理员正常登录；原发布Pin、Node身份/材料/checkpoint钥匙及密文摘要保持；当前节点观测、有效完整订阅的新连接与预期响应通过；已撤销 URL 和旧凭据继续拒绝。恢复后 Controller/Agent/Mihomo 的实际进程字节及UID再次匹配。B18回执声明管理员sessions失效，本轮续验未另行重放源cookie，不把新的未登录401扩大为独立旧cookie测试。

首轮恢复运行在执行产品前被夹具挡住：`nsenter` 从宿主路径打开视图根，未看到目标mount namespace中的绑定，报告找不到`/bin/su`。只读探针证明同一视图通过该init的`/proc/.../root/../view`可正常执行。仅改夹具路径，复用原安装、原备份和同一已恢复image续验通过；不重新安装、不换身份、不重做备份、不改产品。失败原件 `ubuntu-journey1` 和续验 `ubuntu-resume1` 均保留。

## Alpine/OpenRC：明确保留服务状态分歧

Alpine3.22.2/OpenRC0.62.6，同一新入口完成验签、Controller-only首装、专用UID100实际进程、正常受信HTTPS登录和both首段退出3；整个目标没有OpenSSL，未安装Python/Go/OpenSSL来掩盖依赖。

第一次 `install_both_continue` 在Node安装前返回1/`B17_HTTPS_OR_SERVICE_UNAVAILABLE`，原件 `alpine-journey1` 保留。

唯一一次定向续试保留原安装意向、plan/token/CA/节点ID及输入SHA，没有重发身份或重计划。**这次正式入口实际退出0/`both_installed`**，冻结 Installer 报告接受，显式apply及current ready也已到达。失败出在随后Controller的独立OpenRC服务快照：`rc-service meshstrata-controller status` 返回3/“stopped”，而真实owned Controller及HTTPS仍在。原raw result的`formal_both_continue`阶段包含这个后置断言，不能把它误报为第二次Node安装失败。

同网络、同init/proc视图内34个实时样本的HTTPS均为200，OpenRC为0的10次、为3的24次。真实PID/start/UID/exe摘要、输入、完整入口回执及后置失败输出保存在 `alpine-journey2`。模板指纹与原B17相同；未唯一定位产品、监督进程或隔离环境之间的根因，不宣称已修复，也不拿旧B17 Alpine通过覆盖本次异常。

源停止后，另做**Controller-only**新 profile 冷备与空目标数据恢复，原UID普通CLI登录及节点目录记录读取通过。components=1，内层backup约2.999秒、restore约2.384秒。该阳性不包含Node镜像或有效/撤销业务恢复，不能代替Alpine综合both恢复。没有第三次安装重试、手工重置OpenRC状态或将普通CLI运行冒称已恢复系统服务。

## 资源、收尾与复跑

根卷实测从约18MiB逐渐降至约8MiB；安装、日志、钥匙、归档及恢复目标全在自有RAM区。单平台程序副本146786598字节；Profile调用另有Controller+Recovery和服务工具暂存，约63MiB，实际小型数据另计。每次调用重新核对可用空间，目标调用前满足128MiB临时空间合同，夹具为瞬时程序/数据暂存保留至少64MiB。没有复制全量包或大根，不同时保留两平台程序副本，不清理其他会话资源或历史数据。

所有自有Controller/Agent/Mihomo、init及cgroup均已停止。Alpine状态分歧后，正常服务stop不能即时证明进程退出，收尾只向按root/PID/start核对的本轮残留Controller发送SIGTERM；此操作只算资源收尾，不算服务健康通过。真实应用停机后、namespace退出前后均复核无残留。

重新核对每份自身程序副本与原验签输入、root/0755/独占inode后，仅回收8份可精确重建的程序，共293573196字节。Ubuntu84份、Alpine50份受保护配置/状态/身份/恢复image文件hash不变；原归档、恢复钥匙及所有输出保留。冷证据根的程序在再次启动前须用本目录 `binary_cache.py restore <run> <platform>` 精确重建；该夹具命令不是产品升级或B18恢复。

结束时根卷余8298496字节，`/tmp`余293720064字节。按当前 `prepare.py` 的298MiB起步保护门槛，新建完整复跑还需约18MiB临时空间；只读检查现有证据无需该复制峰值。没有擅自删除旧状态来制造空间。

70份日志/命令输出按101个已知非空敏感值模式扫描无命中，新公开材料另扫无命中；旧B16源配置、身份、材料和角色摘要再次一致。源码AST检查通过，无产品修改、暂存或push。

复跑在新自有薄根使用 `prefix.py` → `journey.py`，输入来自 `.local/core-egress-deploy-handoff.json` 经独立固定和验签后的正式命令；Ubuntu原镜像续验见 `resume_restore.py`。Alpine首个待解决门槛是正常续装后的管理器状态与真实服务一致性，应先保留实时HTTPS/OpenRC/PID事实，不再扩展协议/平台矩阵。恢复后的数据按原UID运行普通CLI，**没有**被接线/领养为B17系统服务；不涉及外部T04或原位升级。
