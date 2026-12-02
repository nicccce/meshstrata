# 本地 RC4 组合验收

用户入口：`documents/deployment/LOCAL-RC.md`；交付包内同字节 `入口说明.md`。
固定产物：`.local/localrc-delivery/meshstrata-local-rc4/` 及同名 `.tar.gz`。
精确公开摘要与审核信任见该目录旁 `REVIEW-PINS.json` 和本目录 `evidence.json`。
审核签名为本次新生成的本地 Ed25519 公钥，不是生产授权；归档自带公钥不能自证。

外部只读复核（先独立认可公钥、bootstrap和校验器SHA）：

```sh
cd /root/meshstrata/.local/localrc/unpacked/meshstrata-local-rc4
sh ./rc.sh --trust-key ./review-key.pub --trust-key-sha256 f7da1267d018ab00eb634d602c094e7b8ca5c04f3a757f53f98996422efafc5b --verifier-sha256 9edf996149c476cdea28da9e0197d3f539eeec469d12502dcc82f3803eae83f5 verify
```

这条入口已在重新解包的传输包上执行；普通管理员无需源码/编译器或OpenSSL。
静态 Go 校验器以流式摘要验证全部1652个载荷，以及RC.json、外层签名、完整原节点
清单/签名、原B18清单/签名、增强恢复包清单/签名，角色固定且执行再次哈希的私有副本。
签名包中的校验器源码在 `source/scripts/release/rc-entry/main.go`，使用Go1.27.3、
CGO0、GO111MODULE=off、trimpath、buildvcs=false、`-ldflags=-buildid=`；仅标准库。
固定buildid后可字节一致重建，所有发布二进制均以完整SHA固定。

从项目根目录可复跑故障预检（只操作本任务新临时目录，不启动服务）：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/localrc/preflight.py
```

预检包括错校验器/公钥摘要、角色参数覆盖、未签名载荷替换，以及**新测试签名有效**
但把旧 Controller 放进UI角色仍拒绝。故障目录用本轮副本，写入前解除硬链接，
不改变真实RC或历史包。原B18兼容输入SHA256SUMS仍为4e67a96d…，不是把旧包重签成新包。
增强恢复工具从原B18签名源码归档提取，只替换5个明确文件，构建commit
`5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.4f7533b5785964fa`；
Go锁/其余依赖来自旧源码，不读取并行日志限额开发线。其单独8项复核见
`.local/localrc/recovery-package-check.json`，含完整签名/源码/离线重建/安全测试。

完整组合演练需要环境允许自有mount/PID/net/UTS/IPC namespace。复用本任务的
官方固定rootfs输入，绝不指定宿主根或其他任务根；新运行名称不可覆盖。
实际 server/Agent/recovery CLI都在对应发行版root中，Python只在私有网络中驱动
普通HTTPS API，所有数据新生成。命令**顺序执行**以适配此宿主约1.7GiB内存：

```sh
unshare --mount --net --pid --fork --uts --ipc --kill-child=KILL scripts/integration/localrc/isolate.sh .local/localrc/ubuntu-root ubuntu python3 scripts/integration/localrc/local.py --name ubuntuReview
unshare --mount --net --pid --fork --uts --ipc --kill-child=KILL scripts/integration/localrc/isolate.sh .local/localrc/alpine-root alpine python3 scripts/integration/localrc/local.py --name alpineReview
```

新Controller以普通prepare-local、initialize-admin、登录启动；/proc原生进程exe
与已验6c0d9f2a绑定，源和恢复后两次取全部正式served UI字节匹配清单。双原生节点
使用普通setup/受限stdin/明确apply，确认online/current observation；发布线路及
两条订阅，各自实际TCP。撤销一条且cleanup confirmed后全组停止，普通入口冷备，
归档保持原节点manifest绑定、ControllerSHA实际为UI角色。缺失/错误Controller角色
以及原B18工具均拒绝新归档且无目标。空目标恢复后普通密码登录、旧session401，
节点原私钥/身份/checkpoint字节复核，按出口→入口逐个确认online/当前observation，再确认published Pin、有效订阅真实转发和
已撤销URL/原客户端拒绝。没有通过改库/重键/重计划让观察通过。

恢复目标是从官方rootfs新解出的独立root；只在不存在的原逻辑节点state路径建立
image绑定，不隐藏源实例或绕过有效摘要。所有测试为共享宿主内核/root CLI/显式
代理客户端TUN-off，不是完整裸机/VM/init/T04/T07或公网DNS/TUN证明。节点正式init
安装语义引用保存的第二批证据，本轮不伪称再次安装；Controller没有新自动unit。

原RC1候选与日志保留。第一次额外重建断言发现Go action/build ID随源码目录变化，
未把它说成完全一致；后续预检和两平台stop-runtime阶段因旧校验器整包重复读入
内存、并行运行时发生35秒/120秒超时。未进入成功冷备，结果为fail；自有namespace
已收尾。RC2将所有大载荷摘要改为32KiB流式缓冲、限制校验器GOMAXPROCS=2并固定
buildid；u02在组合冷备和空目标恢复后，并行恢复节点触发原生VLESS canary未回显，
未取得假online；最终流程按出口→入口逐个等待真实online/current observation。
RC3增加外层入口PID信号转发，u03因shell异步stdin未保留而管理员初始化失败。
RC4在启动后台子进程前保存原stdin到fd3，明确传递后关闭额外fd，并在启动原生
进程前注册信号。最终从归档解包重验输入与只向入口PID发TERM的正常停止。
所有失败结果和原始RC1/2/3传输归档保留；清理的仅是逐一校验后可从归档重解的重复
候选目录，原冻结输入/历史证据不改。原生产品和已验恢复工具字节均未因入口修正改变。

旧文字32ebcf93/6ccc0e0b与两个原始result中的6c0d9f2a/da236a5f版本冲突并列记录，
历史件只读不改。当前结果以新/proc和served测量为准；精确原文件路径/摘要见evidence。
业务状态、备份秘密和私钥仅存 `.local/localrc/work` 的0700目录，不进入交付包。

最终RC4实际结果：Ubuntu `u04`、Alpine `a04` 各9项组合检查通过，均从新解包的
最终归档进入；旧u01/a01/u02/u03结果保持fail。完整两例分别177.893、187.651秒。
外层预检8项通过、增强恢复工具独立复核8项通过。每平台启动与恢复后各核对715个
正式served资源，index均为da236a5f…，原生/proc Controller均为6c0d9f2a…。

| 发行版 | 全入口verify | 成功组合冷备 | 空目标恢复 |
| --- | ---: | ---: | ---: |
| Ubuntu24.04.3 | 3.726秒 | 7.214秒 | 6.038秒 |
| Alpine3.22.2 | 6.822秒 | 7.144秒 | 6.057秒 |

时间为此1.7GiB宿主实际墙钟，含完整外层/内层核验，不是承诺RTO；keygen和运行中
拒绝另有记录。每次恢复点的UTC、backup_id、archive_sha256、原生进程实测摘要、
原始平台信息及日志扫描见evidence。入口PID TERM后真实产品退出已在冷备前/收尾
路径检查，未通过进程组广播替代最终正常停止证明。最终所有自有进程正常停止，
namespace句柄已退出；没有在宿主安装或启停服务，没有读取历史远程部署。
