# Controller schema 12→15 离线副本演练

本入口用两版固定开发介质和原版 Recovery 还原出的 `controller.db`，验证一份私有 SQLite 副本能否从 schema 12 迁移到 15。工具保留原还原库的字节，全程保持 Controller、Agent 和服务管理器离线。预检与升级准入仍由 [Controller-only 只读预检](../controller-upgrade-preflight/README.md) 处理。演练通过时仍返回 `upgrade_allowed: false`。

## 输入与运行

- 在有 Linux、Python 3.11+（含 `sqlite3`）及支持 Ed25519 的 OpenSSL 的维护机运行。将脚本与相邻的 `controller-upgrade-preflight` 目录从同一可信仓库版本取得。
- 提供已解包的源介质 `b16-egress-observe-fix-v1` 和目标介质 `b16-schema15-install-dev1`。工具复用预检内置指纹和每个角色的签名校验，并要求共同的 001–012 SQL 摘要一致。
- 用源版本对应的原版 Recovery 和独立批准的发行公钥，将真实冷归档恢复到新的私有目录。保持还原目标停止，确认恢复命令成功且已清除旧管理会话。参见 [B18 Recovery](../../../documents/deployment/B18-recovery.md)。演练参数仅接收还原后的 `controller.db`，Recovery 密钥和归档仍由原 Recovery 工具处理。
- 还原库必须是 `0600` 的普通文件、单硬链接，直属目录权限为 `0700`，并且没有 `-wal`、`-shm` 或 `-journal`，包括空 sidecar。请保留任何未完成的 SQLite 恢复现场，由原 Recovery 重新生成一致副本。已有 scratch 目录须由当前用户拥有、权限为 `0700`，与还原库直属目录及两个介质目录分开。

```sh
umask 077
scratch=$(mktemp -d /tmp/controller-schema-rehearsal.XXXXXXXX)
python3 -B scripts/release/controller-upgrade-rehearsal/main.py \
  --source-media /approved/media-observe-fix \
  --target-media /approved/media-schema15 \
  --restored-db /private/new-recovery-root/controller/state/controller.db \
  --scratch-dir "$scratch" \
  --ack-offline-restored-copy
```

默认退出时清理临时副本。添加 `--output-db "$scratch/schema15.db"` 可保留一个此前不存在的直接子文件。保留的文件为 `0600`，含敏感业务数据，应留在私有工作区并按恢复材料的保管规则处理。JSON 报告写 stdout，只包含状态、检查项及错误码。退出 0 表示离线演练通过，退出 3 表示阻断，参数解析错误退出 2。

## 验证范围

1. 从固定目标签名归档读取并重新校验 `013_b13_node_metadata.sql`、`014_b13_location.sql`、`015_b16_log_policy.sql`。用原还原库的只读文件描述符复制并验证字节，SQLite 只打开暂存副本。
2. 验证副本的 001–012 连续历史、完整性、外键与还原后的管理账号状态。复现目标 Go 存储迁移的事务边界。使用一个 SQLite 连接，在事务前关闭外键强制，在同一事务内按序执行三份 SQL 并写入各自历史，提交前检查外键，结束时恢复强制。SQL 错误和外键检查失败会回滚整组迁移。目标归档中的实现见 [Go 存储迁移器](../../../controller/internal/storage/storage.go)。
3. 验证 001–015 连续历史、完整性、外键、原有 schema 对象、原迁移记录、`settings`、实例 ID 与各原有表行数。核对新建地理位置功能默认禁用、日志策略未配置、相关缓存与请求表为空。成功后对副本 checkpoint 并转回单文件；再次比较原还原库的文件标记及全文件 SHA-256，由相同字节确认其 schema 仍为 12。

演练使用 Python 的 SQLite 驱动执行签名 SQL。目标 Controller 的启动、工作进程、服务切换、写入隔离及回退事务均需独立验收。含新版写入的数据库也需要独立的回退或前向修复方案。

## 定向验证

```sh
python3 -B scripts/release/controller-upgrade-rehearsal/test_rehearsal.py \
  --source-media "$PWD/.local/offline-media/linux-amd64-observe-fix-v1" \
  --target-media /tmp/b16-log-policy-schema15-media/media -v
```

测试用真实签名介质的 001–012 SQL 建库，添加节点、凭据和自定义设置，在 `/tmp` 自建目录中覆盖保留与自动清理、介质篡改、迁移历史缺口、路径及文件类型限制、sidecar 阻断、外键导致的事务回滚和 SQL 失败时的暂存清理。真实冷库复验另外使用 [旧版归档交接](../../integration/b16restore/LEGACY-RESULT.md) 中的原签名归档和冻结原 Recovery。复验结果与版本摘要见 [evidence.json](evidence.json)。
