# Alpine/OpenRC 交付与 B18 恢复增量

2026-12-02 UTC；结果：**限定范围通过**。同一签名交付 profile 的 Alpine 原生受管 both、正常独立启停，以及 B18 冷备→空目标恢复后的原 UID 普通 CLI、有效/已撤销授权均有实际证据。Ubuntu 既有通过结果未重跑。旧失败记录保留，本记录不回写历史报告。

## 候选与信任

交付 profile `b16-egress-controller-v1`；归档 SHA256 `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb`。正式入口 `controller-service.sh` 与静态 `meshstrata-service` 均按原独立 review pin 使用；在 Alpine 内实际执行正式 verify，addon、Controller delta、B16 产品与 recovery 验签均为 true。具体入口、工具、公钥 pin、模板、安装 manifest/意向及运行角色摘要见 [evidence.json](evidence.json)。

实际 Controller 为 `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0`（egress-recovery-v1）；Agent 为冻结 B16 `18e89436…`，Mihomo 为冻结 `19cbe7ba…` / 1.19.33。Alpine 3.22/OpenRC 0.62.6 内无 OpenSSL；控制与安装仍由正式产物承担。宿主 Python/TLS 和 strace 仅用于隔离夹具及观测。

## 监督器差异的判别

同一原生 PID/mount/net/cgroup 环境内，先证实正常 stop 确实终止 Controller，再正常 start，等待实际 HTTPS 就绪并取得 status 0。旧执行方式下，supervisor 与验收操作进程继承同一外层 PGID/SID。工具执行会话收尾边界，strace 记录 supervisor **被 SIGKILL**；Controller 自有会话仍存活，随后状态为 unsupervised。27 次样本为 2 次 status 0、25 次 status 64。证据不能识别发送 SIGKILL 的具体宿主进程，不据此声称重建了原始首次安装超时的全部原因。

只改变管理调用的 `start_new_session=True` 后，同一 stop/start 对照中 supervisor 保持原 PID/start，21 次样本全部 status 0、HTTPS 200，且跨过工具执行会话收尾。后续正式命令同时 `--join-cgroup` 进入自有实例 cgroup。该差异归为验收执行会话生命周期问题，无产品模板修改、无强制 rc 状态操作。原先 pidfile null 来自读取宿主 RAM 目录的 run；正确路径是 `/proc/INIT/root/run` 的私有 tmpfs。

## 正式服务和业务

复用原已安装身份的小型冷副本，原始 Alpine 冷状态字节摘要在收尾再次验证未变。通过正式入口实际验签、登录及操作：

- Controller UID 100、Agent UID 101，实际 `/proc/PID/exe` 匹配固定角色；OpenRC 模板与安装 manifest 记录绑定同一候选。
- 停 Controller：Controller 真正退出，Agent PID/start 不变；启动 Controller 后同一 Agent 重连。
- 停 Node：Agent/受管 Mihomo 退出，Controller PID/start 不变且管理端仍可用；启动 Node 后返回实际当前 preparation observation，身份材料不变。
- 一条已发布路线的两个独立订阅，完整 HTTPS 下载并由锁定 Mihomo 实际取得受控响应。单次撤销一条后等 confirmed；下载 404、旧身份实际连接拒绝，另一条继续转发。

原 retained setup 计划已按真实时间过期，本轮未将其 stale 状态标为 ready。业务使用原已应用 preparation 的普通 API 当前观测和路由验证/发布。另一次正常续认产生 `SETUP_LOCAL_MISMATCH`，留档输入与错误，原因尚未唯一定位；**本记录不签收计划续认成功**。

## B18 冷备、恢复与前置拒绝

实际正常停止 Controller/Node/运行时，源状态摘要固定后，由新签名正式入口 keygen、composite backup、restore 到不存在的空目标；原源配置、身份和数据库摘要不变。错误角色及原 B16 Controller 版本的恢复在目标创建/源写入前被拒。

恢复后的首次连接等待失败已保留。最小诊断发现夹具将 opt 目录普通 bind 到恢复视图时，未带上薄根的文件子挂载：Agent/旧 Controller/Mihomo 在恢复视图均是 0 字节占位文件，Agent 被 shell 执行后 exit 0。补入同一已验签文件的只读子挂载，逐文件核对摘要，未编辑产品、归档或恢复配置/状态。仅续跑同一恢复镜像，获得：

- 恢复管理员正常 HTTPS 登录；原 UID Controller/Agent 普通 CLI 实际运行。
- 同一节点身份重连、实际 preparation observation current。
- 有效订阅完整下载、锁定 Mihomo 实际受控 TCP 响应；已撤销下载 404，旧身份连续两次实际连接拒绝。
- Controller/Agent/Mihomo 实际进程摘要及 UID 与原角色一致；启动前恢复身份、材料和 checkpoint 字节与冷源一致。

证据对应：私有 `alpine-openrc4-completion4` 含服务/业务阳性基线、正式冷备与空恢复；`alpine-openrc4-restore-diagnostic1` 保留占位文件失败；`alpine-openrc4-restore-diagnostic2` 是同一镜像修正挂载后的真实通过。该组合结果不是一次从零重跑；[evidence.json](evidence.json) 仅提取脱敏断言与摘要。

## 空间、收尾与边界

没有复制约 140 MiB 角色程序；冷可写副本约 1.76 MB。根卷 f_bavail 为 0，未构建或删除历史资料；运行/恢复写入自有 tmpfs。早期采样未覆盖恢复工具临时峰值，故另用相同归档/正式命令恢复一个小型空目标，20ms 采样 393 次、耗时 8.229s：最低 tmpfs 余量 **215,502,848 字节（205.5 MiB）**，高于 128 MiB 保留量；相对开始最大额外共享 tmpfs 使用 66,043,904 字节。共享卷采样不等于对其他进程变化的独占归因。

全部自有源/恢复角色、init、cgroup 已停；保留原始冷状态与私有失败/通过证据，未动宿主服务、DNS/TUN 或远端目标。

本地该组合交付与 **B18 原 UID 普通 CLI 恢复**范围可签收。尚未覆盖：恢复结果自动安装为 OpenRC 服务、首次 both 安装超时的唯一根因、旧计划续认拒绝、外部 T04/多机公网、原位升级。业务沿用本地 VLESS/REALITY TCP 夹具、客户端 explicit proxy/TUN-off 与 test.local 回环映射，不新增正常 DNS 或四协议矩阵结论。
