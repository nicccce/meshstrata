# Linux amd64 / schema15 离线首装开发候选

这是独立本地开发 profile `b16-schema15-install-dev1`，仅供隔离验收；不提供生产信任、旧实例接管或原位升级。普通 Ubuntu/systemd 与 Alpine/OpenRC 使用正式 service 入口。Node、Controller、Recovery 和 service 均精确绑定，不得替换角色文件或沿用旧 profile 的恢复通过记录。

从独立认可渠道取得本批 `media.sh`、顶层 `SHA256SUMS`、公钥文件、Installer 和 service 工具的 SHA256，先逐项核对。随包摘要和公钥不自行建立信任。顶层索引另有开发签名，维护机可用 OpenSSL 核验；目标无 OpenSSL 时通过已独立认可的原生 service/Installer 校验固定签名角色。

```sh
sha256sum media.sh SHA256SUMS review-key.pub roles/node/meshstrata-installer roles/service/meshstrata-service
sh ./media.sh verify
sh ./media.sh node --verify-only
```

成功核验文件不代表已安装。安装成功、setup report、apply、当前 ready 是不同状态。管理员口令仅隐藏输入或受限 stdin，不放 argv、环境、URL、日志。local TLS 只用于短期隔离开发；批准自己的 numeric canary/地址，管理 CA 和 Web CA 分别核对。

```sh
sh ./media.sh svc install --role both --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
sh ./media.sh svc status
sh ./media.sh svc health --component controller
```

both 首阶段退出3并提示 node_setup_required 时，在正常页面新建/选择节点、认可设置并生成计划。将页面一次性输入写入独占0600文件或受限stdin；不要手写 JSON、替换计划或把 token 放入命令行。继续同一 both 安装：

```sh
sh ./media.sh svc install --role both --node-input /private/node-setup.input --node-ca-file /private/control-ca.pem --node-ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_NUMERIC_IP:8444
sh ./media.sh svc health --component node
```

页面 apply 后显式观察当前 ready，再进入线路编辑。OpenRC 使用≥1024端口池，Ubuntu 保留其既有合法低端口支持。Controller-only 可将首装 role 改为 controller-only；独立节点用 `sh ./media.sh node` 加页面相同公共参数及 `--input-stdin`，固定 Installer 指纹由入口传入。新 profile 重复执行只支持自身进度/所有权，旧 Controller、旧 both 或未知目录不得接管。

Settings → Logs 应支持旧启动 slog 字符串的实际报告，配置值和实际确认分列。Settings → Location 凭据保存在 Controller 加密存储；本批验收不用外部 IPinfo。现有安装/旧 QA 数据和介质保持独立。

## 与本批实际 Controller 匹配的冷备恢复

整套首装候选内嵌 cd9af68 UI，Controller 字节不同于此前恢复 QA。恢复仍绑定本批 Node 索引、实际 Controller/Agent 字节与 Recovery 签名索引；旧恢复结果只证明旧组合，不证明此组合。本批匹配命令由 `media.sh recovery` 固定角色，调用者不能覆盖其 release/trust/Controller pin。

```sh
sh ./media.sh recovery keygen -output /separate-private-keys/profile.key
sh ./media.sh svc stop --component node
sh ./media.sh svc stop --component controller
sh ./media.sh recovery backup -config /etc/meshstrata-controller/controller.json -agent-config /etc/meshstrata-node/agent.json -key-file /separate-private-keys/profile.key -output /private-backups/combined.msb -ack-services-stopped
sh ./media.sh recovery restore -input /private-backups/combined.msb -key-file /separate-private-keys/profile.key -target /srv/NEW-EMPTY-RECOVERY -ack-snapshot-boundary -ack-original-node-paths
```

密钥父目录0700、文件0600，与归档分管；介质不带签名私钥、口令、节点身份或恢复秘密。Controller-only 备份不传 agent-config。恢复为原 UID 的空目标数据镜像，Node 须在独立环境按回执映射原逻辑路径；不自动安装服务。重新开放前核对快照后撤销/口令/token/密钥变化。旧 schema12 和旧 schema15 profile 备份仍使用各自原介质/精确绑定，不跨 profile 迁移。

恢复保留持久管理策略控制文件和已消费 debug，高水位不删除、租期不重算，日志流/锁不带入。恢复落后于在线 Agent 时保持冲突并显式协调。直接 Recovery 包内旧说明用于解释工具通用合同，本介质的实际角色以本批 MEDIA.json 和匹配交接为准。

目标仍需为 formal service/恢复的临时可执行文件、完整状态/备份/验证副本留足空间。小型 verify/恢复临时空间至少128MiB，真实归档及 Node runtime 另计；发行维护阶段使用独立有界 tmpfs，不清理其他材料。当前通过、待验、平台边界见本批 ready 和独立报告，不把 producer check-input 当平台安装通过。
