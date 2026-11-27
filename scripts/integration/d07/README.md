# D07 有界本地诊断

固定产品：`e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd`。本目录不修改产品，不包含 SSH、Git 写操作、业务 SQL 或完整历史回归。报告见 `documents/backend-delivery/D07.md`。

- `peer.py`：可单独复用的 Linux Unix 身份采样器。以唯一 `kernel-process.json` 中的 PID/start/exec/argv 为 expected；并行实例的选择另以 exe 和 state 下的 `-f` 配置检查唯一性。每次先 fsync 完整私有事实，再判断。输出只含身份、路径、摘要与错误码；RPC 原响应保存在私有文件。失败返回记录及非零退出码，不允许以同 UID 替代精确 PID。
- `negative.py`：普通自有 Unix 服务的诊断器正负控制，**不是产品复现**。线程监听阳性；同 UID 错误 PID、错误 start、两个候选、旧 listener unlink 后替换、残留 socket 文件均须拒绝。
- `local.py`：最多选择一条 `peer` 和一条 `outage`，不自动重跑失败状态。仅导入 `.local/d07/source` 下固定 commit 的只读 helper，二进制只来自原 stage3 目录。`outage` 专门等待原 R05 类 `applied=true / verification=failed / cleanup=pending` 前提；45 秒未到达则原结果保留 fail，并正常停机，不能把不同 pending 状态签成原场景通过。
- `resume.py`：只用于该 `outage` 原状态已被工具正常停机后的**一次**有界普通恢复 continuation；不新建订阅、不替换 DELETE 意向，必须标注包含 Controller/Agent 重启。它不能提供 exit-only 恢复证据。
- `history.py`：只读定位原 F01 源码、RPC、日志和最后身份/FD/inode证据，核对 205 旧文件与 19 工具摘要；不输出 RPC body。
- `scan.py`：从实际生成材料、HTTP 私有记录、cookie 扫描模式构造 literal/JSON/base64/base64url/hex 模式，扫描精确公开交付及私有进程日志。原配置、RPC 和请求记录包含秘密，不能公开。

已完成的两个本地产品状态不得重复刷绿。需要另一轮产品执行时由用户安排；本次不自动继续。普通 Unix 反例不计产品状态。

可单独运行身份采样（先准备本轮专属 0700 私有目录；文件 0600）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/d07/peer.py \
  --state /absolute/owned/agent/state \
  --binary /absolute/fixed/mihomo \
  --journal /absolute/private/d07/peers.jsonl --phase before-cleanup
```

本地产品工具的准备：从固定 commit 只读 `git show` 导出 `agent/internal`、`controller/internal` 的 Go/SQL 以及 `scripts/integration/{i03c,r03,r06}/local.py` 至 `.local/d07/source/`；逐文件 SHA256 写入 `.local/d07/source-manifest.json`，源文件置为 0400。不得使用并发 checkout 的产品内容。运行时 `local.py` 再核 manifest 和 stage3 的九项 `SHA256SUMS`。本次没有编译诊断程序或运行 Go 门禁。

```bash
PYTHONDONTWRITEBYTECODE=1 GOMAXPROCS=1 python3 scripts/integration/d07/local.py peer --root .local/d07/unique-peer-root
PYTHONDONTWRITEBYTECODE=1 GOMAXPROCS=1 python3 scripts/integration/d07/local.py outage --root .local/d07/unique-outage-root
```

若沙箱禁止 socket，必须走正常授权；不能绕过。本次首次准备在任何产品启动前被拒，随后获正常授权执行。进程仅在 PID/start/argv 匹配时停止；正常 `stop-runtime` 是最后工具收尾，与产品 cleanup 确认、物理端口重绑分列。

采样拒绝路径 inode变化、同路径多个 listener 或候选歧义；这是保守的瞬时诊断，不是原子安全授权。socket 路径的文件 inode 与 `/proc/net/unix`/FD 的内核 socket inode 分别记录，不能直接比较两种 inode 的数值。PID namespace差异、不可读 `/proc`、继承/传递 listener FD 的服务都需要单独解释；不得因此放宽 Mihomo 的严格 owned PID 校验。
