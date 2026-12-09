# B16 日志策略真实组合验收｜2026-12-09

**最终修复版完整通过。** 私有索引`.local/b16logpolicy/run9`，耗时153.40秒；机器摘要见 [evidence.json](evidence.json)，命令及夹具说明见 [README.md](README.md)。本轮没有发现剩余产品断点。

## 实际字节与环境

| 对象 | 独立核对的SHA256 |
| --- | --- |
| Controller实际进程 | `9e6b5fa31ea9f0228fddebb2edce9327670af5c716cefce322a038a013a3d36d` |
| Agent实际进程 | `0c6e2d4e436bfa8f16bb9b51090eff1b79038d8c9ffa541a7e86465b73ffb59e` |
| 实际HTTPS index | `4f4b4e003170a533ff85c320470878eb283c8578e3dc76aeaa48d2cebc63ada5` |
| UI文本清单 | `e25642b99f2a1aca903fe42bd2954032f917f7bf6f413eac7db1b2f98786beca` |
| 后端JSON清单 | `e34aa3bc3af9f1e6d479b44c97cb8d8a09bf33e9b775d135b00fb1b92dcff76d` |

两种清单分别验自身摘要，再比较151项name→SHA256，全部一致；不能因序列化不同就要求清单文件摘要相同。所有151份文件逐一验字节，浏览器实际加载的28种资源和index逐响应匹配。最终采用Controller实际内嵌页面，经自有受信HTTPS透传真实API，未替换响应。

Linux x86_64、UID0启动自有普通CLI，真实SQLite、HTTPS管理员登录和真实入网的control_only Agent，独占netns/cgroup。版本命令均为`dev / unknown / unknown`，以以上实际字节确定版本。这是源码基线`bf47127`上的**未签名开发组合行为验收**，不是签名安装介质或init服务签收。

最终交接启动时状态为`built_final_smoke_pending`。本轮明确要求直接独立验证已构建字节，因此按精确文件/摘要消费，保留发布方原始状态；没有将其改成ready，也没有借用发布方smoke代替本结果。

## 已实测

| 路径 | 实际结果 |
| --- | --- |
| 初始优先级 | `configured=false`与真实`startup_config`报告区分；未由数据库默认值抢先覆盖启动配置。 |
| 页面五项保存 | 从Settings → Logs提交级别、单文件、份数、保留秒数、总量；Controller和Agent分别确认真实当前修订/值，页面实际报告字段逐项与DTO匹配。 |
| Agent文件及尾部 | info策略下真实重启产生3条记录；普通尾部API的时间、级别、消息均在真实文件中，按带时区瞬时比较。 |
| 大小/份数轮转 | 每批128次自有Controller真实TLS错误；1024B单文件、2份上限生效，后批文件替换前批最旧文件。一次最终采样为968B和970B，无手写/重放日志。 |
| 独立总量限制 | 页面改为4份、1536B合计；实际仅2份，共1066B（969B+97B），符合总量限制，份数未触顶。 |
| 保留时间 | 同页设6秒；真实等待6.030秒后文件清空。没有回溯文件时间、改宿主时钟或使用测试时钟。 |
| 错误/并发 | 页面单文件0时禁止提交且不写；后端拒绝基础级别debug（400）。另一管理员普通API抢先保存后，页面旧revision返回409，草稿保留且不自动覆盖。 |
| 限时debug | 页面明确填写20秒并勾选确认，一次POST；Controller/Agent实际effective_level均为debug。 |
| 关页/断线/重启 | 关闭页面；到期前重启Agent不延长原截止；停止自有Controller后保持Agent同PID跨过截止，后台`consumed=true`在健康查询前真实落盘。 |
| 本地到期与恢复 | 断线时本机健康报告为expired/warn；debug期间出现的真实INFO启停条目，到期后被抑制。到期后再重启不续开；恢复Controller和Agent连接后仍确认原截止、expired/warn。 |
| 离线保存 | 停Agent后页面仍可保存新基础策略，但节点显示offline与旧actual修订；普通重连后确认最新error策略，页面再次读取显示confirmed。 |
| 空闲/输出 | 12个浏览器阶段只正常登录一次，其余复用该正常会话；24个前后各2秒窗口无策略自动请求。5次成功基础保存、1次debug、1次预期409写入尝试，每次均只发一次；产品stdout/stderr副本为0B。 |

INFO条目用于证明低于warn的阈值在debug期间开放，未把INFO误写为DEBUG日志条目。Controller断线是停止本轮控制端，未改宿主DNS、防火墙、TUN或网络。

## 保留的失败与收尾

旧索引run1–run8均保留原fail/环境中止，不追改成pass：标签定位；Chromium的/tmp容量中止；入网首次同步与额外refresh竞争BUSY；成功CLI返回None的等待误判；尾部/磁盘时间比较；连续新建登录未到Overview；轮转后nlink=0的观察竞争；debug复选框定位。对应夹具已分别修正。run5未保存失败tail响应，run6未单独捕获登录失败HTTP码，故不声称唯一历史事故归因。最终同一完整流程由run9重新实证，旧部分成功不替代最终结果。

全部9次运行的自有cgroup已移除，最终注册进程全部退出；自有浏览器RAM临时目录精确删除，netns随进程退出销毁。最终无需强杀或容量中止。最终采样最低可用：根卷73,154,560B、/tmp67,952,640B、浏览器RAM卷817,078,272B。原始数据库/日志、私有会话/凭证、截图和失败窗口保留在自有私有目录，未写入公开证据。

本轮没有Git写入，没有改产品或历史报告，没有重编角色/页面、安装服务或清理别人的资源。

## 适用边界

仅验证同boot内普通进程重启、自然时间到期和消费标记持久化。未独立重做系统重启/跨boot、壁钟回拨、FIFO/落盘失败/ENOSPC、旧Agent协商矩阵、frp/journald/容器日志或外部T04；未重跑流量/B18/全平台安装矩阵。这些不能由本结果推定通过。修复所涉异常时钟/FIFO组件证据由发布方另交，不冒充本轮真实环境故障注入。
