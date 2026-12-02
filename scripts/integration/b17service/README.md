# B17 controller-only / both 独立服务验收夹具

独占源码本目录；运行证据 `.local/b17service/`。B16/node-only 与 RC4 原结果不改写。
候选合同入口为 `.local/b17-controller-service-handoff.json`；没有交接时只做环境准备，
不把临时缺产物记为产品失败或通过。

薄根采用上轮已停止的自有 B16 用户空间，只复制可写 etc/var（合计约8MiB），
移除复制范围内的旧产品/专用账号；usr/bin/sbin/lib等静态目录在新 mount namespace
只读 bind。原状态从未挂载为可写根，旧节点配置/身份/二进制在准备时记录hash。
新实例的 opt、状态、账号、/run、/dev、/tmp、网络及cgroup均独立；两个平台串行。
当前已有真实 Ubuntu24.04.3/systemd255.4 与无OpenSSL Alpine3.22.2/OpenRC0.62.6
init 启动预检，结束后仅自有init及cgroup收尾。没有复制大根或安装宿主服务。

```sh
python3 scripts/integration/b17service/prepare.py .local/b17service/NEW
python3 scripts/integration/b17service/manage.py start .local/b17service/NEW ubuntu
python3 scripts/integration/b17service/manage.py stop .local/b17service/NEW ubuntu
python3 scripts/integration/b17service/manage.py start .local/b17service/NEW alpine
python3 scripts/integration/b17service/manage.py stop .local/b17service/NEW alpine
```

准备检查实际/proc root、namespace PID1及专属cgroup，拒绝宿主PID1。薄根的/etc/os-release
可能指向只在实例内部挂载的/usr，须从/proc/INIT/root读取；首次外部读取错误已修正，
不归为产品失败。安装产物需按交接独立指纹先验签并只读挂载；尚未读取移动开发代码
当成待验产物。每次安装前保留至少128MiB根卷余量并核对预估写入，不灌满宿主。

最小业务用例：controller-only实际服务安装→正常HTTPS健康/管理员登录→创建普通持久
记录→普通服务重启后记录/身份/CA与密钥保持→重复安装。both沿用同一Controller服务
加实际节点服务，正常mTLS重连；停止Controller时Agent服务/进程保持，恢复后原身份
重连；停止Agent时Controller进程/HTTPS管理仍可用，随后节点正常恢复。服务健康、
控制连接和业务转发分别记录，本轮不扩展转发/备份矩阵。具体安装命令、manifest和
模板指纹只在正式交接消费后补入结果。

最终平台结果见 [FINAL.md](FINAL.md) 和 [evidence.json](evidence.json)。原准备报告和
prepared-evidence保留作历史件，已不代表当前等待状态。正式执行前核验使用verify.py，
控制端前缀用launch-probe.py，续装用launch-both.py；每次输出新目录不覆盖原结果。
当前两套冷证据根的可重建二进制副本已回收以恢复磁盘余量，先按FINAL重建再启动。
