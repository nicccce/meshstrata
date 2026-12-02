# B16 签名候选正式服务独立验收

只写本目录和 `.local/b16service/`。RC4、历史证据、宿主服务和全局日志策略不变。
输入为包负责人独立交接 `.local/b16-rc-handoff.json`；未消费目录里的未知公钥自证。

```sh
python3 scripts/integration/b16service/prepare.py .local/b16service/NEW
python3 scripts/integration/b16service/candidate.py .local/b16service/NEW
python3 scripts/integration/b16service/manage.py start .local/b16service/NEW
python3 scripts/integration/b16service/launch.py .local/b16service/NEW
```

prepare 从已停止的自有 Ubuntu24.04/systemd255、Alpine3.22/OpenRC0.62 根复制干净
用户空间，删去复制范围中的旧产品/专用账号、APT缓存和列表；原根不修改。外层0700、
新根0755，独立 inode。boot/init 使用原 Q1B 的专属 cgroup、mount/PID/UTS/IPC/net
隔离方式，Alpine 加入 Ubuntu 的自有 loopback-only 网络。实际 init 为各发行版的
/sbin/init，共享宿主内核；无 VM、公网、NAT、正常DNS或 OS TUN 声明。

candidate 检查独立给定的归档、bootstrap、公钥文件、Go verifier、外层清单/摘要，
调用交接普通入口验签全部外层/内层载荷，再检查角色与模板字节。整个候选只读挂载
到两个自有根；由普通签名入口 installer 完成专用用户/配置/服务安装，避免离线大包
重复复制。安装输入仅在0700/0600私有文件，令牌不进 argv/env；本次明确使用已支持的
--approve-local-policy，由夹具操作者认可本地受控计划，不宣称 UI/PTY旅程重验。

Controller 是同候选指定角色的普通生产 CLI，实际 /proc/PID/exe 绑定指纹；本轮没有
新增 Controller 自动服务模板。Agent 必须由已安装 systemd/OpenRC 模板启动，实际
UID、进程 exe、模板及 fd1/fd2 字符设备1:3均检查。外部 /proc 路径可能含 chroot 根
前缀，不能把它和内部 /opt 路径作字面比较。应用日志副本以实际 fd 去向判断，平台
自身生命周期消息不等于应用 JSON。systemd 负载按至少15.2秒启动间隔，遵守模板
StartLimitBurst=5/60秒，既不改 unit 也不复位其安全计数。

正常 Controller API 新建计划，普通安装 report 后显式 apply，取得 current ready。
随后测试默认字段缺省/实际流、正常 info、受限256B×3/总768B轮转、正式服务重启与
真实一秒空闲过期。完整默认20MiB/40MiB压力和七天/时钟回退复用B16既有单元证据，
本轮不在高水位宿主卷上重复灌写。

每节点的 logs 子目录单独挂载64KiB tmpfs，业务状态卷仍可写。显式4096B合法JSON
夹具种子和有上限的 filler 制造真实 ENOSPC；种子不是产品生成记录，也不是 writer
错误注入。健康仍可用并报告 LOG_NO_SPACE，删除filler后在同一Agent进程写日志恢复。
另用同一私有日志卷真实只读 remount 制造 EROFS。Ubuntu恢复父卷rw后普通重启
systemd服务，重新建立私有mount namespace并恢复ready；OpenRC共享mount namespace，
恢复rw并写入后验证同一Agent PID恢复ready。为了在原生
Agent中产生一条受控 WARN，临时把自有已安装 Mihomo 文件权限设为000，发送普通
Controller Observe 请求，使生产库存检查遇到实际 EACCES；finally恢复原权限并复核
字节不变。这只是产生记录的自有资源故障，不伪称正常业务成功或把它当日志盘错误。
随后在原权限下普通Observe恢复当前ready。没有改宿主时钟或填满宿主磁盘。

Controller 另外用40个真实坏TLS连接触发正常HTTP错误logger，检查受限512B×3/总1536B、
健康及输出副本。不是日志重放 API，也不修改正式产品代码。

launch 不论成功/失败均正常停止自己的服务/Controller，恢复并卸载自有日志卷，再
验证namespace PID1所属根/专属cgroup后收尾；原失败与私有材料保留。

保留前缀后的定向续验（仅针对本轮已安装、原 Controller/身份保留的状态）：

```sh
python3 scripts/integration/b16service/manage.py start .local/b16service/run1 --resume
python3 scripts/integration/b16service/launch.py .local/b16service/run1 .local/b16service/run1/test2
```

续验引用 test2 已证明的同候选真实安装/report/apply前缀，原样恢复 Controller 配置和
身份；不会重建节点、写库或把第一次 fail 改为 pass。若 Controller 原角色或配置不匹配
则停止。reset-own.py 仅用于最初夹具识别失败后的已停止自有根：小型配置/身份/模板
完整移出保留，只有与签名包逐字节相同、可重建的安装二进制副本清除；不是升级工具。

只读恢复诊断原件为test3/test4：前者只恢复父namespace后等待同PIDready超时；后者实验性直接恢复服务namespace后，对所有同路径mount记录的rw断言停止。最终测试按正常systemd重启恢复，原fail不改写。test5引用test3已通过的Ubuntu默认/受限轮转、一秒空闲清理与ENOSPC同PID恢复，续跑其余步骤。
