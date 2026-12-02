# Linux amd64 本地 RC 离线介质

这是固定 `b16-egress-controller-v1` 组合的搬运入口，不是全量 v1、在线分发或升级。
介质使用原 B16、补丁 Controller 和服务适配器的完整目录及原签名，各展开一次；
不再重复存放源归档。没有重编或重签，没有管理员口令、setup/enrollment 输入、
部署/备份私钥或本机 handoff 索引。

## 目标机器：先核验，再操作

把整个介质目录复制到管理员独占的新目录，保持 Linux 文件权限；最终目录及祖先
应由 root/当前管理员拥有，不能由其他用户写入。不要把它合并到健康实例目录。
以实际介质位置为当前目录，以下命令只使用介质内相对布局。

先从独立认可渠道取得 `media.sh` 的 SHA256，以及下面三个原包的信任指纹。
准备入口输出和 QA 交接给出介质摘要，随介质文件本身不能建立信任。

```sh
sha256sum media.sh
# 与独立认可的 media.sh SHA256 比较，一致后继续：
sh ./media.sh verify
```

成功以 `OFFLINE_MEDIA_VERIFIED profile=b16-egress-controller-v1` 结束，表示文件摘要
与原 B16 rc/新服务适配器的正式签名/角色验证通过；不表示已安装服务或业务 ready。
任何失败都退出非零，不应继续安装。目标仅需 Linux amd64、sh、sha256sum 和平台
普通 init/账号工具；不需要 Python、Go、Node 或 OpenSSL CLI。

介质顶层 `SHA256SUMS` 和 `MEDIA.json` 是未签名的搬运校验/相对路径索引；不替代
原签名。`media.sh` 固定原 bootstrap、verifier、工具、Controller 和公钥指纹，
继而调用原正式 verify，不接受任意新 hash 或角色替换。

| 原输入 | 归档 SHA256（准备端固定） | 独立公钥文件 SHA256 |
| --- | --- | --- |
| B16 RC1 | `48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e` | `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678` |
| Controller delta v1 | `79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee` | `d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781` |
| Service profile v1 | `454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb` | `f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14` |

三个目录位于 `releases/meshstrata-b16-local-rc1`、
`releases/controller-egress-recovery-v1`、`releases/egress-service-profile-v1`。
原签名 manifest 中的历史构建路径原样保留，不用于运行时寻址；当前入口只按介质
相对布局传参，不读取维护机的 `.local`、`/tmp` 或 handoff。

## 新装与生命周期

Controller-only 示例中的地址、监听端口和数值 canary 由本机管理员明确批准：

```sh
sh ./media.sh svc install --role controller-only --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
sh ./media.sh svc status
sh ./media.sh svc health --component controller
sh ./media.sh svc stop --component controller
sh ./media.sh svc start --component controller
```

原工具审阅公开策略并隐藏输入管理员口令；自动化仍用原 `--admin-input-stdin` 的
0600文件/受限 pipe，不放 argv/env。local TLS 只适合短期本地认可 CA；长期管理
HTTPS 使用原 `--tls-mode import` 及明确的证书/私钥/Web CA指纹。Web CA 与节点
管理 mTLS CA分开认可。普通用户不用手编 Controller 配置 JSON。

both 首段将 role 改为 both；退出3/node_setup_required 表示节点尚未完成。经正常
页面取得本机原 plan/enrollment_token 的私密输入和独立认可的管理 CA，再执行：

```sh
sh ./media.sh svc install --role both --node-input /private/node-setup.input --node-ca-file /private/control-ca.pem --node-ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_OR_MESH_IP:8444
sh ./media.sh svc health --component node
```

独立新节点使用同一原 B16 Installer：

```sh
sh ./media.sh node --controller https://CONTROL_HOST:8444 --ca-file /private/control-ca.pem --ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_OR_MESH_IP:8444 --input-stdin < /private/node-setup.input
```

原身份、原本机完整保护策略和服务归属校验保持。setup report accepted 后仍须在
页面明确 apply 并取得当前 ready。重复安装/中断按相同批准输入续试；计划 stale
则正常重新认可，不删除身份/outbox。该介质不接管旧 B17，不提供原位升级。

## 精确 profile 冷备与空目标恢复

`svc` 的 backup/restore 固定补丁 Controller `ec73363b…`、B16 Node 清单
`7babec43…` 和原 Recovery `e3eeefac…`，不能替换版本或用于 RC4/旧 Controller
备份。独立旧版本/节点备份仍按原版本的恢复合同处理，不自动跨 profile。

```sh
sh ./media.sh svc recovery-keygen --output /separate-recovery-keys/profile.key
sh ./media.sh svc stop --component controller
# 若同时备份本机 Node，先用原工具停止 Node 及其 owned runtime。
sh ./media.sh svc backup --key-file /separate-recovery-keys/profile.key --output /private-backups/controller.msb --ack-services-stopped
# both 组合归档额外加 --agent-config /etc/meshstrata-node/agent.json
sh ./media.sh svc restore --input /private-backups/controller.msb --key-file /separate-recovery-keys/profile.key --target /srv/recovered-controller --ack-snapshot-boundary
```

恢复密钥为独立随机秘密，父目录0700/文件0600，与备份目录分管且不相互嵌套；
不得放进介质。B18 继续锁定冷状态、包含已提交 WAL、核对数据库/配置/匹配密钥并
原子发布到不存在的目标；损坏、错密钥/版本或已有目标拒绝。恢复不安装系统服务。

恢复后以原 UID运行介质内同一已验证 Controller，使用恢复回执的配置路径：

```sh
CONTROLLER="$PWD/releases/controller-egress-recovery-v1/meshstrata-controller"
# 以原服务UID运行 "$CONTROLLER" run -config /srv/recovered-controller/controller/config.json
```

节点镜像还需 `--ack-original-node-paths`，仅在独立空节点按 node_views 映射到
原逻辑 state 路径，再用原 B16 Agent以原 UID运行，不能覆盖健康节点。恢复后保持
隔离：正常管理员登录、原节点重连、有效/撤销订阅和真实业务核对通过，且按独立
记录补齐快照之后的撤销、口令/token及密钥变更后才开放；旧快照不自动知道未来。

## 维护机：从三个明确归档准备

在受信仓库根运行，维护机需要 Linux amd64、Python3、sh和sha256sum：

```sh
python3 scripts/release/prepare-offline-media.py --b16-archive /approved/meshstrata-b16-local-rc1.tar.gz --controller-archive /approved/controller-egress-recovery-v1.tar.gz --service-archive /approved/egress-service-profile-v1.tar.gz --destination /media/NEW-offline-rc
```

目的地的父目录须已存在、由管理员/root拥有且不可被其他用户修改。约需198MiB展开
空间，准备端预留另64MiB；不复制原归档，不生成另一整套发行归档。目标运行正式
入口时 `/tmp` 小规模调用至少留128MiB（恢复数据体积另计），沿用原平台/内存条件。

入口先按固定摘要验证三个打开的归档，再安全提取其唯一原目录到自有暂存；拒绝
路径穿越、链接、特殊文件和超限条目，保持原签名字节。它调用原正式 verify，再
以 no-replace 原子发布，换到最终路径后再次 verify。只在完整完成后返回 ready；
相同已完成目录重复调用只验证并返回 already_ready，未知/半成品目的地一律不覆盖。
中断可能留下 `.offline-media-stage-*`；重新运行可用新暂存，旧暂存不会被认领为
完成件。确认进程结束后，管理员仅可处理自己本次的暂存，不能清理旧包或健康实例。

把整个完成目录搬到另一位置后重新运行 `sh ./media.sh verify`。介质搬运核验不
替代目标平台的安装/恢复验收，也不新增公网 T04、跨 schema 或自动服务恢复能力。
