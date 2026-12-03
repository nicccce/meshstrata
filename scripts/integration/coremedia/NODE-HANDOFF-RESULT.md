# 正式节点页面 → 固定离线介质 → 独立 Node

2026-12-03（Asia/Shanghai）。**本地限定范围通过，保留首次 Observe 的 409 窗口**。页面复制的命令和下载的原样 setup 输入可在搬移后的介质节点目录消费；原节点报告被接收，管理员明确 apply，同一身份最终在正式页面显示 current ready。首次 Observe 不是无错误成功，详见下文。

本轮只覆盖 Alpine Linux 3.22.2 amd64 / OpenRC 0.62.6。Controller 与独立 Node 使用各自 PID、mount、状态目录、原生服务管理器和 UID100；仅共享自有隔离网络，使用宿主内核，不是独立 VM。目标没有 OpenSSL CLI。没有重跑转发、B18、both、其他平台或外部 T04。

## 实际页面与独立信任

Controller 实际 `/proc/PID/exe` SHA256 为 `ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0`；Node Agent 为 `18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87`。两者均由真实 OpenRC 服务启动，stdout/stderr 指向自身 `/dev/null`，状态为 started。

正式 HTTPS 页面来自该 Controller 的嵌入产物：index SHA256 `da236a5f4d1f0b210649e83f3a0c93d0968a9400f2c2f22e55d318d18ba23779`；实际 setup chunk 为 `/assets/LiveNodeSetupPage-Dzu9igjH.js`，SHA256 `fed43545f876a1351f14e2692f8c124c3f9f412496a2389e431d4f20f31a10ac`，HTTP200。浏览器页内错误为0。

介质入口仍是已验的 `media.sh`，SHA256 `baffa2123172e3804853721d5945e4e652dd2c9fd21cfb0a461efe954c684dc1`。本轮未重做签名矩阵，复用 [RESULT.md](RESULT.md) 的正式搬移验签证据。执行前再次核对独立批准的 [approved-pins.json](approved-pins.json)、介质清单、B16 公钥和安装器二进制。

安装器指纹为 `dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad`，公钥文件指纹为 `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`，来源是此前独立批准的节点角色包。HTTPS 使用已有测试 CA 和具体页面证书 SPKI。控制 CA 的页面副本及命令 fingerprint，在本轮结束后另与原有受信冷状态中的控制 CA 比对一致；该复核独立于新页面返回。未向新 Node 复制 CA 私钥。

## 原样命令与真实报告

介质整体只读挂载在不同目录 `/media/ui-node-release`，没有硬链接或大型介质副本。确认顶层有 `media.sh`、没有 `install.sh`，而以下目录有正式 `install.sh`：

```text
/media/ui-node-release/releases/meshstrata-b16-local-rc1/roles/node
```

浏览器通过正常登录 → Nodes 侧栏 → Add Node 创建新身份、认可计划、填写独立信任路径/摘要和受保护端点、显式点击 Copy installation command、读取实际 clipboard，并点击下载 setup 输入。页面命令中的每个参数带 shell 引号，`'sh' './install.sh'` 是合法命令；夹具以 shell 参数语义检查，未改写 clipboard 字节。

下载输入在私有0700目录以0600文件转移，安装器从该原样文件读取 stdin。运行 cwd 正是上述 roles/node，命令未补参数、未追加 `--approve-local-policy`，也未安装 OpenSSL。自有 PTY 收到具体节点与服务计划后，通过正式 `APPROVE` 交互认可。

实际安装退出 **0**，耗时 **10.51秒**。命令 SHA256 和输入 SHA256 见 [node-handoff-evidence.json](node-handoff-evidence.json)。输入转移及安装后摘要相同。原生 Agent 的 outbox 为 accepted，报告 Pin 与 Controller 所见报告一致，原始下载的 plan 和 NodeID 始终相同。关闭安装 PTY 后服务仍为 started。管理员在页面认可公开报告并点击 Apply reviewed report，正常返回 observing / revision2。

## 首次窗口与同一身份续验

私有 `node-run4` 的首次 Observe 点击返回 **409 OBSERVATION_BUSY**；页面保留 observing，夹具等待 ready 路线入口70秒后超时。截图与失败记录原样保留。只读检查发现该节点随后已有匹配 revision2 的 DNS、socket、接口和未过期观测；这不被当成页面 ready 通过。

修正夹具以 **setup ready、匹配 revision、current 且未过期的 observation、页面 readyHelp** 判断当前 ready；路线入口另列。没有修改产品。由于前次 runner 已正常收尾，`node-run5` 重启同一对自有实例、恢复原受控 canary/目标，在原计划到期前正常登录，经 Nodes 列表点击同一既有节点，再点击页面 Refresh from Controller。

本次**没有重新安装、重新发计划、再次 apply、写库或直达节点 URL**。页面和正常 GET 均确认：state ready、node revision2、observation current、观测和计划均未过期。readyHelp、ready 标题及路线入口实际均可见；Agent healthcheck 为 ok，Controller readyz 为200。续验浏览器阶段9.96秒，含启动与收尾18.87秒。前后两次运行之间有诊断停机间隔，不能将这些数字当成首次安装到 ready 的连续性能结果，也不声称全程同 PID。

因此交接目录、页面命令、原样输入、报告/apply 与同一节点 current ready 的目标已完成；**首次 Observe 竞争与页面需显式刷新这一体验仍保留为观察项**，不宣称已修复或已消除。

## 夹具、复跑与收尾

此前 `node-run1` 输出目录所有权约束、`node-run2` 对合法 shell 引号的字符串前缀误判、`node-run3` 对已存在挂载点的 mkdir 错误均保留，不计作产品安装失败。实测采用校正后的 cgroup/session/stdin 入口，未使用会吞掉受限 stdin 的 `nsenter --join-cgroup`。

[Python runner](node-handoff.py) 与 [浏览器脚本](node-handoff.mjs) 仅依赖已有自有薄根、受信冷 Controller 状态和浏览器运行时。准备全新输出及未占用 suffix 后可执行：

```sh
python3 -B scripts/integration/coremedia/node-handoff.py \
  --run .local/coremedia/node-run-NEW --suffix NEW
```

需要本机命名空间、cgroup、原生 init 和 PTY 权限。`--resume-prepared` 只接受已收尾且 Node 未安装的自有实例；`--resume-installed` 仅用于原已安装身份的页面续验，不执行安装或 apply。后者还要求未过期计划、相同受控目标和可用的已验证程序。运行记录中的样例不是对其他机器的安装授权。

最终两套原生服务及私有 init 均停止、对应 cgroup 消失；原受信冷 Controller 配置/状态摘要未变。只回收本轮自有 opt 目录内已核对摘要、单链接的可重建程序副本，共 **182,146,431字节**；没有删除身份、配置、数据库或旧失败证据。已收尾实例的续验若再运行，需要先从同一只读介质补回这些已批准程序，不能直接把已回收副本当作仍在运行。介质入口/清单未变，文件仍为单链接；未操作宿主服务或网络配置。

实测后仅整理本轮两个新脚本，Python/JavaScript 最长行分别降至151/144字符，安装、浏览器阶段和收尾分段可读。Python 规范化 AST 与 JavaScript 规范化 AST 均与实际执行版本等价，并通过语法检查；没有为纯格式化重跑安装。公开只提交脚本及脱敏结果，原始输入、命令、截图、会话和凭证留在私有目录。
