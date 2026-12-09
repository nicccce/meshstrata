# Schema15 恢复验收开发包

本包是本地开发信任下的恢复验收输入，不是生产发行、安装介质或原地升级入口。
Node 包包含固定 Controller/Agent、原 Installer/模板和锁定 Mihomo；新 Recovery
支持原 schema12 精确 profile 和新的 schema15 精确 profile。每次备份、恢复必须
使用同一份 Node 签名索引和相同角色字节；不能在12/15间隐式迁移或跨包替换。
复用角色仍报告其原 dev/unknown 构建身份，不代表干净HEAD构建。

先从管理员独立批准渠道取得公钥文件SHA256、Recovery二进制SHA256及Node索引SHA256，
核对后执行。包内公钥不自证信任。发布签名私钥、Controller主密钥、节点身份和随机
32字节恢复秘密是不同材料；恢复秘密由操作者普通keygen生成并与加密归档分管。

```sh
sha256sum /approved/meshstrata-recovery /approved/schema15-review.pub
openssl pkeyutl -verify -rawin -pubin -inkey /approved/schema15-review.pub \
  -in /approved/recovery15/SHA256SUMS -sigfile /approved/recovery15/SHA256SUMS.sig
(cd /approved/recovery15 && sha256sum -c SHA256SUMS)
/approved/meshstrata-recovery keygen -output /separate-private-keys/recovery.key
```

普通备份前先停止所选Controller、Agent及其自有runtime，保留身份、审批和数据，
不得按通用进程名结束其他实例。工具检查原锁、权限、密钥和WAL一致性；不会代停服务。
以下APPROVED变量只放公开路径/指纹，不能放私钥或密码字节：

```sh
meshstrata-recovery backup -agent-config /private/agent.json \
  -release-dir "$APPROVED_NODE_PACKAGE" -trust-key "$APPROVED_PUBLIC_KEY" \
  -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" \
  -key-file /separate-private-keys/recovery.key -output /private-backups/node.msb \
  -ack-services-stopped
meshstrata-recovery backup -config /private/controller.json -agent-config /private/agent.json \
  -release-dir "$APPROVED_NODE_PACKAGE" -trust-key "$APPROVED_PUBLIC_KEY" \
  -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" \
  -key-file /separate-private-keys/recovery.key -output /private-backups/combined.msb \
  -ack-services-stopped
meshstrata-recovery restore -input /private-backups/combined.msb \
  -release-dir "$APPROVED_NODE_PACKAGE" -trust-key "$APPROVED_PUBLIC_KEY" \
  -trust-key-sha256 "$APPROVED_KEY_FILE_SHA256" \
  -key-file /separate-private-keys/recovery.key -target /private/NEW-EMPTY-TARGET \
  -ack-snapshot-boundary -ack-original-node-paths
```

目标必须不存在，按原服务UID操作。恢复不是安装好的系统服务；恢复后的Agent
需要在独立干净环境映射返回的原逻辑state路径，不重新enroll、不改checkpoint摘要。
这份Node包直接含实际Controller；若操作者显式传controller-binary/controller-sha256，
备份和恢复均需相同批准字节，这些参数本身不能建立信任。

schema15仅额外保存每组件logs/.managed-policy.json控制记录及存在性/摘要；不携带
日志流、锁、socket或tmp。恢复保持authority、revision高水位、基础策略、UTC/boot
截止和consumed原始字节；运行管理器对已过期、跨boot或已消费记录恢复基础级别。
不可删除高水位/重算租期来假装恢复成功。Controller DB比在线Agent旧时应隔离并
人工协调期望，不清本机状态。快照后撤销、密码/token/密钥变化不在旧快照内，重新
开放前必须核对最新撤销；恢复不能声称自动保留快照之后的变化。

旧schema12备份使用原Node包与原Recovery入口；新工具只在选择该原profile时处理
相应旧格式。旧工具处理15、交叉profile、错密钥和已有目标必须拒绝。设置私有且
容量足够的TMPDIR用于验证副本。生产签名、服务安装和完整冷恢复行为由独立验收
另行确认，不能把签名/索引预检通过当作恢复通过。
