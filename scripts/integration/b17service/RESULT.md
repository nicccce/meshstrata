# B17 独立验收准备：等待可执行候选，无产品结论

2026-11-30，Asia/Shanghai。已完成自有隔离实例、服务/进程/持久状态断言及空间计划，
尚未安装 B17 Controller 服务。当前交接状态为
`contract_ready_implementation_in_progress_not_executable_candidate`，`addon_sha256=null`。
五分钟可执行交接等待已结束；未将等待记为产品失败或通过。node-only 保持引用上轮
已接受 B16 的固定证据，没有重跑其日志/备份/协议矩阵。

固定 B16 角色包 `48b58d2e…` 已再次通过独立给定指纹、外层/内层验签及角色核对，
Controller 仍为 `50ca5ce8…`、Node manifest 为 `7babec43…`。新增服务层的模板契约
已给出：systemd `64b31f00…`，OpenRC `4257f3c7…`；但尚无可执行 addon 的签名/摘要
和最终安装参数。未运行移动开发源码或未经交付的编译产物。

准备源码仅在本目录，私有证据 `/root/meshstrata/.local/b17service/run1/`。准备状态
摘要 `/root/meshstrata/.local/b17-service-prepared.json`，空间测量 `space-plan.json`，
原源保护指纹 `environment-prepared.json`，各真实 init 预检和收尾分别在
`{ubuntu,alpine}-environment.json`、`{ubuntu,alpine}-teardown.json`。

两平台均已实际启动发行版 /sbin/init 并检查版本：Ubuntu24.04.3/systemd255.4、
Alpine3.22.2/OpenRC0.62.6。新PID/mount/net/cgroup/UTS/IPC独立，平台串行。
只复制自有小型可写etc/var，新根合计约8MiB；旧B16实例的usr/bin/sbin/lib只读
bind进各自私有mount namespace，没有复制大根或将旧状态挂为可写。Alpine仍无
OpenSSL。两套旧B16根原先已停止，预检后原配置、身份、材料和二进制hash均未改变。

首次薄根预检在宿主读取/etc/os-release时，因该symlink指向仅在实例内部挂载的/usr
而失败。修正为从/proc/INIT/root读取后，两平台均通过。该问题仅属夹具路径视图，
没有 B17 产品运行或产品断点。

当前根卷约488MiB。按实际锁定的Controller/Node二进制大小、addon契约上限20MiB、
状态/日志预留16MiB测算，两套both实例可保留约170MiB，超过128MiB最低余量。
若最终契约要求四套完全独立的磁盘二进制副本，则维持该余量还差约25MiB。届时可
在自有受限tmpfs承载可重建的额外角色二进制并保留用户数据，或报告实际缺口后仅
继续不增加大文件的检查；未实施宿主磁盘写满测试，也不清理其他任务文件。

交接确认的行为契约为独立 `meshstrata-controller` 与原 `meshstrata-node` 服务。
both 首段启动并初始化 Controller，缺节点输入时退出3/`node_setup_required`，随后
用受限节点输入继续冻结 B16 Installer。后续验收将按冻结契约核对是否允许同一
Controller 安装从 controller-only 继续 both；不会推定原地升级或改动所有权标记。

最小用例已明确：

1. 正常安装controller-only；核对实际UID/进程、模板、所有权manifest、HTTPS健康和正常管理员登录。
2. 用普通业务操作建立持久记录；普通服务重启后核对记录、原CA/密钥和身份保持，再按同一命令重复安装。
3. both两段式部署；同机节点正常控制连接，服务健康与业务转发分别记录。
4. 停Controller时Agent服务/进程仍在，Controller恢复后原身份重连；停Agent时管理端原进程与HTTPS仍可用，最后正常恢复。
5. 两平台串行，保留每个首断点和实际候选/角色/manifest指纹；正常收尾自有实例。

当前尚缺的续验输入是 `.local/b17-controller-service-handoff.json` 中可执行就绪状态、
非空完整addon摘要、独立审核信任/签名、最终入口命令与受限admin/node输入格式。
观察到这些后先验签，再适配并执行正式安装用例。仅有本轮准备不能扩大RC适用角色，
controller-only和both均待验；原B16/node-only与RC4界限保持原样。

所有本轮自有init/进程/cgroup已停止/移除。没有宿主或历史远端安装，没有产品修改、
暂存、提交或push。外部T04、全备份和四协议矩阵均未追加。
