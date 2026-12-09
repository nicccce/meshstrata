# B16 日志策略独立组合验收

本轮最终固定候选完整通过，见 [RESULT.md](RESULT.md) 和 [evidence.json](evidence.json)。依据产品设计§2.12，源码基线为 `bf47127`。只写本目录和自有私有状态；不改产品、旧报告、安装包或宿主服务，不执行Git写入。

## 复跑

```sh
# 只读核对当前最终候选。每次分别验两种manifest摘要，比较151项name→SHA256。
python3 -B scripts/integration/b16logpolicy/run.py --preflight \
  --backend-ready .local/b16-log-policy-final-ready.json --allow-built-candidate

# 新目录；已存在的索引拒绝覆盖。本轮通过索引为run9。
python3 -B scripts/integration/b16logpolicy/run.py --run .local/b16logpolicy/run10 \
  --backend-ready .local/b16-log-policy-final-ready.json --allow-built-candidate

# 如只需复验到期消费落盘/断线/重启，可追加 --focus expiry。
```

正常要求API契约和两方ready。`--allow-built-candidate`对应本轮明确要求：发布方smoke仍pending时，独立消费已完成构建并提供摘要的最终字节；仅对名为`b16-log-policy-final-ready.json`且状态`built_final_smoke_pending`、binaries齐全的交接适用。记录保留其原状态，不冒称发布方已验收。最终已有ready时无需此例外。缺交接退出3，容量不足退出4，不启动实例。

## 夹具和真实断言

- 真实Controller普通CLI、SQLite、HTTPS及管理员初始化，普通入网的control_only Agent；无需代理内核或安装服务。核对实际`/proc/PID/exe`，正式内嵌页面的index和每个实际加载资源逐响应验摘要。可兼容同源受信静态转发，结果明确实际采用何种路径。
- 首次由浏览器正常登录，之后只复用该浏览器取得的私有会话，逐次从Settings → Logs操作；不以API登录cookie替代该登录。五项设置、debug、非法输入和过期修订写入都走页面；并发对照由另一普通管理员API写入。
- 页面每次保存只发一次PUT；debug明确填写20秒并勾选确认，只发一次POST。每阶段操作前后各2秒无策略轮询或远程refresh。读取节点当前缓存不冒充新远程采样。
- `disk.py`只读审计真实日志的权限、inode、链接数、大小和JSON行。正常轮转删除了已打开文件时（nlink=0）有界重采，不将其误判为不安全硬链接；nlink>1仍拒绝。API尾部与磁盘按带时区的真实时间、级别、消息核对。
- 通过自有Controller真实TLS错误路径产生有界ERROR负载，不回放writer、不手写日志。验证1024B单文件、2份上限及删除旧文件，再由页面改为4份/1536B合计/6秒保留，真实等待到期清理，不改文件时间或宿主时钟。
- warn基础策略下启动debug，关页并在到期前重启Agent，核对原截止未延长。停止自有Controller后保持Agent同PID跨过截止，先读实际私有文件证明后台`consumed=true`已落盘，再读取本机健康报告和文件INFO条目的抑制情况。恢复双端并核对expired/warn；到期后重启不续租。
- 停Agent后由页面保存新策略，显示offline和旧actual修订；普通重连后确认最新期望。页面非法输入不写；后端非法基础debug级别400；并发旧revision返回409，保留草稿且不自动覆盖。

根卷只写小型索引/交接/结果，预算256KiB，保留16MiB。普通状态在私有`/tmp/meshstrata-b16logpolicy-*`，预计不足4MiB/次；浏览器临时数据使用新的0700私有`/dev/shm/meshstrata-b16logpolicy-*`目录，避免Chromium占满小/tmp。启动至少/tmp48MiB、RAM目录所在卷64MiB，执行中各保留32MiB；资源监测只停止本轮独占cgroup。角色只读复用，无大型复制或编译。

索引在`.local/b16logpolicy/RUN`，含候选/契约快照与私有输出路径；凭证、浏览器会话、原始数据库/日志/截图均留在私有目录，不纳入公开证据。完成后正常停自有进程，检查cgroup空并移除，再精确移除对应RAM临时目录；保留原始证据。阶段交接为`.local/b16-log-policy-qa.json`。

本轮仅同boot内普通进程重启，不是平台安装/系统重启验收。未复跑多平台、转发、B18、外部T04，也未独立注入壁钟回拨、FIFO、ENOSPC等故障。它们不能从本轮成功推定通过。
