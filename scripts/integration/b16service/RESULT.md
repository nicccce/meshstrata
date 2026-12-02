# B16 正式服务独立验收：本地通过

2026-11-30，Asia/Shanghai。**本轮 B16 候选可在本次已验本地范围内替代 RC4，作为
新的本地推荐包。** 同指纹的组合恢复冒烟由包负责人另行通过；本会话补齐真实
Ubuntu/systemd 与无 OpenSSL 的 Alpine/OpenRC 服务运行门槛。RC4 及其原证据保留，
本结论不授权原地升级或扩大为跨主机/生产发布签收。没有新产品阻塞。

机器结果：[evidence.json](evidence.json)。夹具与复跑条件：[README.md](README.md)。
交接摘要为 `/root/meshstrata/.local/b16-service-acceptance.json`；全部原始失败、通过、
身份与状态保留在 `/root/meshstrata/.local/b16service/run1/`，外层0700。

本次唯一待验包为 `meshstrata-b16-local-rc1`，传输归档 SHA256
`48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e`，
RC.json SHA256 `9058f8cc8fe327024ce89a2feab8818e516de2e7b0b1bb527834f2e83b89697f`。
独立交接公钥文件指纹为
`9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`，
校验器 `01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2`。
先核对这些独立输入，再使用普通入口验签全部外层/内层载荷和角色映射，未由未知包
自带 key 建立自身信任。该 key 为本地审核信任，不是生产签名授权。

| 实际角色/模板 | SHA256 |
| --- | --- |
| Controller | `50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa` |
| Agent | `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87` |
| Installer | `dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad` |
| Recovery | `e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21` |
| systemd unit | `d05c4df75e260538e321e5ae3dfec28fc64526e40d6ca3c21eb62f6dae92631c` |
| OpenRC script | `a72dcfe21c993042f9f40232dd5f35896b2f4c14d766b83099833114a4226111` |

Controller 和 Agent 实际版本均为 `i04-b16-local-rc1` /
`5017722…+working-tree.4a4dd021056dc202`，build_time `2026-11-30T14:32:27Z`。
源码摘要 `4a4dd021056dc202efa40b1c01c79fb65e67e0a51219fa0bcf55a7c4186fe477`。
实际 `/proc/PID/exe` 与上述角色逐一匹配，安装后及恢复后的模板也按实际字节核对。
锁定 Mihomo 字节仍为 `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。

两个自有干净根由已停止的 Q1B/第二批用户空间复制，独立 inode，省略旧产品、账号、
APT列表和缓存，原目录不修改。实际为 Ubuntu24.04.3/systemd255.4 和
Alpine3.22.2/OpenRC0.62.6，Alpine 始终无 OpenSSL。两套真实 init 独立 PID/mount/
cgroup/UTS/IPC，共用本轮私有 loopback 网络和宿主内核；不是 VM/独立主机。
整个签名候选只读挂载，通过普通离线 installer 完成真实专用用户/配置/服务安装。
受限输入使用0700/0600文件，token 不在 argv/env；本轮由操作者明确认可受控计划，
使用支持的 `--approve-local-policy`，未重验 UI/PTY 安装旅程。

Controller 使用同候选指定角色的普通生产 CLI，实际 HTTPS、管理登录和 mTLS 控制；
没有新增 Controller 自动 unit。Agent 确实由安装后的 systemd/OpenRC 监督运行，
专用 `meshstrata-node` UID、Active/running 状态和实际进程指纹都有记录。两种平台
均完成真实 report → 显式 apply → current ready，并在故障后通过普通 Observe 恢复
当前 ready。满足本次正常节点控制冒烟；未额外重跑发布转发或四协议矩阵。

| 检查 | Ubuntu/systemd | Alpine/OpenRC |
| --- | --- | --- |
| 原缺省额度、正常 info 文件流 | ready，私有文件和目录权限通过；5MiB/4份/20MiB/7天生产默认沿用 | 同左 |
| 受限256B/3份/合计768B，真实服务重启负载 | 最后 `[217,220,219]`，合计656B，旧文件被替换 | 最后 `[220,220,218]`，合计658B，旧文件被替换 |
| 应用 stdout/stderr 副本 | 实际 fd1/fd2 均为字符设备1:3（/dev/null），unit明确null，无drop-in | 实际 fd1/fd2 同为 /dev/null，实际模板匹配、OpenSSL 不存在 |
| 一秒空闲期限 | 真实墙钟、无日志请求下自动清空，服务健康 | 同左 |
| 真实日志卷 ENOSPC | health仍可读，`LOG_NO_SPACE`/dropped2；释放空间后**同Agent PID** ready，dropped仍2 | 同左 |
| 真实日志卷只读 EROFS | health为 `LOG_IO_UNAVAILABLE`；恢复父卷rw后普通重启服务，ready，新的进程丢弃计数0 | health同样degraded；恢复共享卷rw并生成生产记录后**同PID** ready，dropped仍2 |
| 故障后的普通控制 | 原身份/配置下 authenticated control online、显式观察current ready | 同左 |

ENOSPC 是各自 **64KiB tmpfs** 的真实文件系统现象：预置4096B、明确标记为夹具的
合法 JSON 种子，再写61440B有上限 filler，实际可用块为0；种子不是产品生成记录。
服务的数据库、密钥和其他状态卷保持可写。删除 filler 后，原 Agent 生产日志实际
增长到4511B并恢复 ready。未灌满宿主磁盘、未使用 ENOSPC 返回值注入或修改进程外的
磁盘策略。测试前后宿主剩余空间约497MiB，最后一段从521150464B到521039872B。

同PID恢复所需的生产 WARN 通过一个明确的自有资源故障触发：暂时将已安装 Mihomo
权限设为000，发送普通 Controller Observe，实际文件访问 EACCES 使 Agent 生成受控
生产 WARN；finally 恢复原权限并复核字节不变，再发送正常 Observe 取得 current ready。
没有伪造 logger 端点、错误返回或把此期间的观察失败当业务成功。

只读挂载有平台区别，最终证据保存了实际 mountinfo 与健康值：systemd 服务启动时
创建私有 mount namespace，父卷恢复rw后它仍保留两个同设备的ro挂载，健康仍为
`LOG_IO_UNAVAILABLE`；普通重启后新 PID 的对应挂载均为rw且健康ready。OpenRC 与其
init共享该 mount namespace，恢复父卷即可同PID写入。这是本次实测的恢复条件，
不能把父 namespace 的 remount 单独当作 systemd 服务已恢复可写的证明。

Controller 另外用40个真实无效 TLS 连接触发正式 HTTP 错误 logger，在512B/3份/
总1536B配置下得到 `[484,485,194]`、合计1163B，健康仍 ready；其进程 stdout/stderr
捕获文件均0B。所有实际日志逐行 JSON、目录0700、文件0600及无硬链接检查通过。
平台自己的生命周期消息未被误算成应用日志副本；没有改宿主 journald 策略。

完整默认40MiB重放/20MiB预算、七天与回退边界、并发、部分 ENOSPC 注入、真实
RLIMIT_FSIZE，以及受管锁定 Mihomo silent/fd 去向，复用 B16 已有单元和运行证据。
已将相关生产与测试源码 hash 与本次签名包 source-files.json 对齐，全部相符；未被
包收录的独立文档和重放夹具另列，不当作不相干的产品差异。本轮一秒期限是实时时钟；
七天/回退仍明确是已有 writer 测试时钟证明，没有改宿主时间。当前服务控制冒烟没有
宣称再次实跑有业务负载的 Mihomo、OS TUN、正常 DNS、公网/NAT 或跨主机 T04。

失败和前缀对应关系保留如下，原 fail 未改写：

| 尝试 | 结果/时长 | 后续处置 |
| --- | --- | --- |
| test1 | fail，69.227秒；Ubuntu安装/health成功后夹具等待进程超时 | 外部/proc/exe含根前缀，修正夹具匹配；小型配置/身份/模板保留，删除的仅是与签名包相同且可重建的二进制副本 |
| test2 | fail，29.050秒；两种正式安装/report/apply/current ready已通过，快速重启循环遭systemctl拒绝 | 配置和二进制复核正常；结合模板5次/60秒与紧循环，推断启动频率限额。原manager stderr未保存，不能补造其确切原错误码；后续按15.2秒间隔正常重启通过，未改unit或复位安全计数 |
| test3 | fail，194.343秒；Ubuntu默认/受限轮转、一秒清理、真实ENOSPC同PID恢复均通过 | 只读测试仅恢复父namespace后要求同PIDready超时；保留成功前缀与断点 |
| test4 | fail，32.482秒；实验性直接恢复服务namespace后，对所有同路径挂载rw的断言停止 | 原件保留；最终改用并证明正常systemd重启恢复路径 |
| test5 | pass，67.567秒 | 复用test2安装和test3 Ubuntu前缀，完成Ubuntu只读恢复、Alpine全部日志行为和Controller轮转 |

上述为各段自动化 harness 墙钟，含刻意的 systemd 节奏等待，不拼成连续成功的一次
首次安装时长，也不是用户安装 SLA。每段与同一归档/角色绑定，续验没有重建节点、
重签产物、写库、换CAS或把历史 RC4 行为记成本次新服务通过。

所有自有 Controller、Agent、服务、目标/种子服务器已停止；日志卷恢复并卸载，
namespace init终止，专属空cgroup移除。最终只读核对自有根进程与cgroup均不存在，
各次运行敏感值扫描及最终20份私有日志/30种已知秘密变体补充扫描均无命中。
RC4 归档 `d7c93de8…`、其入口、校验器和RC.json仍匹配原REVIEW-PINS，未覆盖或重签。

本轮没有产品改动、暂存、提交、push，未操作历史远端目标。推荐替换指的是这份固定
B16包作为**本地新候选**的推荐位置，原地升级仍不受支持；既有跨主机/T04和其他未验
平台边界保持原样。相关自有证据和复跑条件足以交给协调签收本地服务增量。
