# 单 Controller 维护窗口与新版副本启动

2026-12-13 在隔离 Ubuntu 24.04.3 / systemd 255 实例上完成 `maintenance2`，耗时 158.778 秒。[脱敏结果](evidence.json)包含首轮失败和最终复跑。原安装始终保留旧版程序、服务配置和版本 12 数据库。新版使用独立还原目录和临时 unit。两次预检均保持 `blocked`，本用例不会批准升级。

## 验收过程

1. 使用[单角色安装用例](../single/README.md)的独立系统根、PID 1 和回环网络。正式安装 `b16-egress-observe-fix-v1`，以 `b16-schema15-install-dev1` 为目标完成签名和运行中预检。通过测试 CA 验证 HTTPS，并实际登录以产生可核对的管理会话。
2. 取得原安装器的排他锁，从客体内验证第二个持锁请求被拒绝。加载临时 systemd 启动条件、正常停机，检查进程和管理、控制端口均已退出。真实执行一次 start，要求条件未满足、服务仍停止。第一次进入维护后主动抛出 Python 异常，核对限制移除、原程序恢复、原会话可用，并再次取得安装锁。
3. 第二次维护同时持有原状态的 `process.lock`。在私有暂存目录复制完整停机状态，验证每个文件的内容、权限、归属和独立 inode。只在备份命令的子挂载命名空间内将暂存目录绑定到配置要求的路径。原版 `media.sh svc` 正式入口完成密钥生成、冷备及恢复。错误密钥必须返回 `BACKUP_INVALID_OR_WRONG_KEY`，且不留下目标。正确密钥恢复至新目录，核对档案摘要、数据库身份与设置、管理 CA、凭据、TLS 和主密钥。原库存在有效管理会话，还原库清空管理会话并关闭首次初始化。
4. 让目标介质中已核对摘要的 Controller 以原服务账户启动临时 unit。检查进程视图中原状态和原配置目录确实不可访问。真实 Go 程序迁移还原库至版本 15。HTTPS 就绪返回 200，原会话返回 401，原管理员密码登录返回 204，新会话返回 200。停止临时 unit 后核对完整迁移序列、完整性、外键、实例身份、设置和原安装快照。
5. 移除维护限制并重启原程序。原会话仍有效，副本创建的会话返回 401。最后正常停止实例并离线验证版本 12，38 项文件记录前后一致。系统根、归档、密钥和 cgroup 随本轮实例清理。

### 首轮失败与范围限制

`maintenance1` 直接使用原签名工具读取停机源，归档生成和还原均成功。源目录比较发现 `controller.db-wal`、`controller.db-shm` 和父目录记录发生变化，因此判定失败。第二轮保留了相同的严格检查，并隔离原版工具的读取位置。旧版签名介质未改动。

本用例仅验证隔离机器上的受管服务、配合排他锁的进程以及异常退出时的清理。临时启动条件在系统重启后失效。尚未验证掉电或强杀恢复、真实主机的网络写入隔离、持久服务切换、提交后业务写入的保留与修复、Alpine/OpenRC 或双角色维护。不得把此脚本作为生产主机的升级入口。

## 复跑

沿用[单角色用例](../single/README.md)的两份原介质、Ubuntu 用户空间、私有命名空间和 cgroup v2 条件。另需客体的 systemd-run、unshare、mount 和 flock。仅使用全新的私有索引，禁止 Python 优化模式。

```sh
python3 -B -m unittest discover -s scripts/integration/controllerupgrade/maintenance -v
unshare --mount --propagation private python3 -B \
  scripts/integration/controllerupgrade/maintenance/run.py \
  --run .local/controllerupgrade/maintenance-recheck
```

输出索引中的 `owner.json` 指向本轮私有日志目录。仅在内部排障使用原始日志和文件快照。脚本会清理本次安装根，独立旧版验收留下的停止根不会被复用。
