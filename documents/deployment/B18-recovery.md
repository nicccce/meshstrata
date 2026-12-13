# 核心发布的本地加密冷备与恢复

本入口是 `meshstrata-recovery` 独立管理员 CLI，不自动停服务、安装服务、升级
数据库或覆盖旧实例。当前支持实际 schema 001–012、既有身份/checkpoint 格式，
以及 Linux amd64 受信离线发布包。没有占用 B18 的迁移槽 022。

工具、产品包、备份密钥应先就绪：

- 工具来自审核的签名补充包。先在受信环境用批准的公钥验证
  `SHA256SUMS.sig` 和全部摘要，或从独立批准渠道固定工具二进制 SHA256 后
  用 `sha256sum` 核对再执行。包自带公钥不自证受信。本批签名仅为本地审核
  钥匙，不宣称已有生产发布信任；正式发布应并入已批准的最终发行 manifest。
- `-release-dir` 是备份时实际运行的**精确产品包**。在停机前核对实际双 CLI
  的 `version`/SHA256 与该包；工具验证其 Ed25519 签名、全部固定文件与锁。
  恢复必须提供同一包，不能用另一份已签包或新版本代替。
- 组合本地 RC 使用单独签名认可的 UI Controller 时，节点包保持原样；使用
  RC 入口提供的增强恢复工具，同时固定 `-controller-binary` 和独立批准的
  `-controller-sha256`，备份、恢复必须一致。归档的 ControllerSHA256 记录该
  实际角色，ReleaseSHA256/BuildCommit 继续指原节点兼容包。省略参数只接受
  原包 Controller；旧 B18 工具会拒绝新的组合备份，不能用它回退绕过角色。
  参数本身不建立信任，也不检查所有运行进程；停机前仍需核对实际运行字节。
- `-key-file` 是独立随机32字节恢复秘密，不是发布签名钥匙或 Controller
  主密钥。私有目录0700、文件0600，另介质/权限域保管，不能和归档同目录或
  相互嵌套。密码、token、私钥字节均不进入命令行、环境变量或普通日志。

常用参数的 `$APPROVED_*` 是已批准的公开路径/指纹，不能从未知包自证。
以下路径需替换为实际部署的路径；没有 JSON 计划需要人工编写。

```sh
mkdir -m 0700 /separate-recovery-keys /private-backups
meshstrata-recovery keygen -output /separate-recovery-keys/recovery.key
```

在维护窗口先停止 Controller，再停止各 Agent 和其自有 runtime。按原部署
使用 systemd/OpenRC 的准确服务名，或普通前台进程的准确 PID，不按通用进程
名批量杀进程。第二批节点的 `meshstrata-node` 服务 stop 已包含自有
`stop-runtime`；若原来直接运行 Agent，还需以原服务 UID 执行：

```sh
meshstrata-agent stop-runtime -config /etc/meshstrata-node/agent.json
```

不要停止其他 Mihomo。备份程序取得所选 state 的既有排他 `process.lock`，并
检查残留健康/API socket与带启动身份的 kernel 记录。仍有服务、kernel、错
权限、symlink或硬链接时拒绝，不替操作者清理身份或强行取得锁。

在 Controller 主机执行：

```sh
meshstrata-recovery backup -config /etc/meshstrata-controller/controller.json -release-dir "$APPROVED_PRODUCT_DIR" -trust-key "$APPROVED_PRODUCT_PUBLIC_KEY" -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" -key-file /separate-recovery-keys/recovery.key -output /private-backups/controller.msb -ack-services-stopped
```

在每个节点主机执行对应的独立本地冷备；可使用各自分管的恢复秘密：

```sh
meshstrata-recovery backup -agent-config /etc/meshstrata-node/agent.json -release-dir "$APPROVED_PRODUCT_DIR" -trust-key "$APPROVED_PRODUCT_PUBLIC_KEY" -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" -key-file /separate-recovery-keys/recovery.key -output /private-backups/node.msb -ack-services-stopped
```

也可在一台主机对 Controller 添加多个 `-agent-config`，形成同一归档；各实例
state 必须不同且不嵌套，最多16个节点。跨机采集没有远程拉取/SSH代理：先
协调停止全部选定实例，再在各自主机执行，记录这一维护窗口所有归档的
`backup_id`、`snapshot_at` 和 `archive_sha256`。业务状态或凭据变更后需新备份，
不能把不同维护点的 Controller/节点材料任意拼接。

当前源码在停机并持有 `process.lock` 时将主库及存在的 WAL 暂存到同一私有目录，
复核文件身份、大小和变更时间。SQLite 在暂存区重建 SHM 索引并通过
`VACUUM INTO` 生成包含已提交 WAL 内容的单文件快照。临时卷需要额外容纳主库和
WAL 的副本。存在 `-journal` 时会拒绝备份，应保留现场并由原版本完成数据库恢复。
先验证 integrity/foreign keys/完整迁移序列，
再验证全部已知密文与配置中的当前和历史主密钥，包含撤销历史、管理CA、
发布 artifact、出口及订阅凭据。Web TLS私钥/证书/批准CA也校验匹配。

已签名的旧版 `b16-egress-observe-fix-v1` 未包含该源码修复。直接冷备时，
即便以只读方式打开 SQLite，也可能在原状态目录创建 WAL 和 SHM 文件。
[Ubuntu 维护演练](../../scripts/integration/controllerupgrade/maintenance/README.md)
记录了这一现象和锁定原状态、隔离暂存输入的验收过程。不要手动删除 SQLite 附属文件。

Controller 归档包括数据库、全部所需主密钥、Web TLS和匹配配置；管理CA私钥
保存在数据库密文内，依赖其主密钥，不另造CA。节点归档保留原管理身份、
REALITY私钥/材料、完整 checkpoint/artifact/锚点/墓碑/outbox、API及checkpoint
钥匙，使用原生读取器校验。排除旧PID/launch记录、socket、排他锁以及一次性
bootstrap proof/enrollment token。不会为了恢复删墓碑、改Pin或轮换私钥。

归档为版本化 AES-256-GCM 认证加密，随机 nonce，内部完整文件摘要。持有
恢复秘密的人能读取或制作归档，AEAD不等同于第三方数字签名；代码发布的
签名信任和备份秘密的托管是两个边界。归档最大256MiB、展开总量最大1GiB、
单文件最大256MiB；本入口不提供大规模流式备份平台。

在独立空恢复目标操作，目标目录必须**不存在**。目标父路径需允许原服务
UID遍历；发布目标的祖先目录须由 root/当前管理员拥有，不能在其他账号可改名的目录下发布。常用 `/srv` 下的新路径，状态/钥匙子目录仍0700/0600。原UID/GID
需存在，工具不做账号创建或跨UID映射。先恢复 Controller：

```sh
meshstrata-recovery restore -input /private-backups/controller.msb -key-file /separate-recovery-keys/recovery.key -target /srv/recovered-controller -release-dir "$APPROVED_PRODUCT_DIR" -trust-key "$APPROVED_PRODUCT_PUBLIC_KEY" -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" -ack-snapshot-boundary
meshstrata-controller run -config /srv/recovered-controller/controller/config.json
```

工具在私有临时副本完成认证、精确发布包、数据库与钥匙检查，最后 fsync并
原子 no-replace rename。错密钥、损坏、错版本和任何已有目标均拒绝。没有
部分文件被写入旧实例。恢复默认清空管理员会话并关闭首次bootstrap；用
备份点的管理员密码通过普通 HTTPS 登录，不存在绕过密码的本地重置。

节点恢复必须额外确认原逻辑路径合同：

```sh
meshstrata-recovery restore -input /private-backups/node.msb -key-file /separate-recovery-keys/recovery.key -target /srv/recovered-node -release-dir "$APPROVED_PRODUCT_DIR" -trust-key "$APPROVED_PRODUCT_PUBLIC_KEY" -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" -ack-snapshot-boundary -ack-original-node-paths
```

冻结 Agent V2 的 EffectiveDigest 包含 Unix API 绝对路径。节点 `state_dir`
因此保留原值，不能手改为 `/srv/recovered-node/agent-000/state`；也不能改写
checkpoint 摘要来放行。输出和 `restore-receipt.json` 的 `node_views` 给出
恢复的 `image` 和 `required_state_path`。只在**独立空节点/私有恢复 root**
把前者映射到后者；下面示例仅适用于原路径确为 `/var/lib/meshstrata-node`：

```sh
test ! -e /var/lib/meshstrata-node || exit 1
mkdir -m 0700 /var/lib/meshstrata-node
mount --bind /srv/recovered-node/agent-000/state /var/lib/meshstrata-node
meshstrata-agent run -config /srv/recovered-node/agent-000/config.json
```

以原服务 UID 运行实际 CLI。禁止在已有健康实例上使用该映射隐藏原状态。
Controller恢复目录可迁移；节点逻辑state路径当前必须保持。`run` 普通恢复
自有新进程，原身份/私钥/密文checkpoint/墓碑不变；普通认证重连、当前
observation、线路/订阅读取及真实受控转发通过后，才考虑数据面放行和按原
部署显式切换服务配置。本工具不改旧服务单元、不启动网络服务。

恢复成功只表示所选快照已完整校验并发布到空目标，绝不表示当前业务ready。
本机策略、Controller URL、CA/SNI、数值 endpoint 仍是原批准值；迁机时若要
变更它们必须显式重新批准，不暗换DNS/IP或禁用TLS。过期Web TLS需通过既有
受信PKI续期/导入后再启动，恢复不延长证书；管理CA过期本入口拒绝，证书
生命周期和跨CA/重新enroll/重新发布不由B18自动处理。

撤销与旧凭据的边界必须在放行前复核：

- 备份点内的撤销、到期、墓碑和epoch保留。管理员会话主动失效；业务授权
  和密码仍是快照内容，不能把管理员session清空当成所有凭据已轮换。
- 备份之后发生的撤销、改密码、reset-token、节点移除或新密钥状态不在旧
  快照里。恢复旧 Controller **和**旧节点快照可能使当时有效的身份/URL再次
  有效。没有离线永久撤销账本可让它自动知道未来事件；必须和独立变更记录
  对账、重新执行普通撤销/凭据轮换并等确认，再开放数据面。
- 较新的节点墓碑/epoch不能被旧快照覆盖。相同主机综合备份会检查 Controller/
  节点epoch匹配；分机归档须由操作者核对同一维护窗口。原节点和恢复副本
  不得同时在线。同一node_id的私钥不得复制给另一台节点“补身份”。
- 节点磁盘和恢复秘密都丢失，不能从公开节点记录恢复私钥；走普通重新登记/
  本地材料准备与发布流程。主密钥或归档恢复秘密丢失也没有后门。

中断后，不存在的最终目标可用同一命令重新尝试。已存在目标无论空目录或
完整旧恢复均拒绝；选新的不存在路径，不能删除健康状态绕过保护。SIGKILL
可能留下 `.meshstrata-restore-*` 或 `/tmp/msr-*` 私有暂存副本，里面可能有
解密材料；确认本次进程停止并验证新目标完成后，管理员仅清理本次自有暂存。
不自动认领部分暂存，不把普通重复执行变成覆盖恢复。

本次双平台真实隔离演练和准确耗时/恢复点在
`scripts/integration/b18/evidence.json`。发行版用户空间/文件系统为 Ubuntu与
Alpine，执行普通原生CLI；共享宿主内核，不冒称裸机/T07全矩阵、跨机自动
采集、在线备份、升级/回滚平台或公网环境验收。第二批冻结包保持原样；
正式发布组成需增加 recovery二进制、本文及其审核manifest/签名。
