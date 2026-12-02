# 第一批独立验收：通过

2026-11-29，Asia/Shanghai。实际成功运行在
`.local/i04journey/resume2/result.json`，机器可读汇总为
[final-evidence.json](final-evidence.json)。本结果明确复用 run5 已真实通过的
UI 前缀，再完成修复后的侧栏、订阅和原生客户端闭环；run5 的总体失败结果
保持原样，没有将旧失败改为通过。

本次使用交接指定 Controller，SHA256 为
`dd502fdddf41525da5c426cc0bff5d99db781c43cf31ca0e48469d22ca8c7319`，
实际版本 `i04-nav-namespace` / `5017722…+working-tree`，build_time 为 unknown。
没有重构建 Controller 或 Agent。后端源码指纹、完整前端清单和二进制 hash
均与交接匹配；原新两轮的完整前端清单也完全相同。实际 served index 为
`a283e84fd796f4d5d4e85b9d333462a0c3d2e57f2541e3ed6dacfa14f7bacee3`。
浏览器 38 次 JS/CSS 请求全部返回 200，实际字节匹配公告清单。

| 用户路径 | 通过证据 |
| --- | --- |
| 选择两台当前 ready 节点、明确 ingress→exit 顺序及 test.local 目的地主机名 | 复用 run5 正式 UI 公共材料及完整 Pin 读取/确认 |
| 创建 Node Default、保存审阅并发布线路 | 复用 run5 正式 UI 操作，两台节点实际 Applied/Verified，published Pin 已读回 |
| 普通恢复并核对线路 | 本轮 Controller/Agent 正常重启，身份和转发 checkpoint 复用；真实 UI 再次读取同一 published Pin |
| 发布后进入订阅 | 本轮通过可见线路链接进入编辑页，再点击正常侧栏；hash 从线路 edit 页变为 `#/client-config/subscriptions`，显示 Subscriptions 标题 |
| 新建规则与订阅 | 本轮 UI 明确确认新默认规则、选中实际 published Pin、填写 DNS 与到期时间，创建订阅并读回 confirmed |
| 复制与下载 | 本轮点击 Copy URL，系统剪贴板实际值与响应相等；页面及 storage 不保留。以该值匿名 HTTPS 下载完整订阅，不携带管理员 cookie，正常验证 CA |
| 原生配置加载与转发 | 锁定 Mihomo 检查原默认 TUN 配置语法，再以测试模式实际经两台 Agent 返回受控预期字节 |
| 双节点必要性 | 分别停止 ingress、exit 的普通运行时，转发均中断；各自普通重启后受控响应均恢复 |

侧栏交接没有以直达 URL、刷新或 API 写入绕过。业务操作由正式页面按钮、
表单或链接触发；安装夹具、进程恢复和下载/原生客户端验证按原授权执行。
页面没有 pageerror；没有模块加载或路由失败类 console 事件。初始匿名
session 恢复的认证失败资源日志没有被冒称成“全部 console 零错误”。

完整订阅匿名下载 HTTP 200，共 1506 字节，SHA256
`1a40074c5ab5b8638b2e89b5082fb95b4c44499b4abded84f6cf74c0224e70d0`。
下载配置保留 `tun.enable=true`，已通过固定内核语法检查。实际转发测试为
**TUN-off、显式 loopback HTTP 代理、仅客户端 hosts 映射
test.local=127.0.0.1**。内核实际版本：
`Mihomo Meta v1.19.33 linux amd64 with go1.26.10 Wed Oct 21 16:39:55 UTC 2026`，
SHA256 `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`。
两台 Agent 配置指向的内核文件也与此 hash 相同。目标返回的受控预期字节为
`meshstrata-i03c-controlled-loopback`。这是本机双 REALITY / XTLS Vision
TCP 证明，不是 OS TUN、其他平台、真实国内网络或公网 NAT 验收。

本次定向修正两项测试夹具问题，均未修改产品：首次 resume1 在任何进程启动
前因无法复制已停止 Unix socket 的残留 inode 而退出；备份改为仅跳过 socket
后使用新目录 resume2。原一日测试 HTTPS/REALITY 目标证书已过期，因此本轮
在新目录复用原密钥重签七日测试证书，普通配置导入；原证书、节点身份及
REALITY 私钥没有覆盖或轮换。旧失败记录和恢复前自有小型状态备份均保留。

全部自有 Controller、Agent、客户端、浏览器及受控服务器已停止；普通
stop-runtime 后两个 Unix API 均不可连接。15 个关联日志按 54 个敏感值模式
扫描，无命中。公开交付另做全量敏感值扫描。URL、token、口令、私钥、完整
配置及原始私有材料只在 0700 的 `.local/i04journey/` 中，不入交付。
这是本地测试收尾，不冒称 Controller 业务 cleanup receipt 或端口释放签收。
源码仅修改自有验收目录，没有修改产品、暂存、提交或推送，也未重复平台矩阵。
