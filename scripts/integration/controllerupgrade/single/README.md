# 旧版 Controller-only 原生安装与只读预检

本用例用签名介质 `b16-egress-observe-fix-v1` 在空产品目录的 Ubuntu 24.04 隔离根里执行 `media.sh verify` 及 `media.sh svc install --role controller-only`，随后用 `b16-schema15-install-dev1` 作升级预检的候选介质。冻结预检 `main.py` 的 SHA-256 为 `7106537c89469454df11dd7fb0a37c41851b6544826866d51f6064e6b433bb31`，`profiles.json` 为 `57b51f08044c5d16b612ad6194cf38e91efd70f0177a26c613d0ed9ece66b31a`。

私有命名空间启动真实 Ubuntu systemd PID 1，只有回环网络。用例先通过测试 CA 验证 HTTPS `/readyz`，再核对正在运行的 Controller。之后只停止该隔离实例内的 Controller，验证 `ActiveState=inactive`、`MainPID=0` 以及 systemd 正常退出，在只读挂载中执行停止后预检。旧版正式安装生成的账户、意向、材料、服务单元和数据库原样参与预检。

## 实测结果

`single4` 中，旧介质校验和正式安装均退出 0，安装程序返回 `controller_installed`，Controller 已初始化、未安装 Node，已装及运行中 Controller 的 SHA-256 均匹配旧介质。独立的回环 HTTPS 就绪检查返回 200。[公开证据](evidence.json)

| 检查 | 在线 | 停止后离线 |
| --- | --- | --- |
| 签名、迁移前缀及原安装所有权 | 已核验 | 已核验 |
| 实际 systemd 进程、程序和账户 | 已核验 | `CU_LIVE_RUNTIME_NOT_OBSERVED` |
| SQLite | 有 1,491,472 字节 WAL，预检未读取 schema，返回 `CU_WAL_COLD_VALIDATION_REQUIRED` | WAL 为零；只读观测 schema 12 |
| 空间估算 | 两设备均满足 | 两设备均满足 |
| 文件快照 | 40 项中只有 `controller.db-shm` 和 `controller.db-wal` 在服务运行期间变化 | 只读挂载内 38 项完全一致 |

两次预检均退出 3，报告 `blocked`、`upgrade_allowed=false`、`read_only=true`、`writes_performed=false`，且未创建升级工作目录。共同阻断项为 `CU_UPGRADE_TRANSACTION_MISSING`、`CU_SCHEMA_ROLLBACK_UNSUPPORTED` 和 `CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED`。stdout 和 stderr 中未检出测试管理员口令或受检材料。测试截至只读预检，目标版本、迁移、备份和回退均未执行。

`single5` 对 `single4` 保留的同一停止根重验离线预检，得到相同阻断项、schema 12 和相同的 38 项快照摘要。

## 复跑

需要有权管理自有命名空间的 root、可写 cgroup v2、支持私有挂载和 `pivot_root` 的 Linux、至少 320 MiB 的 `/tmp` 可用空间，以及 Python 3、OpenSSL、curl、iproute2 和 util-linux。Runner 使用以下现有输入，并将介质和 Ubuntu 用户空间只读挂载。

- Ubuntu 24.04 用户空间位于 `.local/b16service/run1/ubuntu-root/usr`。
- 原介质位于 `.local/offline-media/linux-amd64-observe-fix-v1`。
- 候选介质位于 `/tmp/b16-log-policy-schema15-media/media`。

在仓库根目录下选择一个新索引运行。

```sh
unshare --mount --propagation private python3 -B \
  scripts/integration/controllerupgrade/single/run.py \
  --run .local/controllerupgrade/single-recheck
```

可加 `--offline-only`，仍正常安装、检查 HTTPS 并停止 Controller，再进行离线预检。可在另一个新索引下用 `--stopped-run <原私有索引>` 对同一份保留的停止根重验离线预检，前提是原先记录了服务和 systemd 正常停止。预检原始输出、完整文件快照和保留的停止根位于 `owner.json` 指出的私有临时目录。快照比较文件内容、所有权、权限、inode、链接及修改时间，读取可能更新的 atime 不纳入比较。
