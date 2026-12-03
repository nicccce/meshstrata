# BUSY 页面修复：Linux amd64 本地 RC 候选

本介质使用独立的 `b16-egress-observe-fix-v1` profile。Controller 保留原 B16 后端及
已验出口恢复查询补丁，嵌入 `edd40fe` 对应的已编译前端；服务适配器重新绑定新
Controller、签名清单及 manifest。原 B16 Node、Installer、Mihomo、Recovery 字节
不变。旧介质及 `b16-egress-controller-v1` 恢复入口继续独立使用，不作原位升级。

本地 RC 签名不是生产发布授权。新介质的页面实机验收状态以本次独立验收记录为准；
原源码编译页面的 20 组检查不替代新候选验收。公网 T04、跨 schema/profile 恢复、
旧受管 Controller 接管以及恢复数据自动安装为系统服务均不在本次范围。

## 在目标机核验

将整个介质复制到新建的管理员独占目录，保持目录权限及执行位。不要用硬链接、
不要合并健康实例；路径及祖先应由 root/当前管理员拥有，其他用户不可写。
从独立认可渠道取得本候选 `media.sh` 和顶层 `SHA256SUMS` 的完整 SHA256，先逐一
比较，再运行以下相对命令。随包摘要不能自行建立信任。

```sh
sha256sum media.sh SHA256SUMS
sh ./media.sh verify
sh ./media.sh node --verify-only
```

成功以 `OFFLINE_MEDIA_VERIFIED profile=b16-egress-observe-fix-v1` 结束。它只代表
文件及正式签名/角色核验通过；安装成功、setup report、apply 和当前 ready 仍是
不同状态。失败退出非零，不能继续。顶层 MEDIA.json/清单仅作搬运索引，无新外层签名。

原独立公钥文件 SHA256 保持：

- B16：`9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`
- Controller：`d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781`
- 服务适配器：`f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14`

新归档、Controller/适配器摘要及模板指纹见本候选独立交接。入口固定精确签名索引，
不能仅以“同一签名密钥”替换另一版产品。

## 新装及冷备恢复

Ubuntu/systemd 和 Alpine/OpenRC 沿用正式服务入口；原已安装实例保护不变。
地址、canary 和信任均须由本机管理员明确认可。普通用户不手编产品配置 JSON。

```sh
sh ./media.sh svc install --role controller-only --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
sh ./media.sh svc status
sh ./media.sh svc health --component controller
```

首次安装隐藏输入管理员口令，自动化用既有 `--admin-input-stdin` 的受限 stdin。
local TLS 仅用于短期本地 CA；正式 HTTPS 用原 `--tls-mode import` 和独立认可的
证书/私钥/Web CA。Web CA 与节点管理 CA 分别核对。both 首次安装改为 `--role both`，
退出 3 表示还需节点 setup，不代表完整就绪。页面给出的原 plan/enrollment_token
只经私密文件或匿名 pipe 传递，不放 argv/env：

```sh
sh ./media.sh svc install --role both --node-input /private/node-setup.input --node-ca-file /private/control-ca.pem --node-ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_OR_MESH_IP:8444
sh ./media.sh svc health --component node
```

独立新节点用 `sh ./media.sh node` 加原 Installer 的 Controller、CA、保护端点及
`--input-stdin` 参数。继续依靠页面明确 apply 和当前有效观察；BUSY 仅继续有界读取，
不重新申请观察、不伪造 ready。服务分别使用 `svc start|stop|restart --component controller|node`。

```sh
sh ./media.sh svc recovery-keygen --output /separate-recovery-keys/profile.key
sh ./media.sh svc stop --component controller
# 若备份本机 Node，先正式停止 Node 及 owned runtime。
sh ./media.sh svc backup --key-file /separate-recovery-keys/profile.key --output /private-backups/controller.msb --ack-services-stopped
# 同窗备份 Node 额外给 --agent-config /etc/meshstrata-node/agent.json
sh ./media.sh svc restore --input /private-backups/controller.msb --key-file /separate-recovery-keys/profile.key --target /srv/new-recovery --ack-snapshot-boundary
```

密钥父目录 0700、文件 0600，与备份分管；密钥、口令、部署私钥不进入介质。
恢复继续核对冷状态、WAL、一致数据库/配置/密钥、原 B16 产品身份及本次精确
ControllerSHA256。旧 profile 的备份必须用旧 Controller/原入口恢复，不能跨版本
“接受新 hash”。Node 还需 `--ack-original-node-paths`，只在独立空目标按原逻辑路径恢复。

恢复是空目标数据恢复。随后以原 UID 运行本次
`releases/controller-observe-fix-v1/meshstrata-controller run -config` 加回执配置路径，
不自动成为受管服务。重新开放前先登录核对节点/线路/订阅、已撤销状态，并按独立记录
补齐快照之后的撤销及口令/token/密钥变更；旧快照不包含未来变更。

## 维护机准备

从受信仓库入口运行，三个归档均为显式输入，目的地父目录须已存在且安全：

```sh
python3 scripts/release/prepare-observe-fix-media.py --b16-archive /approved/meshstrata-b16-local-rc1.tar.gz --controller-archive /approved/controller-observe-fix-v1.tar.gz --service-archive /approved/egress-service-observe-fix-v1.tar.gz --destination /media/NEW-observe-fix-rc
```

维护机需 Linux amd64/Python3；目标只需 sh、sha256sum 及平台常规工具。准备先核验
三份固定归档，再展开一次、调用原正式验证、no-replace 原子发布。重复执行仍检查
所有输入及来自受信源码/归档的完整清单；未知已有目录拒绝覆盖，中断暂存不被认领。
按实际展开大小另留 64MiB，运行小规模 verify/恢复时 `/tmp` 至少留 128MiB，真实
备份数据所需空间另计。介质不复制源归档、不读取维护机本地路径索引、不携带秘密。
