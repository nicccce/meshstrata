# 第三批独立发布增量：本地通过，外部 T04 待验

2026-11-30，Asia/Shanghai。可签收本轮本地增量；不能据此签收完整跨主机发布。
本轮未发现产品断点，两次未通过均为有证据的夹具断言问题，失败原件保留。
机器证据见 [evidence.json](evidence.json)，复跑方式见 [README.md](README.md)。
私有运行证据：`/root/meshstrata/.local/i04release/run1/`，外层0700。

实际启动的 Controller SHA256 为
`6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016`。
直接校验运行进程 `/proc/PID/exe`，在普通重启后再次校验；真实 HTTPS 返回的
index SHA256 为 `da236a5f4d1f0b210649e83f3a0c93d0968a9400f2c2f22e55d318d18ba23779`，
frontend manifest SHA256 为
`654ba4fae93120c0c984ceae0df940b4b6196de391c8a391fa99c5f7ba3919a8`。
三次浏览器共91次 JS/CSS 响应全部200，实际字节匹配该候选清单，pageerror=0。
没有重建产品或运行旧静态页面。

版本记录有一处必须并列保留的差异：上轮 `i04installjourney/RESULT.md` 和本次委派
把整链记为 `32ebcf93…` / index `6ccc0e0b…`；但本轮只读核对保存的上轮
`journey1/result.json`、`journey2/result.json` 时，两者均记录 `6c0d9f2a…` /
index `da236a5f…`，其浏览器原始记录实际加载了最终候选的
`LiveNodeSetupPage-Dzu9igjH.js`，SHA256 `fed43545…`，也出现在保存的 browser-input
清单中。上轮文字与原始证据不一致，不能把两者混成同一版本结论。本轮不修改旧文件，
在 evidence 中记录旧 raw 文件 hash、实际字段与冲突。本轮版本由新运行句柄和真实
served 字节独立绑定。旧整链仅复用其安装行为/冻结服务证明，和本轮差分明确分开；
原始本轮 result 中 `prior_chain_controller_sha256` 是委派预期值，不是重新测得的旧版本。

实际版本为 UI Controller `i04-b09-installer-hash` /
`5017722…+working-tree.d3b9a0d38a1dd108`，build_time `2026-11-30T04:22:24Z`。
冻结安装 Agent 为 `i04-q1b-offline` /
`5017722…+working-tree.f871c6a30fe3ab1c`，build_time `2026-11-29T15:24:15Z`。
冻结归档 SHA256 `5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8`，
本轮复核独立批准审核公钥指纹、Ed25519 签名、全部签名载荷、源码归档成员及逐文件
hash。公钥是此前合同独立认可的本地验收 key，不宣称生产发布信任。

两套环境从上轮已停止的自有正式安装生成恢复副本，保留专用 UID 与原权限，
产品数据 inode 独立。Ubuntu 24.04.3/systemd255.4 和 Alpine3.22.2/OpenRC0.62.6
各自真实启动 init，Alpine 仍无 OpenSSL。PID/mount/cgroup/UTS 隔离，共用本轮
私有 loopback 网络及宿主内核。原 CA/密钥/配置按普通恢复使用；管理页面用此前
显式配置的本地受信 ECDSA 证书，下载正常验证 CA。没有重新安装服务、修改产品、
改写业务数据库或操作历史远程机器。

| 本轮动作 | 实测与证据对应 |
| --- | --- |
| 正常登录、Nodes 侧栏新建差分节点 | journey2 浏览器；Ubuntu、Alpine 平台各一次 |
| 暂时非法端口范围再改合法 | first=24004/last=24003 时标题、hash、字段保留；改回24000/24003 后可明确认可、生成当前计划；无 pageerror |
| 信任认可、复制命令、下载输入 | 实际 Clipboard 与命令框一致，含精确独立 installer hash；Ubuntu 保留 sudo，Alpine 无需 OpenSSL；输入与真实计划/token 一致，保持私有 |
| 冻结包兼容差分 | 两份未修改输入均由验签冻结源码中的真实 readInput/setupInput/DecodeSetupJSON/Plan.Valid 接受；Go overlay 不修改产品源码；实际冻结 installer verify-only 接受页面参数并验证签名包 |
| 两条有效订阅 A/B | 真实侧栏创建、确认并显式 Copy URL；有效期均两小时，同一已发布线路、不同 identity/入口端口；只读审计确认共享同一内部 link |
| 实际完整 HTTPS 与原生转发 | journey2 用真实复制值、无管理员 cookie、正常验证 CA，分别取得完整配置，固定 Mihomo 两次阳性；未引用第一批转发作本轮结果 |
| 撤销 A，保留 B | journey2 真实 UI 删除 A；journey3 恢复同一对象当前状态，A 下载404、三次新连接拒绝，B 再下载200且三次正常响应；共享 link 仍 active/绑定，A cleanup confirmed 且其入口释放 |
| 撤销 B | journey3 真实 UI 删除；两者下载404、实际配置新连接均拒绝；入口回执 confirmed，入口端口释放；出版引用仍保留共享 link |
| 最后引用撤销 | 正常 Routes 侧栏检查实际引用后明确归档线路；HTTP 受理仍是 pending，随后 worker 的真实内部 cleanup 任务 succeeded、Applied=1、cleanup=confirmed、无 error，并释放内部 link |
| 释放与正常重启 | 所有出版/entry 引用 released；4条 reservation 记录均 released（含旧到期入口记录），对应3个唯一 TCP 绑定点均可重绑；普通重启同一候选 Controller、Ubuntu/Alpine 正式服务，下载/转发仍拒绝、route head 不恢复、端口不复活 |

安装器 verify-only 为参数/包验证，明确不消费 stdin、不安装服务；为在验收 runner 上
验证，将该验证进程的 trust-key 路径映射到已独立批准公钥，原页面命令和输入字节未改。
冻结签名源码的受限输入门另消费了页面原下载输入。完整原样命令、真实 PTY APPROVE、
真实 report→UI apply→observe ready 的安装证明仍属于已接受的第二批；本轮没有伪称
重新执行整套安装。

固定 Mihomo 为 Meta v1.19.33 linux amd64 / go1.26.10，SHA256
`19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。
实际模式为 TUN-off、独立显式 loopback HTTP mixed-port、仅客户端 test.local hosts
映射，受控目标预期字节为 `meshstrata-i03c-controlled-loopback`。完整默认 TUN 配置
通过原内核语法验证；没有宣称 OS TUN、正常 DNS、公网/NAT 已验。

首次两处断点均保留，未将 fail 文件改成 pass。journey1 在复制命令格式断言停止：
夹具只接受未引用的参数名，实际 UI 合法地对每个 shell 参数加单引号；已按实际源码
和 shell 解析确认精确 hash 参数后修正。journey2 在 A 已取得真实清理回执后，普通
bind 断言失败。后续增加同时保存 TCP 状态、无 reuse/有 SO_REUSEADDR 两种重绑，
在 B 实际撤销时复现：14991 为 state06（TIME_WAIT）、无0A（LISTEN），不带 reuse
不能绑、正常 SO_REUSEADDR 可绑。该选项不允许覆盖现存独占监听，不使用 SO_REUSEPORT。
journey3 复用 journey2 已通过的真实页面创建/复制/双阳性与原 A 删除，从当前状态
继续 B 存活、删除、最后引用及重启，没有重建身份或用 API 写入绕过 UI。

| 自动化测量 | 本轮记录 |
| --- | --- |
| journey1 夹具命令断言失败 | harness33.958秒 / 浏览器18.82秒 / 成功操作调用38 |
| journey2 完成页面差分、双阳性及真实 A 删除后停在 bind | harness111.878秒 / 浏览器97.90秒 / 成功操作调用130 |
| journey3 从原对象续跑到释放/普通重启通过 | harness109.257秒 / 浏览器98.44秒 / 成功操作调用14 |
| 全部实际尝试的成功操作调用 | 182：fill97、click68、selectOption3、check14 |
| 含准备、审批和两次恢复间隔的首次全程墙钟 | 未可靠测量；不从上述分段拼造 SLA |

计数为成功的顶层 Playwright 操作调用，含明确刷新与失败尝试前的操作，不等于最少
人工点击次数。实际填入字段仍是账户/口令、节点名/控制和公开地址、平台、监听/公开
IP、端口池/意向、REALITY 目标/SNI、DNS/canary、独立信任指纹/路径与保护端点、私有
输入路径、订阅名/到期时间/规则和解析器；未人工填 token、私钥或计划 JSON。公开
结果不包含口令、下载能力 URL 或完整配置。

全部自有浏览器、Controller、内核和目标服务器已停，两套正式服务正常停止、自有
init 终止、专属空 cgroup 删除。postcheck 验证旧源产品字节未改变、自有根进程与
cgroup 均不存在，27份私有日志按102种敏感值变体扫描无命中。私有失败/通过证据保留。
收尾结果没有被当作业务释放证明；业务回执和可重绑检查在收尾前完成。

跨主机 T04 按用户明确答复“目前没有，先交付本地发布增量与外部待验条件”记为未验，
不记失败或通过，没有沿用历史地址授权。最小续验需要：

1. 本轮明确授权的两个独立内核目标或现成 VM，分别 Ubuntu/systemd、Alpine/OpenRC；提供目标身份、连接方式与可信 SSH host key/控制台。
2. 允许的私有目录、服务/账号操作、端口池及正常停止/删除权限；可恢复快照和内存/磁盘/时钟条件。
3. 正常 DNS 名称、记录/解析器控制范围，双方可达的管理 HTTPS、control、数值 canary 与业务 TCP 端口；受控目标预期响应。
4. 同一候选/冻结包及独立 key/CA 信任来源；公网/NAT、客户端 OS TUN 若属于门槛，应单独明确范围和授权。

本轮补齐普通共享线路独立撤销、最后引用真实回收和正常重启的本地门槛。历史
T03-R06 Unix peer 断言事件，以及持续出口故障后已 Applied 原意向的恢复，没有在本轮
重新注入，不能用本轮普通路径关闭它们。如果仍属于发布门禁，应由协调结合原门禁证据
单独处置。本轮本地增量足以签收，完整独立主机/DNS/TUN 和仍适用的历史故障门禁不足以
无条件签收；没有新产品失败需要移交修复。源码仅在本独占目录，无暂存、提交或 push。
