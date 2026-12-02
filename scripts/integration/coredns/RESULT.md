# 固定 B16 候选：本地正常 DNS 增量验收

结果：支持范围内通过。代理域名 bootstrap、出口业务 DNS、受控 HTTPS、客户端 DoH 及失败行为、默认业务 UDP 拒绝均有实际内核证据。**域名形式 DoH 上游在正式订阅输入校验阶段返回 HTTP 400；该引导子项未通过，不能据此签收完整的域名 DoH bootstrap 能力。**

本轮仅本地受控网络。未访问外部目标，未验证外部 T04、跨物理主机、所有协议或所有客户端平台；未重复安装、升级与控制恢复矩阵。

## 候选与执行方式

固定归档为 `meshstrata-b16-local-rc1`，SHA256 `48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e`。独立固定公钥、校验器与归档校验通过，角色字节分别为：

| 角色 | SHA256 |
| --- | --- |
| Controller | `50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa` |
| Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| Mihomo | `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa` |
| 信任公钥 | `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678` |
| 校验器 | `01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2` |

实际版本命令记录为 Controller/Agent `i04-b16-local-rc1`，commit `5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.4a4dd021056dc202`，build `2026-11-30T14:32:27Z`；Mihomo `v1.19.33 linux amd64`，Go `1.26.10`，`with_gvisor`。本轮证据是签名角色文件 hash、实际版本输出及启动路径；未把进程退出后的空 `/proc` 观察当成运行中执行文件证明。

使用普通 Controller/两台 Agent、双跳 VLESS/REALITY/Vision 路线；通过正式 API 发布并创建订阅、取得可复制的 HTTPS 入口、匿名下载完整配置，HTTP 200。本增量未新增浏览器 UI 操作；此前 UI 证明独立保留。完整配置 SHA256 为 `4b437e1955946cde69cbb6f02bbfc30cd52475d6fd647dc3322e6ece7652f2e7`，从下载到最终测试字节不变。

实际 Mihomo 使用原始生成的默认 TUN：`stack=mixed`、`auto-route=true`、`auto-detect-interface=true`、DNS hijack `any:53,tcp://any:53`。没有改写用户配置、hosts 映射或静态 IP 替换测试域名。应用先向 DNS 查询，再使用其返回的地址建立连接，保留原域名 SNI/Host，并验证测试 CA 和主机名。

## 隔离与解析来源

自有 server/client 网络、PID 与 mount namespace 由私有 veth 连接，无宿主网络接口连接；server 默认路由为 unreachable。受控解析器不递归到外部。client 为 `10.86.10.10`，入口/出口 Agent 地址为 `.20/.30`；bootstrap 为 `.53`，业务 DoH 为 `.55:443`，出口/入口 Target DNS 为 `.56/.57:53`，HTTPS 目标为 `.80:443`。所有地址属于 `10.86.10.0/24`。

测试使用独立生成的短期 CA，叶证书 SAN 与访问目标匹配。仅通过客户端进程 `SSL_CERT_FILE` 提供信任，不修改宿主信任库。唯一域名标记为 `4074156943`，记录查询类型、解析器、来源、返回码及目标到达事件。

| 实际操作 | 观察与判定 |
| --- | --- |
| 加载完整配置，连接 `proxy-4074156943.proxy.core.test` | `.53` 收到来自客户端的唯一 UDP 查询，返回真实入口地址。配置的 default-nameserver 与 proxy-server-nameserver 使用同一解析器，不能进一步声称区分这两个字段。 |
| 请求 `ok2-4074156943.business.core.test` HTTPS | 原生内核向应用返回 fake-IP `198.18.0.4`；出口 Target DNS `.56` 收到 A/AAAA 两次查询，入口 DNS、bootstrap 和客户端 DoH 对此域名均为零。取得受控预期响应，TLS 信任及主机名验证通过。 |
| 查询 `txt2-4074156943.business.core.test` TXT | 原生 DNS 通过配置的 `https://10.86.10.55/dns-query#All-Proxies` 取得受控 TXT；DoH 端来源为出口侧地址，区别于客户端 `.10`，bootstrap 无同名查询。 |

因此，默认 fake-IP 的业务 HTTPS 流量由出口节点解析真实目标域名；不能将该 A 流程描述为客户端 DoH 解析。TXT 用例单独证明客户端配置的加密 DNS 实际工作。DoH 上游使用数值地址，不需要解析上游主机名。

## 失败与恢复

| 确定边界 | 实际结果 |
| --- | --- |
| 出口 DNS 对唯一业务域名返回 SERVFAIL | 应用 A 查询仍可得到 fake-IP，但随后 HTTPS 失败，错误类型 `SSLEOFError`，目标未到达；bootstrap 未收到同名回落查询。另一个唯一域名随后成功，路线仍可用。 |
| DoH 对唯一 TXT 名返回 SERVFAIL | 客户端得到 DNS rcode 2、无答案，未观察到明文 bootstrap 回落。 |
| 同一 DoH 端点切换为不受信任 CA 签发的证书 | 两次 TLS 握手失败、客户端 DNS rcode 2，未观察到明文回落；恢复可信证书后，新的 TXT 和 HTTPS 查询成功，完整配置未改变。未声称原生 info 日志输出了某一固定 x509 错误文本。 |
| 默认业务 UDP 向已验证可达业务域名的 9000 端口发包 | 应用约 4 秒无响应；原生日志明确匹配 UDP/REJECT/9000，目标 UDP 接收数为零。可归因为客户端默认策略拒绝，不据此声称 UDP 传输协议能力通过。 |

完成的 DNS 续验用例耗时约 16.346 秒（含自有进程启动和收尾），不是整个任务的首次成功时长。

## 第一个不支持的产品步骤与最小复验条件

正式 `POST /api/v1/subscriptions` 的有效双跳路线及 TUN 订阅输入中，将 `preferences.dns.business` 设置为 `['https://doh-<唯一标记>.resolver.core.test/dns-query']`。实际 HTTP 400，`INVALID_ARGUMENT`，字段 `/preferences/dns/business`。未生成该配置，也未运行域名 DoH bootstrap 阶段；不能将此前数值 DoH 成功替代此项。

对应原始输入和消毒结果保存在私有 `journey2` 证据；`journey.py` 的 `formal_subscription_dns_host_boundary` 阶段可复跑。最小依赖是同一固定候选、正常已发布路线、客户端 profile、已认证管理员会话。问题发生于输入校验，不依赖外部 DNS 或远端机器。当前支持的数值 IPv4 HTTPS DoH 输入已完成后续实测。

## 证据与夹具修正

- 机器结论：`/root/meshstrata/.local/coredns/run1/acceptance-result.json`。
- 公开调度摘要：`/root/meshstrata/.local/core-dns-observation.json`。
- 私有前缀：`/tmp/meshstrata-coredns-f8qpa8pk/journey2/result.json`，包含实际发布、下载、域名 DoH 输入拒绝及最初证书夹具失败。
- 完成的实际内核测试：`/tmp/meshstrata-coredns-f8qpa8pk/dnsresume1/result.json`；同目录的 `resolver-observations.jsonl`、应用结果与 `native.log` 对应解析来源、故障和 UDP 策略。
- 宿主与收尾：`/root/meshstrata/.local/coredns/run1/host-and-teardown-proof.json`。

首轮夹具错误为节点 setup 的 advertisement 字段误用域名；按已有正常产品路径使用数值 setup 地址、路线的公开域名字段后继续，客户端仍使用域名。第二处夹具错误为测试证书缺少严格验证所需的 SKI/AKI；修正自有 CA/叶证书扩展后，复用相同 Controller 状态、Agent 身份、路线及原完整配置完成续验。两次原失败记录保留，未归因于产品。

可用新私有目录运行 `prepare.py`，再依次 `manage.py start ... server`、`start ... client`、`wire ...`、`probe ...`；通过 `environment.command(run,'server',...)` 进入自有环境调用 `journey.py <run> --name <新名称>`。原实例现已停止，不能将直接重跑续验脚本所缺的运行环境当产品故障。需要 namespace/cgroup/TUN 能力时走正常工具审批。

## 收尾

全部自有产品进程、夹具、PID namespace 及 cgroup 已停止/移除；私有小型状态和旧证据保留。宿主 `/etc/resolv.conf`、`/etc/hosts`、网卡列表与路由前后相同。默认 sandbox 隐藏 `/dev/net/tun`，提权视图中的宿主字符设备早于本轮存在；没有创建或删除该宿主设备。客户端只在自有 `/dev` tmpfs 中建立 TUN 设备。

既有八份升级恢复归档 hash 不变。24 份相关日志的 16 个非空已知秘密模式扫描无命中。最终记录根分区剩余约 209.6 MiB、`/tmp` 可用约 341.0 MiB；没有复制大根目录、删除旧证据或用户数据。此结果可签收上述本地支持范围，域名形式 DoH 引导及外部 T04 仍须按明确条件另验。
