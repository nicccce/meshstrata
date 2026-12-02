# 修复版交付链与 B18：独立小型验收夹具

工作区 `.local/coredeploy/run1`，可写薄根和后续产品状态位于其 `ram-base` 指向的本轮私有 `/tmp/meshstrata-coredeploy-*`。旧 B16/B17 状态及旧验收报告不修改。正式交接入口为 `.local/core-egress-deploy-handoff.json`；其未出现前，环境准备不等于产品通过或失败。

已准备 Ubuntu/systemd 与 Alpine/OpenRC 的独立可写 etc/var/opt，发行版 usr/bin/sbin/lib 只在自有 namespace 只读共享。两平台真实 init 预检已串行完成并收尾；未安装产品、未启动 Controller/Agent。初次读取旧自有专用 UID 身份摘要被 sandbox 拒绝，正常工具审批后续完；重复 copytree 遇到已有软链接的夹具错误亦已修正，未影响产品或旧状态。

磁盘预算：按固定 B16 Node 与新 Controller 的实际大小，单平台 both 安装程序合计146786598字节；另预估24MiB小型状态/备份/恢复暂存，增量峰值171952422字节。准备后 `/tmp` 可用324493312字节，预估峰值仍余152540890字节，保留128MiB。该预算不复制发行包或完整根文件系统，不同时保留两套安装程序。根卷只写小型索引和源码，安装、日志、归档、恢复目标全部位于自有 RAM 根。正式消费交接前须重新测量。

```sh
python3 -B scripts/integration/coredeploy/manage.py start /root/meshstrata/.local/coredeploy/run1 ubuntu
python3 -B scripts/integration/coredeploy/manage.py stop /root/meshstrata/.local/coredeploy/run1 ubuntu
python3 -B scripts/integration/coredeploy/manage.py start /root/meshstrata/.local/coredeploy/run1 alpine
python3 -B scripts/integration/coredeploy/manage.py stop /root/meshstrata/.local/coredeploy/run1 alpine
```

这些命令需要正常 namespace/cgroup/mount 工具审批，仅针对自身带标记的薄根。不得在宿主或历史目标执行安装命令。`support.Instance` 只接受该 owner 和实际私有 init，能够核对真实 UID、服务模板、进程 `/proc/PID/exe`、文件描述符和节点身份摘要。

交接出现后，先独立固定公钥/入口/角色/manifest/归档指纹并验签，再执行交接声明的真实安装与备份/恢复命令。最小业务数据包含有效与已撤销的独立订阅；实际新安装 Controller、Node/Mihomo 字节分别绑定。冷备应真正停止选定服务与自有 runtime，在空目标恢复后以普通管理员登录并实测有效转发和撤销拒绝，错误版本/角色需拒绝且不留下目标或修改源。B18 不自动建立用户或重新接线服务，具体角色/平台支持由最终交接决定，不能用旧组合替代新组合。

当前准备摘要 `.local/core-egress-deploy-prepared.json`。交接缺失时只保留等待状态；不猜测正式命令、改包、写业务库、重复出口故障专项或扩大 T04/协议矩阵。若需要回收空间，仅在本轮服务正常停止并重新验签/比对后处理本轮可重建的安装程序副本，保留配置、身份、归档及所有证据，并留下收据。
