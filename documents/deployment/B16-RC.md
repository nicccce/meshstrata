# B16 本地 RC 安装与恢复入口

本包是 Linux amd64 本地 RC，非全量 v1、非生产发布或原位升级。Controller、Agent、
Installer、Recovery 从同一冻结源码与Go锁重建；UI沿用RC4已验最终字节，Mihomo
保持v1.19.33/19cbe7ba…。原RC4目录、d7c93de8…归档、原信任及历史证据不改写。

## 核验

先通过独立渠道认可本地审核公钥文件、rc.sh、meshstrata-rc、传输归档的SHA256。
包内公钥不建立自身信任。私有可信目录解包后按 handoff/REVIEW-PINS 中的公开值：

```sh
sh ./rc.sh --trust-key /media/trusted/b16-rc.pub --trust-key-sha256 APPROVED_RC_KEY_FILE_SHA256 --verifier-sha256 APPROVED_RC_VERIFIER_SHA256 verify
```

下文 `rc` 表示这条已认可的固定入口去掉最后verify。入口先检查外层签名/每个载荷、
内层Node与Recovery完整签名清单和角色，执行再次哈希的私有副本。无OpenSSL的Alpine
仍可使用：bootstrap先固定Go校验器SHA，校验器执行Ed25519核验。来源/角色不符退出
非0，不消费安装私密stdin。保持完整版本目录供恢复后的Mihomo路径使用。

## 正常运行与新安装

```sh
rc controller version
rc agent version
rc installer --verify-only
rc recovery version
rc controller run -config /private/controller.json
```

Controller使用RC4相同的普通配置/TLS/initialize-admin入口，不自动创建Controller
systemd/OpenRC服务。全新本地信任演练使用附带controller-local.example.json，替换
所有公开地址和路径后，用prepare-local在尚不存在的0700密钥目录生成短期本地材料，
run启动，再以0600文件/受限stdin传给initialize-admin；不把口令放argv/env。
生产TLS、Web CA与管理control CA均须按原独立信任方式提供。

普通run的顶层配置现支持（Controller与Agent分别计算）：

```json
{"log_level":"warn","log_file_bytes":5242880,"log_files":4,"log_total_bytes":20971520,"log_retention_seconds":604800}
```

写到各state_dir/logs，0700/0600。详细限额、错误状态和诊断见B16-logging.md；
不新增远程日志/设置页/遥测。日志问题从readyz/既有Agent healthcheck的logging字段
观察，不以静默stdout误判成功。Mihomo仍silent，不建立内核日志副本。

节点安装继续由页面生成setup plan和enrollment_token私密输入，不手编JSON。新
Installer是新字节，页面的独立安装器SHA字段必须填**本候选实际Installer SHA**，
签名公钥亦使用本候选审核公钥指纹；不能照抄RC4/第二批指纹。命令结构未改变：

```sh
# 在roles/node目录；先核对独立认可的install.sh和Installer指纹
sh ./install.sh --trust-key /media/trusted/b16-rc.pub --trust-key-sha256 APPROVED_NODE_KEY_FILE_SHA256 --installer-sha256 APPROVED_NEW_INSTALLER_SHA256 --controller https://CONTROL_HOST:PORT --ca-file /media/trusted/control-ca.pem --ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:PORT --protect-endpoint LOCAL_OR_MESH_IP:PORT --input-stdin < /private/node-setup.input
# 或统一入口自动固定Node包/签名/Installer指纹，其余显式参数相同
rc installer --controller https://CONTROL_HOST:PORT --ca-file /media/trusted/control-ca.pem --ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:PORT --protect-endpoint LOCAL_OR_MESH_IP:PORT --input-stdin < /private/node-setup.input
```

管理员APPROVE本机保护策略；输入父目录0700/文件0600。Ubuntu/systemd与
Alpine/OpenRC仍为meshstrata-node专用账号/服务，旧未知/健康安装不会被领养或覆盖。
新模板把应用stdout/stderr副本丢弃，应用JSON只进入受限日志；不改全局journald。
Ubuntu用systemctl，Alpine用rc-service；Alpine监听端口>=1024，stop包含stop-runtime。
成功报告还需页面明确apply并观察当前ready。这里没有原位升级旧服务的授权或实现。

## 本候选的新备份恢复

先停全组Controller/Agent及各自runtime，在各主机本地协调冷备；不远程拉取。
以原UID运行、保存精确版本目录，恢复秘密32字节与归档在分离0700目录/介质保管：

```sh
rc recovery keygen -output /separate-keys/recovery.key
rc recovery backup -config /private/controller.json -key-file /separate-keys/recovery.key -output /private-backups/controller.msb -ack-services-stopped
rc recovery backup -agent-config /etc/meshstrata-node/agent.json -key-file /separate-keys/recovery.key -output /private-backups/node.msb -ack-services-stopped
rc recovery restore -input /private-backups/controller.msb -key-file /separate-keys/recovery.key -target /private/new-controller -ack-snapshot-boundary
rc recovery restore -input /private-backups/node.msb -key-file /separate-keys/recovery.key -target /private/new-node -ack-snapshot-boundary -ack-original-node-paths
```

归档严格绑定本候选的Node签名清单、实际Controller和Agent摘要。SQLite包含提交WAL，
匹配当前/历史主密钥、TLS、管理CA和业务密文；节点身份/REALITY/checkpoint不重生成。
日志配置保留；Controller/Agent日志不纳入核心恢复，启动时创建新受限日志流。
新目标必须不存在，错误密钥/版本/损坏不发布部分实例；不迁移schema或重键。
管理员旧session失效，普通快照密码登录。节点checkpoint仍绑定原绝对state路径；读
node_views，仅在独立空目标映射原路径。按出口→入口逐个online/current observation
后再启动依赖节点。核对已发布Pin、订阅下载及真实转发；恢复后再次确认日志策略。

## RC4旧备份是另一条路径

旧RC4备份继续用其**原认可RC4完整目录/校验器/公钥和原Node清单**恢复，命令见
原RC4入口说明。不要把旧归档交给新包并更换manifest，反向亦不支持；新旧工具会
拒绝绑定不符。RC4原归档SHA为d7c93de8ee4231bf7a61e903c570ac861a35280f2fd0d60402d58f956211e597。
恢复旧版本只恢复旧语义，不因此获得日志限额或原位升级能力。新字段配置也不能
直接投喂旧严格解析器。要跨版本迁移须另行授权、实现并验证，当前不宣称支持。

任何旧快照无法推断后来撤销、密码修改或token重置。保持隔离，先按独立维护记录
重新核对并通过普通API施加后续撤销，再验证拒绝状态、备份新恢复点后开放网络。
本轮组装侧只验受影响角色、签名入口与真实恢复冒烟；独立会话负责新包在Ubuntu/
systemd、Alpine/OpenRC运行。没有把静态模板检查当作平台运行通过；跨独立内核/
主机、DNS/NAT/TUN、生产证书生命周期及仍适用历史故障门禁仍须独立授权验收。
