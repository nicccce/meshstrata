# B18 核心备份恢复验收

操作步骤见 `documents/deployment/B18-recovery.md`。新增独立管理员 CLI，现有
Controller/Agent 启动命令、前端、数据库迁移和第二批冻结包均未修改。恢复
工具须有恢复原 UID/GID 的权限（混合服务用户时通常以 root 执行），恢复
秘密文件须属于执行者。应用仍以原服务 UID 运行。

最终工具包：`/root/meshstrata/.local/b18-release/linux-amd64/`。
可转移归档：`/root/meshstrata/.local/b18-release/meshstrata-recovery-linux-amd64.tar.gz`，
9,467,109 字节，SHA256：
`4bf1cf5a0f83adf023259c6c78e3ae54650113e6f659cc52a19fb45c0245306a`。
工具 SHA256：`4dc92429c8fb8bc88245bee2475bbe08ac1861f6fd4ccd661924315f5cab83df`。
构建：`5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.96c71e5157de80cd`，
79个实际编译/嵌入/配方/文档输入逐文件固定，无 clean HEAD 冒称。

工具签名公钥文件SHA256：
`2abe9c72c7ac5ff86396615530beb20e6026efa21acbb32e573ac06efd5176b8`。
这是需要独立认可的本地 B18 审核公钥，不是既有生产信任；包自带公钥不能
自证。备份内的产品版本继续绑定第二批包，其原公钥指纹和归档SHA保持原值。
归档恢复秘密、Controller主密钥、节点私钥、发布签名私钥彼此有不同作用，
不可混用。业务备份及其恢复钥匙只在本批0700的私有目录中，不进入交付包。

可直接执行的只读独立复核（先独立认可上面的工具公钥指纹）：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/b18/package_check.py --package .local/b18-release/linux-amd64 --trust-key .local/b18-release/linux-amd64/review-key.pub --trust-key-sha256 2abe9c72c7ac5ff86396615530beb20e6026efa21acbb32e573ac06efd5176b8 --output .local/b18/independent-review.json
```

这条命令无需任何私钥，验证 Ed25519 签名、固定文件/源码清单，才从私有
已验副本运行 `version`；在无网络、现有go.mod/go.sum与Go1.27.3缓存下重建
工具并比对完整字节，验证静态ELF，运行同一签名源码中的备份安全测试。
原始结果为 `.local/b18/package-check.json`，全部8项通过。

可复跑完整演练：先在本批自己的 `.local/b18/input` 下载并校验官方固定
Ubuntu24.04.3/Alpine3.22.2根文件系统，解到本批 `ubuntu-root`/`alpine-root`；
`isolate.sh` 中的路径守卫不允许指向其他目标。以下名称必须是全新未用过
的字母数字名称，旧结果和旧状态不得覆盖：

```sh
B18_RECOVERY_BINARY=/root/meshstrata/.local/b18-release/linux-amd64/meshstrata-recovery unshare --mount --net --pid --fork --uts --ipc --kill-child=KILL scripts/integration/b18/isolate.sh .local/b18/ubuntu-root ubuntu python3 scripts/integration/b18/local.py --name ubuntuReview
B18_RECOVERY_BINARY=/root/meshstrata/.local/b18-release/linux-amd64/meshstrata-recovery unshare --mount --net --pid --fork --uts --ipc --kill-child=KILL scripts/integration/b18/isolate.sh .local/b18/alpine-root alpine python3 scripts/integration/b18/local.py --name alpineReview
```

需要创建私有 namespace、挂载和设备的环境权限。实际两轮最终命令使用
`ufinal2`、`afinal2`；所有 server/recovery CLI 在对应发行版 root 中执行，
root内无Go/Python/Node/OpenSSL运行依赖。Python只在隔离网络/PID中的宿主
侧驱动新数据和实际API，Mihomo客户端为已锁定的显式代理/TUN-off模式。

两平台各22项通过，包含：

- 新SQLite/mTLS双REALITY节点、发布线路、两独立订阅和受控TCP；服务锁拒绝
  运行中备份，Agent已停但owned kernel仍运行也拒绝。
- 强制结束自有Controller留下真实提交WAL，停完节点后冷备，源DB/WAL字节
  未改。真实API撤销并确认cleanup、reset-token及改管理员密码后再取备份。
- 错恢复钥匙、损坏归档、错DB主密钥、错原生节点checkpoint钥匙、更新/断档
  schema及另一份合法签名产品manifest均拒绝，不迁移、不重键、不写部分目标。
- Controller-only与每节点本地归档分别恢复；还验证同一综合归档。新恢复根中
  仅在空路径建立节点原逻辑state映射，不改私钥、Pin或checkpoint摘要。
- 备份中管理员session主动失效，普通密码登录成功；同一节点身份正常重连，
  当前preparation observation真实获得，已发布Pin、订阅和有效客户端转发保留；
  已撤销URL/客户端和已重置旧URL仍拒绝。
- 最终发布rename前中断，无部分最终目录；原命令换新暂存重试后普通CLI/API
  和转发恢复。恢复旧快照，在完全隔离环境实际证明其不知道后续撤销、改密码
  和reset-token，原授权/密码/URL会回到旧点，不能伪称最新权限。

Ubuntu整例181.127秒，成功冷备2.554–4.759秒，恢复2.417–2.936秒；
Alpine整例181.091秒，成功冷备2.309–8.233秒，恢复2.072–3.292秒。耗时包括
产品包完整验证，整例还包含造数据、负例、观察与实际转发。恢复点、每次
CLI耗时、备份ID及归档SHA详见 `evidence.json`，并非把整例耗时当作RTO承诺。

历史失败保留在 `.local/b18/`：最初/proc夹具遗漏、bytearray夹具错误、直接
重定位节点state触发冻结Agent摘要拒绝、错误要求业务revision变化后旧setup
仍ready。后者修正为真实当前observation，不重计划、不改CAS。没有将旧fail
改成pass。未读/改其他任务私有夹具，未覆盖用户部署，未改前端，没有push。

所有自有server/client/Agent/runtime已停止，namespace已退出，源及恢复目标
保留。当前证据是实际发行版用户空间与隔离文件系统，共享宿主Linux7.0内核；
不是VM/裸机/T07全矩阵或公网/NAT/主机TUN证明。实际应用测试使用自有root
CLI；UID/GID保留和访问检查已实现，不支持跨UID映射，其他用户部署仍需独立
平台验收。还未实现在线/增量/大规模流式备份、跨机自动采集或自动升级。

正式发行组成需要增加 `meshstrata-recovery`、恢复说明及相应审核manifest/
签名；这是独立签名补充包，第二批冻结目录及其
`5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8`
归档不就地替换。原节点运行时的绝对API路径依赖保留，恢复新主机须先核对
`node_views`；永久迁移节点逻辑state路径目前不支持。
