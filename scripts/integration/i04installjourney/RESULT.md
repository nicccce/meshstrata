# 第二批独立联合验收：通过

2026-11-30，Asia/Shanghai。机器证据：[evidence.json](evidence.json)。实际
私有证据在 `.local/i04installjourney/run1/`。本批通过的是新创建的两台节点、
新安装的两套正式服务、新发布线路、新订阅和新客户端转发；没有把第一批
旧转发或单侧安装检查当成本批通过。

正式 UI Controller 使用交接产物，SHA256
`32ebcf93b89f61c06c341492480fdeb81086d2e522469b25a1ed8329f28274a0`，
实际版本 `i04-b09-installer-hash` / `5017722…+working-tree.d3b9a0d38a1dd108`。
实际 served index SHA256
`6ccc0e0b659a55ae837a9b36b6593f4a4bdbc36408ab9c5626fa9b87752157b4`，
完整 manifest SHA256
`3cffd51b64819fd5a91dc0478b96ea8236a7457ca4f9a22f7f127b192ff45bb1`。
两次浏览器共 64 次 JS/CSS 请求全部200且实际字节匹配交接清单，没有 pageerror。
本验收没有重建或修改产品产物。

冻结签名离线归档 SHA256
`5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8`。
bootstrap、安装器和审核公钥均核对独立批准指纹；正确绝对路径的 verify-only
及两台实际安装返回 package_verified=true。公钥/安装器指纹来自协调认可的
合同，不由未知包或 manifest 自证。控制 CA 公共材料经独立受信的管理 HTTPS
管理员通道导出，测试端重算 DER SHA256 后与页面比较、明确认可，再私下转移；
没有从待验控制端点下载 CA 自证。该审核 key 是本地验收 key，不宣称生产发布
信任。

| 环境 | 本批实际边界 |
| --- | --- |
| Ubuntu 24.04.3 / systemd 255.4 | 新干净根目录；真实 sudo 1.9.15p5-3ubuntu5.24.04.4 由已验签 Ubuntu APT 元数据固定，只有隔离系统安装该前置包 |
| Alpine 3.22.2 / OpenRC 0.62.6 | 新干净根目录；安装前后均无 OpenSSL；不是用安装 OpenSSL 或改写命令掩盖缺 hash 问题 |
| 隔离 | 独立真实 init/PID/mount/cgroup/UTS，共用本轮私有 loopback 网络；共享宿主 Linux 7.0 内核，不是 VM/裸机或公网多机 |

两套节点安装的 Agent/Controller 均为冻结包版本 `i04-q1b-offline` /
`5017722…+working-tree.f871c6a30fe3ab1c`，不是新 UI Controller 的版本。
安装后各二进制 hash 均逐一与冻结包匹配。专用 `meshstrata-node` 用户与真实
systemd/OpenRC 服务状态、healthcheck 和机器回执均有记录。

实际用户路径为：正常登录和 Nodes 侧栏 → 新建 Alpine exit 并认可计划 →
填独立信任和保护字段 → 直接复制页面命令并下载页面输入 → 私下0700/0600
转移 → 在已验包目录执行复制原文、真实 PTY 输入 APPROVE → 原页读取真实
report、明确 Apply、显式 Observe 当前 ready。Ubuntu ingress 同样创建，并
在页面明确选择 Alpine 为允许下一跳。没有在复制后补 `--installer-sha256`、
手编 JSON、先写节点 API、自动换 CAS/Pin 或用 `--approve-local-policy` 替代
本机终端认可。

随后通过正常链接进入线路编辑器，重新读取这两台当前 ready 公共材料，
按 ingress→exit 顺序和完整 Pin 保存/审阅/发布；两台都实际 Applied/Verified。
同一真实 UI 新建默认规则和订阅、读回 confirmed，点击 Copy URL，剪贴板实际
值与响应相同且不留在页面/storage。用实际复制值、不带管理员 cookie，正常
验证 CA 后取得1506字节完整 HTTPS 配置，HTTP200；SHA256 为
`b1b1e105afd7bd21abe3e302014acd1e479aa2be063646ec6dac7625ce079fcf`。

实际固定内核：Mihomo Meta v1.19.33 linux amd64 / go1.26.10，SHA256
`19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。
默认 TUN 完整配置语法检查通过；实际客户端使用 **TUN-off、显式 loopback
HTTP 代理、仅客户端 test.local hosts 映射**。经两台本批新装正式服务返回
受控预期字节。分别正常停止 Ubuntu 和 Alpine 的服务，转发均中断；各自普通
启动后均恢复。没有宣称 OS TUN、真实国内网络、公网/NAT、多架构或完整平台
矩阵通过。

首次断点和定向重试保留：journey1 中 Alpine 完成到当前 ready；Ubuntu
原命令在终端认可后返回 SETUP_UNAVAILABLE。只读差分证明本夹具的 Ubuntu
克隆根 `/` 被 umask 留为0700，导致专用 UID 在 sudo/非sudo 两种情况下连
同一冻结 Agent version 都不能 exec。只将自有克隆根改为正常0755，外层
私有目录仍0700，节点私有数据权限不变；相同只读探针均成功。journey2
恢复本批原 Controller/节点，比较原页面命令和输入 SHA256 后原样重试，
完成 Ubuntu 和整条联合业务链。没有产品改动，journey1 仍为 fail，原失败
数据和诊断保留。未完成消费的输入用于同计划恢复，成功后原件与目标副本
均删除，没有伪造一次顺利的初装。

| 测量项 | 本次自动化实测 |
| --- | --- |
| Alpine 从 Add Node 到首次当前 ready | 60.18秒 |
| Alpine 命令开始至安装/服务健康证明完成 | 49.249秒 |
| Ubuntu 原样命令成功重试至安装/健康证明完成 | 8.848秒 |
| Ubuntu 恢复页面至当前 ready | 12.32秒 |
| 初次浏览器尝试 / 定向续跑浏览器 | 89.35秒 / 33.09秒 |
| Ubuntu 首次 Add Node 跨诊断过程至成功的总时长 | 不能可靠复原，未填造值 |
| UI 成功操作调用 | 初次75次 + 定向续跑51次 =126次 |
| 真实终端 APPROVE | 3次：Alpine成功1次，Ubuntu夹具失败1次、成功重试1次 |

计数按成功的顶层 click/fill/check/selectOption 调用，含明确刷新；不等于
人类最低操作次数。计时排除环境准备、离线传输和工具审批等待，不作人工
效率或 SLA 结论。完整字段与调用对应在机器证据；实际手填包括账户/口令、
每节点名称/控制与公开地址、平台、监听/公开IPv4、端口池/意向、REALITY
目标/SNI、DNS、canary、下一跳选择、控制 origin、独立 key/installer/CA
指纹、可信路径、API/mesh保护及私有输入路径。口令值不公开；没有手填 token、
私钥或计划 JSON。

全部自有产品进程、浏览器、受控服务器和 namespace init 已停止，本轮专属
空 cgroup 已移除；旧 Q1B 根目录/结果保留。日志与公开材料敏感值扫描结果见
机器证据；URL、口令、token、私钥和完整配置不进入公开交付。文件状态保留
用于复核，不把本地收尾冒称为业务 cleanup receipt 或端口释放签收。
源码仅在 `scripts/integration/i04installjourney/`；不修改产品、不暂存/提交/
推送，也未重复无关平台矩阵。
