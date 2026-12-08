# B16 订阅用量：独立真实组合验收入口

本轮实测8阶段通过，范围/版本/失败保留及未验项见 [RESULT.md](RESULT.md)；脱敏机器摘要见 [evidence.json](evidence.json)。以下RUN应使用未占用的新目录，已有运行拒绝覆盖。

范围依据：`documents/Meshstrata_剩余开发流程_v1.0.md` 的2026-12-08计划、产品设计§2.8，以及 `.local/b16-usage-scope.md` / `.local/b16-usage-api.md`。先前合成订阅映射只作为锁定内核的入口标签证据，不计作本轮 Controller/Agent/UI 通过。

## 续跑和门槛

```sh
# 只读检查；任一方未明确 ready 时退出3，不创建实例或运行目录。
python3 -B scripts/integration/b16usage/run.py --run .local/b16usage/run4 --preflight

# 两方 ready 且容量满足后执行；已有目录拒绝覆盖。
python3 -B scripts/integration/b16usage/run.py --run .local/b16usage/run4
```

固定消费 `.local/b16-usage-backend-ready.json`、`.local/b16-usage-ui-ready.json`；要求明确 ready、Controller/Agent 路径与摘要，以及前端 dist/index/完整文件清单摘要。`implementation_in_progress`、`built_runtime_check_pending` 等状态不启动实测。独立重算全部产物文件，再核对实际角色 `/proc/PID/exe`、受管 Mihomo peer/PID/start/exe、浏览器实际 HTTPS index及资源字节。固定 Mihomo 为v1.19.33，SHA256 `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。

需要正常工具授权的独占cgroup、私有netns及自有Agent子进程strace。只使用新建的自有小型状态和只读角色/内核字节，不重编、不安装服务、不复制大型基线、不写Git、不派会话。私有数据在 `/tmp/meshstrata-b16usage-*`，运行索引为 `.local/b16usage/RUN`；收尾仅针对对应cgroup及进程。根卷至少32 MiB、现有/tmp至少96 MiB后才启动；保留旧运行和已有用户/测试数据。

## 一套两节点的真实场景

通过既有普通CLI和正常API建立两个真实受管SS2022/TCP节点、当前观察和正式发布线路：

- A、B 共用双节点线路 R，实际 entry、listener、identity/generation 独立。
- A另有一条从第二节点进入的合法线路 D。第二节点同时是R内部/出口和D入口，借此检查内部连接不被重复归给A的D入口，并用同套实例形成真正partial。
- 普通API创建与confirmed回执、匿名HTTPS完整订阅下载，均为真实Controller对象。只读审计实际数据库`subscription_entries → listeners → entry_identities`，结合公开详情的完整route pin建立预期；不写库，不注入身份或用合成映射代替它。
- 锁定原生客户端使用下载的真实proxy/auth，显式选择R，运行于本轮私有loopback：客户端TUN关闭、test.local仅在自己的Mihomo hosts映射到loopback，MATCH规则选择真实R proxy。原始完整配置另保存并做语法检查。Agent受管配置/绑定不改写。这不是OS TUN或正常DNS验收。
- 受控TCP echo会话传输A上下行各65,536 B、B各32,768 B并保持，目标不会因短空闲超时提前关闭。关闭会话不通过删除订阅或篡改内核快照实现。

| 阶段 | 实际业务操作 | 页面预期 |
| --- | --- | --- |
| 初始真零 | 尚未打开业务会话 | A两条入口完整0，历史null |
| A/B同时活跃 | 两个真实独立会话 | A仅R为1/65536/65536，D为0；B为1/32768/32768 |
| A关闭 | 只关闭A会话 | A完整0；B保持原活跃读数 |
| 全部关闭 | 关闭B会话 | B完整0；没有虚构历史累计0 |
| 部分覆盖 | 停止R入口Agent的真实控制连接 | A的R不可用、D仍有效0，totals=null |
| 全部入口离线 | B只使用已离线入口 | B unavailable/coverage none、所有缺失计数和totals为null |

每一行结果都由正常HTTPS登录 → Subscriptions侧栏 → 当前订阅详情 → **点击一次Query Usage**取得。每次只发一次契约POST，不轮询、不重试；逐条核对entry/identity/generation/node/route、真实数值、采样时间/覆盖以及页面展示。历史上传/下载/累计建立连接数始终null。8次必要查询分属上述阶段，不把整个生命周期只算作一次请求。

## 空闲与数据来源证据

每次点击前后各观察3.5秒，页面无Usage请求。Agent运行时观察只保留它发送`GET /connections`的时间和节点：请求原始跟踪行（可能含本地API认证材料）读取后立即丢弃，不写日志/结果。匹配Agent线程TGID，排除被跟踪子内核自身写入。每次查询每个在线ENTRY节点恰读一次；B只查询R入口，不读取共同出口；A按节点合并查询。空闲窗口所有Agent均没有该读取。

在浏览器启动和空闲窗口之前，QA另经已验证的owned Unix peer读取一次精简原生参考，只有listener聚合及字节数，不保存逐连接UUID、地址或原始metadata。此参考请求来自QA，不冒称产品请求，也不放在无采样窗口内。每阶段必须先满足受控业务参考，再比较真实API与UI结果。

只测当前活跃快照。关闭后值下降合法；不推造历史、月度、创建以来累计，亦不复跑四协议/UDP、续认/撤销/重启/B18或多平台矩阵。若遇到环境/夹具问题，保留第一窗口并定点修正；若产品断点，停在第一实际操作，保留角色/页面字节、预期、实测和最短续验条件。待验状态不写成失败或通过。
