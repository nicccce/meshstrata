# Meshstrata 本地 RC 离线入口（Linux amd64）

状态为**本地 RC**，不是全量 v1 发布或生产签名发布。本目录有四个实际角色：
`roles/controller` 是已验正式 UI Controller；`roles/node` 是完整未修改的第二批
签名节点包；`roles/recovery` 是增加显式 Controller 绑定的恢复工具；
`inputs/original-recovery` 保留第三批原 B18 包供历史复核，不能恢复组合 RC 的新备份。
原节点包自带旧 Controller 仅为原包完整性/兼容性材料，部署 Controller 必须走本入口
`controller` 角色。不要把 UI 文件复制进二进制或混换内层 manifest。
入口保持受限stdin；停止前台部署时向准确入口PID发TERM，入口转发并等待原生进程退出。

## 1. 离线核验与放置

从独立认可的渠道取得本地 RC 公钥、其**文件 SHA256**、`rc.sh` 和
`meshstrata-rc` 的 SHA256，以及传输归档 SHA256。包内文件不建立自身信任。
已有节点审核公钥与原 B18 审核公钥的独立认可沿用原交付约定；外层签名明确委托
本次组合恢复工具的审核公钥。以上都是本地审核钥匙，没有生产签名授权。
`RC.json` 给出全部角色、源码版本、原始路径、旧归档和内层清单指纹。

在管理员独占目录（父目录及包不可被其他用户改写）先核对传输归档，再解包到
全新版本目录，如 `/opt/meshstrata-local-rc/rc1`。解包不会安装服务或创建身份。
不要覆盖已部署目录。保留整个目录，恢复后的 Mihomo 路径依赖它。
Ubuntu 自带 `sha256sum`/sh；Alpine BusyBox 即可，无需 OpenSSL/Python/Go/Node。
下面三个公开值必须来自上述独立渠道，不从未验证的 RC.json 自动填入：

```sh
cd /opt/meshstrata-local-rc/rc1
sha256sum rc.sh meshstrata-rc
# 人工核对 rc.sh 与校验器摘要后，设定已批准的公开值；不是任何密码。
RC_KEY=/media/trusted/local-rc.pub
RC_KEY_SHA=独立批准的公钥文件SHA256
RC_VERIFIER_SHA=独立批准的校验器SHA256
rc() { sh ./rc.sh --trust-key "$RC_KEY" --trust-key-sha256 "$RC_KEY_SHA" --verifier-sha256 "$RC_VERIFIER_SHA" "$@"; }
rc verify
rc controller version
rc agent version
rc installer --verify-only
rc recovery version
```

每次 `rc` 操作先验外层 Ed25519 签名/全部载荷/角色，再复核原节点签名、原 B18
签名、组合恢复工具签名及 UI 资产。校验器执行再次哈希的私有副本。`verify` 成功
仅表示可信的本地 RC 字节和角色匹配，不表示已安装、已登录、节点 ready 或网络可达。
失败退出非0且不消费节点私密输入；`RC_*UNTRUSTED*` 应重新检查来源，不能关掉核验。
已有内层 README/manifest/source归档全部保留；`inputs` 中两份原传输归档也逐字保留。

## 2. Controller 与正式 UI

本 RC 在 Ubuntu、Alpine 都提供同一静态 Controller 普通 CLI；**不自动创建
Controller systemd/OpenRC 服务**。管理员按自己的部署方式提供私有 config 与
TLS/当前和历史主密钥，使用原 CLI。全新本地信任演练可复制
`controller-local.example.json`，先替换全部路径、监听地址、origin、server_names 和
明确认可的数值 canary。密钥目录必须尚不存在，配置父目录0700、配置0600：

```sh
rc controller prepare-local -config /private/controller.json
rc controller run -config /private/controller.json
# 另一管理员终端，输入由密码管理器生成的0600文件，不把口令放argv/env。
rc controller initialize-admin -config /private/controller.json < /private/initial-admin.json
```

`initial-admin.json` 是既有 CLI 的 `{username,password}` 私密输入。prepare-local
只创建新的短期本地 TLS/主密钥/bootstrap；它不适合作为生产证书颁发服务，重复执行
不会覆盖原材料。正常生产 HTTPS证书/域名/CA由管理员批准并配置；浏览器要先通过
独立渠道信任 Web CA。管理 control CA 则由普通节点创建流程给出，需独立批准
DER指纹后分发；它和 Web CA、发布公钥、恢复秘密不是同一种信任。

访问配置的 HTTPS origin，普通管理员登录，使用正式 Nodes/Routes/Subscriptions
界面。`roles/controller/frontend-manifest.json` 是已嵌入 UI 的独立资产清单；
本轮实测 HTTPS index 及清单所有正式 JS/CSS/资源字节，启动与恢复后均与它一致。
额外源码 `embed-source` 是冻结构建输入，供复核，不从当前移动工作区重新生成。

## 3. 节点：Ubuntu/systemd 与 Alpine/OpenRC

节点 role 为完整冻结安装器。先在页面选平台、批准公开配置，生成现有 setup plan，
下载页面生成的私密输入；普通用户不手编计划/token JSON。传到节点0700目录内的
0600文件，受限 stdin 传递。页面复制出的原安装命令也可在 `roles/node` 执行；
它必须包含已批准的 signer/installer摘要及 Controller管理CA，不用旧 Controller角色。
用统一入口的等效调用为：

```sh
rc installer --controller https://CONTROL_HOST:CONTROL_PORT --ca-file /media/trusted/control-ca.pem --ca-fingerprint APPROVED_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:PORT --protect-endpoint LOCAL_OR_MESH_IP:PORT --input-stdin < /private/node-setup.input
```

以有权安装的管理员执行；Ubuntu通常sudo，Alpine通常root。命令在 /dev/tty 显示
本机策略并等待 `APPROVE`。自动化可显式提供 `--approve-local-policy`。必须明确保护
管理API和其他本地/mesh端点；DNS、canary、REALITY/SNI、端口池来自批准的计划。
Alpine本包要求非特权监听端口（>=1024），Ubuntu已有限的bind capability。

节点服务名固定 `meshstrata-node`；Ubuntu用 `systemctl start|stop|restart meshstrata-node`，
Alpine用 `rc-service meshstrata-node start|stop|restart`。stop包括既有 stop-runtime。
节点身份在 `/var/lib/meshstrata-node`；配置在 `/etc/meshstrata-node/agent.json`，
管理CA在私有trust目录；安装程序只管理这些自有路径与专用账号。重复/中断继续沿用
原安装意向和身份，冲突拒绝，不删私钥、不覆盖未知服务。安装成功的报告还需在页面
明确 apply，再观察当前 ready；安装器成功不等同已可发布线路。

两平台正式 init服务/重复与中断安装已由第二批本地证据支持。本 RC组合复测的是
解包入口、普通双CLI、真实HTTPS/UI和恢复，采用独立发行版root/namespace，共享
宿主内核，不冒称又做了一轮裸机安装或新增Controller unit验收。

## 4. 同一维护点的加密冷备与空目标恢复

全组先停 Controller，再停每个节点服务及自有 runtime；前台部署发TERM给准确
自有进程并等待退出，不能只停Agent留下Mihomo。远端各节点在本机归档，不自动拉取。
先核对停机前实际 `/proc/PID/exe`/已部署 Controller SHA 为 RC.json 的6c0d9f2a…；
入口固定读取该角色文件，但不扫描所有运行实例，不能证明一个手工启动的未知实例。

```sh
mkdir -m 0700 /separate-recovery-keys /private-backups
rc recovery keygen -output /separate-recovery-keys/recovery.key
rc recovery backup -config /private/controller.json -key-file /separate-recovery-keys/recovery.key -output /private-backups/controller.msb -ack-services-stopped
# 每个已停止节点本地执行；可用各自独立恢复秘密
rc recovery backup -agent-config /etc/meshstrata-node/agent.json -key-file /separate-recovery-keys/recovery.key -output /private-backups/node.msb -ack-services-stopped
```

必须同一全组停止窗口；记录所有 backup_id/snapshot_at/archive_sha256，分管32字节
恢复秘密与归档。备份已含 SQLite所有已提交WAL、当前/历史主密钥、管理CA密文、
Web TLS/配置，以及所选节点身份、REALITY私钥、原生checkpoint/anchor/API钥匙。
详细权限、大小和格式边界见 `roles/recovery/recovery.md`。无需分别拼DB/WAL。
入口自动固定原节点完整签名清单，并额外绑定实际 UI Controller6c0d9f2a…。
备份中 BuildCommit/ReleaseSHA256 仍标识原节点兼容包，ControllerSHA256标识实际角色。
新工具不加覆盖参数仍可恢复旧B18归档，但组合入口固定新Controller，**会拒绝旧角色归档**。
若恢复历史旧Controller快照，必须独立使用其原版本流程，不能把新入口降级去绕过绑定。

```sh
# 每份归档恢复到全新、不存在的目标；即使空目录也拒绝覆盖。
rc recovery restore -input /private-backups/controller.msb -key-file /separate-recovery-keys/recovery.key -target /private/restore-controller -ack-snapshot-boundary
rc recovery restore -input /private-backups/node.msb -key-file /separate-recovery-keys/recovery.key -target /private/restore-node -ack-snapshot-boundary -ack-original-node-paths
rc controller run -config /private/restore-controller/controller/config.json
```

恢复的管理员session失效，普通快照密码可重新登录。Controller路径可迁移；节点
V2 checkpoint把Unix API绝对路径纳入有效摘要，**必须保留原逻辑state路径**。
读 restore-receipt 的 node_views，管理员只在独立空节点/root把 image 映射到
required_state_path；确认无原健康实例、路径为空，按原服务UID/GID运行恢复配置
`agent-000/config.json`。按**出口到入口**的拓扑顺序启动：先启动最下游出口，
确认其普通online与当前observation后，再启动依赖它的入口；原生VLESS探针需要
下游可达，直接CLI并行启动曾触发canary未回显。入口不关闭探针、不伪造ready。
入口不自动挂载、不覆盖原目录、不重新生成身份。
安装系统服务重建需管理员单独审核配置路径/账号/原安装意向，不能把安装器再次指向
恢复材料强行领养。本轮原路径映射在独立新root实测，跨UID/路径迁移不支持。

错恢复密钥、损坏归档、错主密钥、格式/schema/角色不符会拒绝且不发布部分目标。
中断可能留下私有暂存目录；新调用重新验证并创建新暂存，不认它为已恢复，不删旧源。
成功仅表示一致材料已恢复；继续普通登录、节点online/当前observation、已发布Pin、
订阅读取和实际客户端转发验证后再开放网络。先隔离恢复，校验独立维护记录中**快照
之后**的撤销/密码修改/token重置，按普通API重新施加，再备份新恢复点。旧快照无法
推断未来撤销；旧密码/URL/授权可能复活。不可凭备份成功或本轮过期会话清理宣称防回滚。

## 5. 证据版本勘误、适用范围

第二批文字记录为Controller `32ebcf93…` / index `6ccc0e0b…`；两个未修改的原始
result.json实际记录 `6c0d9f2a…` / `da236a5f…`。第三批以新运行进程 `/proc/PID/exe`
和实际HTTPS served字节独立绑定后者，本RC固定后者。旧文字和原始证据均保留，
不覆盖历史件；版本冲突详见 `evidence/prior-release/RESULT.md` 与其 evidence.json。

本轮固定了这些原始输入，没有混入并行日志限额开发；没有重建Controller/Agent/UI/
Mihomo，只新增外层静态核验入口及显式Controller绑定恢复增量。不是在线更新服务。
待验包括：独立内核/主机、真实域名DNS与路由、跨机管理control与业务TCP、公网/NAT、
客户端OS TUN、正常证书生命周期、跨UID部署，以及仍适用的历史故障门禁。外部续验需
明确授权目标/可信连接、端口池、可恢复快照、DNS/CA来源及受控目标。已有本地证据不
替代这些条件。本地审核签名不授权生产发布、外部上传或push。
