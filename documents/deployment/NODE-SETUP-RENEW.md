# 已安装节点的新计划续认与 SETUP_LOCAL_MISMATCH 分诊

2026-12-02。分诊基线为 `c46017bfe126fbf4d17c6570b88647ab7dbddf07`，
只读核对 [原 Alpine 结果](../../scripts/integration/coreopenrc/RESULT.md)及其 `renew.py`，
没有修改 QA 目录或 CORE-EGRESS-DEPLOY.md，没有产品补丁、重签包或放宽校验。

**结论：复现并定位到验收 stdin 传输错误，Agent 拒绝空输入符合预期。** 留档输入
严格解码、plan/choices/digest 均有效；同一节点的材料与 outbox 绑定也有效。该脚本
通过当前宿主 util-linux2.41.3 的 `nsenter --join-cgroup` 传入 stdin：自有最小
namespace 中，751 字节输入到直接 cat/su+cat 时均变成0字节，冻结 Agent 返回同一
`SETUP_LOCAL_MISMATCH`。移除 join 参数后 cat 原字节完整；只加 no-fork 没有修复。

上游该版本 `open_cgroup_procs()` 把局部 fd 初始化为0，而 `open_target_fd()` 先关闭
非负旧 fd，因此关闭了 stdin；随后 cgroup 文件占用 fd0 并被读到 EOF。这与本机
参数对照吻合。[util-linux v2.41.3 原始源码](https://github.com/util-linux/util-linux/blob/v2.41.3/sys-utils/nsenter.c#L358)
这是工具/夹具边界，不是 setup 输入协议或身份校验的缺陷；未修改宿主 nsenter。

保留 join-cgroup、独立 session 和所有 namespace/目标归属检查，将输入放到独立
匿名 pipe FD，通过 pass_fds 保留，在进入 namespace 后恢复 stdin，cat 收到完整
751字节；冻结 Agent 对同一过期合成计划返回正确 `SETUP_PLAN_STALE`。空输入仍
返回 `SETUP_LOCAL_MISMATCH`。可参考 [夹具专用 helper](../../scripts/integration/setuprenew/namespace_input.py)：

```python
# existing_checked_argv 保留原目标/root marker 检查和命令参数。
i = existing_checked_argv.index('/bin/sh')
result = run_namespace(existing_checked_argv[:i], existing_checked_argv[i:], raw_setup_bytes)
```

此 helper 不提供目标授权，不能替代原 fixture 的归属验证；不把计划/token 放 argv、
env或临时公开文件。没有改原 renew.py，也不将旧 QA 失败追认为续认成功；独立验收
可采用已验证的传输方式续跑原范围。

## 管理员的正常路径

1. 原计划过期、节点 revision 已变或界面显示 stale 时，按当前 revision、原明确
   choices 从正常页面/API取得新计划。继续使用原身份/私钥，当前有效身份的
   enrollment_token 可空。存在活跃线路依赖时，Controller 的 DEPENDENCY_IN_USE
   仍有效，不能换 key/手改 CAS 强行通过。
2. 受管节点沿用 [原安装命令](../../installer/README.md)，只换成新批准的受限输入，
   保持原包、公钥/CA、Controller/API/mesh endpoint和全部本机保护策略。安装器
   核对原意向，新 plan 本身不会改变同一 node/choices 的本机配置或材料引用；
   需要 setup 时先停止其自有服务，再运行 setup 并恢复服务。不同 node/策略仍拒绝。
3. 手工 CLI 部署须先正常停止对应 Agent 和 owned runtime，再以原 UID 执行
   `meshstrata-agent setup -config 原配置 -input-stdin`。运行中的 Agent 持有生命周期锁，
   并行 setup 返回 `SETUP_UNAVAILABLE`，不能把它解释为这里的空输入错误。
4. report accepted 后，通过正常页面明确 setup-apply，再启动/检查 Agent 的当前
   observation/ready。setup receipt 或进程健康不是业务 ready。不删除 outbox、
   marker、checkpoint 或材料来修正输入，也不重置身份。

## 本次定向检查

- 冻结 Controller `ec73363b…`、B16 Agent `18e89436…` 和 Mihomo `19cbe7ba…`，
  一个新自有 loopback HTTPS/mTLS 节点，通过首次 setup/apply/ready、新 plan 的
  setup/apply/current ready，以及新输入精确重放。没有 B18、线路或转发矩阵。
- 身份、REALITY 私钥材料、checkpoint/API keys 在续认前后不变；正常新 outbox
  换成新 plan/report，旧授权没有被伪造或重置。
- 活跃 Agent 的锁拒绝；错误 digest、额外/重复字段、过期输入、未批准 choices、
  错材料绑定及符号链接 state 均失败。拒绝后原身份、材料、outbox、keys 摘要相同。
- 安装侧组件验证新 plan ID/revision/node revision 对同 node/choices 的配置与
  材料引用保持一致，换 node 的材料权限域不同。
- 最小 Alpine 仅使用 musl/BusyBox su 和冻结 Agent做 stdin 传输对照，没有启动
  OpenRC或再建完整系统；所有自有进程/namespace/cgroup 均已结束。

可复跑命令见 [机器证据](../../scripts/integration/setuprenew/evidence.json)和本机
`.local/node-setup-renew-handoff.json`（本地交接索引，不是下载入口）。需要正常的
自有 loopback/namespace/cgroup权限；输出必须使用新的 `/tmp/meshstrata-setuprenew-*`
私有目标，不可复用 QA 目录。更广双平台续认、原位升级、B18和公网 T04不在本次
结果中；原 Alpine 真实部署/恢复的已验边界仍按其原报告。
