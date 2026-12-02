# 静态 v5 独立平台验收：两个真实预检断点，未签收

2026-12-01。静态入口已解决 v2 的 Python/OpenSSL 依赖缺口。**v5 仍不能签收：Ubuntu 与 Alpine 都在正式 `preflight` 拒绝原签名安装器创建的正常安装，尚未进入跨版本切换。** 没有把只读验签、旧版安装或旧版转发当成升级成功。

本轮固定 `node-rc4-b16-static-v5`：

- 归档 SHA256：`eda5c588e7b8871aae519c83e99818621e31e6248ba3973d081463fa650f577f`
- 工具 SHA256：`f7cfb09e94ae7b3f6c27eb5a1a1a6b62e86fe9f6decc46e44fc802077d8b2ac1`
- 入口 SHA256：`06d6a66fc712de5e2a3d394e2490300d22d359ca0c5b7dde144309bdc5998050`
- 独立批准公钥文件 SHA256：`f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713`

归档、manifest、签名清单、入口、工具和全部签名文件均实算匹配；宿主独立验证 Ed25519 签名。两套真实隔离系统又分别执行同一原样静态入口，验证完整 RC4/B16 原角色清单与签名。目标机未安装 Python/OpenSSL，也没有绑定宿主解释器。

| 平台 | 实测通过 | 首个真实产品失败 |
| --- | --- | --- |
| Ubuntu 24.04.3 / systemd255.4 | 静态正式验签；错误包/未知安装/未支持角色写入前拒绝；原签名旧 Node 安装、report→明确 apply→初始 ready；当前配置观察；有效/撤销订阅真实转发基线 | 正式 `preflight` 退出1：`UNSAFE_FILE /etc/os-release`。原系统文件为 `../usr/lib/os-release` 符号链接；冻结 v5 用仅接受普通文件的 `plain()` 读取它。未修改该链接来绕过 |
| Alpine3.22.2 / OpenRC0.62.6，无 Python/OpenSSL | 同上；实际服务 UID100、GID101，由原安装器创建 | 正式 `preflight` 退出1：`UNEXPECTED_GROUP_MEMBERSHIP`。原安装器 `adduser -G` 生成 `meshstrata-node:x:101:meshstrata-node`；该用户主组即101，未列入其他组。v5 要求主组成员字段完全为空，因而拒绝正常原安装。未删成员绕过 |

**全局最早产品断点是 Ubuntu 的 os-release 读取。Alpine 的首断点是主组自成员记录，尚未执行到其 os-release 检查。** 早期进度消息对此有过推断错误，实际原始输出及本报告均按上述两个不同断点归档。

Ubuntu 实际旧 Agent UID997，Alpine UID100；两个运行中程序均为 `i04-q1b-offline`、SHA256 `5c63723bab2d9fa8f639786711759314a9a1fe85ecd4a1803fc87dcac05ba6c2`，build time `2026-11-29T15:24:15Z`。受管二进制、包内 Controller、Mihomo、manifest、服务模板、原安装器标记和 state xattr 均与旧签名角色核对一致。控制夹具固定为 RC4 正式 Controller `6c0d9f2a…`。目标 B16 Agent `18e89436…` **没有启动过**。

两平台都通过普通 API 创建路线和两份订阅，先证明将要撤销的配置确实转发成功，再明确删除、等待真实 cleanup confirmed；随后创建另一份有效订阅。有效/撤销订阅实际复用同一入口地址及端口，有效配置连续取得预期响应，旧配置连续被拒绝；完整有效订阅 HTTPS 下载200，旧链接404。未用端口不可达代替有效业务正例，未通过写库建立状态。

原生客户端及服务使用固定 Mihomo SHA256 `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。实际版本输出为 `Mihomo Meta v1.19.33 linux amd64 with go1.26.10 Wed Oct 21 16:39:55 UTC 2026`、`with_gvisor`。完整默认 TUN 配置做原生语法检查；实际流量使用 TUN off、显式本地 HTTP 代理与仅客户端生效的 `test.local→127.0.0.1` hosts 映射，无 DIRECT 后备，不改宿主 DNS/TUN。

预检前业务运行正常。两次真实拒绝前后，各14项受管程序、批准配置、身份、材料和运行密钥摘要完全一致；没有 `.core-upgrade` 事务，也没有升级工作目录。仅正式 `keygen` 在独立0700密钥域生成了恢复密钥，不是升级。未执行成功升级、B18 同版本冷备+空目标恢复检验、新版重启、快照后新撤销、正式 rollback 或故障点 resume/fallback；这些全部明确待验，不引用发布者轻量用例代替。

可复跑的最短命令（正常工具审批、仅本轮自有实例，输出目录须为新的名称）：

```sh
python3 scripts/integration/coreupgrade/manage.py start .local/coreupgrade/run1 alpine-old1
python3 scripts/integration/coreupgrade/reprobe_v5.py .local/coreupgrade/run1 alpine-old1 --output .local/coreupgrade/run1/alpine-v5-repro-next
python3 scripts/integration/coreupgrade/manage.py stop .local/coreupgrade/run1 alpine-old1
```

改用 `ubuntu-v5` 与新输出目录可复现 Ubuntu 断点。脚本固定已审核 v5 交接和签名字节，不依赖未来交接变动；先正常停止 OpenRC 开机自动启动的旧服务，再比较受管摘要，复现发生在健康检查之前的结构性拒绝。原首次预检另有**服务运行且真实业务通过**的证据。最小命令已在 Alpine 实跑，返回 `reproduced_product_blocker`，保留工具原始退出1；这只表示复现成功，不表示升级验收通过。

继续验收需要新的独立签名候选：应能安全读取原发行版标准 os-release 链接，并接受原 Alpine 安装器创建的主组自成员，同时继续拒绝不受支持的成员关系。不能通过改系统文件、删组成员、重装或回放旧快照绕过。收到修复候选后，可复用现有节点/Controller/CA、私有登录与授权资料，再完成正式升级和保留最新撤销的回退。

机器交接：`/root/meshstrata/.local/core-upgrade-platform-observation.json`；固定 v5 副本：`/root/meshstrata/.local/core-upgrade-platform-observation-v5.json`；完整消毒结果：`/root/meshstrata/.local/coreupgrade/run1/v5-acceptance-result.json`。版本/角色与证据来源对应关系在 `evidence_map`，私有 URL、密码、令牌和密钥不在公开报告中。

夹具修正均有失败证据保留：数字回环公布地址导致订阅400，改为第一批真实 UI 已用的普通 `test.local` 公布字段后通过；发布后检查改用当前 preparation observation，不将旧安装计划 stale 当节点失效；服务启动后的 PID 检查加入有界等待；控制夹具密码/端口立即私有保存；最小复现排除 OpenRC 自动启动期间的运行密钥轮换。产品源码未修改。

自有服务、init 和 cgroup 全部停止；6套旧自有模型登记状态摘要保持不变。旧 v2 报告、失败、私有状态及本轮证据保留。收尾根卷约251MiB、`/tmp` 约389MiB可用；没有新增依赖、并行构建、大根复制、宿主服务安装、远端/T04/kernel 操作，没有暂存、提交或推送。
