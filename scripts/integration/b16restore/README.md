# Schema15 日志策略冷备恢复独立验收

首次独立运行 `run1` 的步骤和产物摘要见[验收报告](RESULT.md)及[首次运行证据](evidence.json)。最终发布交接更换了 Recovery 二进制及其签名索引。协调方使用最终工具、相同停机源和旧归档执行 `final1`，经过单 Agent 和组合恢复、兼容与拒绝检查、恢复后重放和重启，共 25.22 秒。最终工具 SHA256 为 `a9b1ab4a944f6a1aaae60d4757ec0c8797fb6278f731180412f7052ddba600be`。[最终候选复跑证据](final-evidence.json) · [旧版归档来源](LEGACY-RESULT.md)

## 复跑入口

```sh
# 只读核对签名、完整索引、源码归档、角色和12/15迁移：
python3 -B scripts/integration/b16restore/run.py --preflight \
  --handoff .local/b16-recovery-ready.json

# 完整真实CLI，复用已停机seed1及真实旧归档legacy1；已有run1不覆盖：
python3 -B scripts/integration/b16restore/run.py --run .local/b16restore/run2 \
  --handoff .local/b16-recovery-ready.json \
  --seed .local/b16restore/seed1 --legacy .local/b16restore/legacy1
```

`seed1`由真实Controller/Agent/runtime正常生成：schema15、revision3、configured=1，info / 2048B / 3份 / 6144B / 120秒，6秒debug已自然消费。角色必须与交接相同，不能新建不同节点或用合成管理记录代替。`legacy1`由已批准原签名12包和旧工具正常生成，保留真实旧格式归档。它们的正常进程已停，原冷源路径已归还，可以直接复用。

仅确需新基线时：

```sh
python3 -B scripts/integration/b16restore/seed.py --run .local/b16restore/seed2
python3 -B scripts/integration/b16restore/legacy.py --run .local/b16restore/legacy2
```

## 执行与保护

- `preflight.py`读取真实发布ready；缺文件/未ready退出3，不启动资源。验证公开key文件pin、Node/Recovery/profile签名、所有payload、源码tar和完整inventory、精确12/15序列及角色绑定。`evidence_level`的发布方原声明保留，独立结果另行记录。新key的认可仅限本次本地开发QA，不是生产授权。
- `execute.py`只调用真正公开Recovery CLI，完成旧归档新工具兼容、Agent-only及组合冷备/空目标恢复、控制文件完整字节/数据库核对、离线本机实际策略、登录/会话失效/身份重连、原debug请求重放及再次重启。检查旧工具和12/15交叉profile在最终目标创建前拒绝。不调用Go内部preverified测试入口，不修改DB/checkpoint来放行。
- `recovery.py`保存私有CLI回执；key-file仅传路径，恢复秘密不进argv/环境/公开日志，且与归档父目录分离。`checks.py`只读核对权限、身份、策略字节和冷DB行/迁移，不改写源。
- `isolate.py`使用独占mount/netns/cgroup，512MiB进程限额。解密scratch在新0700私有RAM目录，普通状态在私有/tmp。启动至少根16MiB、tmp48MiB、RAM96MiB；执行时根保留16MiB、tmp/RAM各32MiB。越线仅停止本轮cgroup，不清理别人的文件。
- 原Agent冷state先移至自有保留路径，恢复镜像才映射至空原逻辑路径。正常停止本轮Agent/kernel后解除映射、归还原冷源。父进程在本轮进程和mount namespace全部退出后可精确修复该自有保留路径；最终通过没有用到此补救。
- 原角色/包只读复用，无大型根或包复制。原始凭证、会话、恢复秘密、数据库、日志和截图/回执均留私有路径，不进入公开证据。`.local/b16restore/INDEX/private-output`指向对应私有产物；阶段交接为`.local/b16-recovery-qa.json`。

角色包/普通CLI/完整签名介质三层分开。本轮没有安装服务、跨系统重启、时钟回拨、全转发/B18矩阵或外部T04；未覆盖项见最终报告，不能用组件检查或旧矩阵替代新版介质验收。
