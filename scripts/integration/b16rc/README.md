# B16 本地 RC 组装与恢复冒烟

候选目录/归档、每个角色和模板、独立信任指纹、实际argv均见
`/root/meshstrata/.local/b16-rc-handoff.json`。候选SHA256
`48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e`，
76,779,308字节。路径 `.local/b16rc-delivery/meshstrata-b16-local-rc1` 冻结，不就地换包。
中文入口为 `documents/deployment/B16-RC.md`，与包内入口说明.md同字节。

来源为RC4已认可签名源码/最终UI，加I04-B16-evidence中13个产品/测试/模板的精确
SHA白名单，以及Recovery排除操作日志的一处明确改动。916项实际编译/嵌入/配方/
说明/定向测试输入，Go1.27.3，CGO0、mod=readonly、trimpath、buildvcs=false，
项目go.mod/go.sum和Mihomo原锁不变。完整base+working-tree摘要记录为
`5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.4a4dd021056dc202`。
没有复制移动前端/无关工作树或任何密钥/测试环境。

先独立认可本地审核公钥、bootstrap和校验器SHA，再可执行：

```sh
cd /root/meshstrata/.local/b16rc-delivery/meshstrata-b16-local-rc1
sh ./rc.sh --trust-key ./review-key.pub --trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678 --verifier-sha256 01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2 verify
```

bootstrap SHA为d46d52d449ec2036b2a97fcf8cf66f81cb20f63a66820617b75319c426b98efc。
实际Installer SHA为dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad；
页面认可字段和原install.sh命令都必须用此新值，不沿用旧303ebb4f…。
Node签名SHA256SUMS为7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29。
本候选Controller为50ca5ce8…，嵌入UI index仍da236a5f…；完整摘要见handoff。

`reproduce.py`通过11项：外层/内层验签、Installer verify-only、原页面命令结构和
新key/newInstaller指纹接受、旧Installer指纹拒绝、Mihomo原字节；四角色从签名
源码离线逐字节重建及静态ELF；logging/config/command/backup定向测试；外层静态
校验器逐字节重建。日志：`.local/b16rc/reproduce.log`、`targeted-tests.log`。

一次自有Ubuntu24.04.3发行版root/mount/PID/net隔离的实际恢复冒烟通过10项，
不是systemd/OpenRC矩阵。普通prepare-local/initialize-admin/受限stdin/登录；
/proc原生exe匹配新Controller/Agent；启动及恢复后各715个served UI字节匹配已验
最终清单。新双VLESS节点普通setup/report/apply，发布线路和双订阅实际转发；普通API
撤销一条且cleanup confirmed后协调停全组、取新冷备，在独立新root/空目标恢复，
同身份/私钥/checkpoint保持、普通登录且旧session401、出口→入口online/当前观察、
已发布Pin和保留订阅真实TCP可用、已撤销URL/客户端拒绝。没有改库/重键/重计划。

明确给三组件配置16384字节/2文件/合计32768字节/3600秒、info级别；冷备前真实
文件存在且限额内。归档恢复配置保持，日志目录不带入；恢复后创建新0700/0600
JSON流，Controller/两Agent实测3396/219/220字节，readyz.logging=ready。日志历史
不属于身份/业务状态。完整默认限额/磁盘错误/七天边界属于B16既有证据，没有重复
完整writer/平台矩阵。整例220.984秒；成功冷备9.747秒、恢复7.002秒，包含全部入口
验签开销，不作RTO承诺。全部自有产品已正常停止、namespace退出。

原RC4普通入口实际拒绝本候选新备份，错误为版本/发布不符且未创建目标；不改原
manifest。旧RC4备份仍走其原认可目录/公钥/校验器；handoff给出独立完整命令。
未读取或复制RC4旧秘密/测试环境来拼造新测试。原RC4目录、归档d7c93de8…、信任、
历史报告/数据保持；为释放磁盘只移除逐文件比对无差异的旧RC4重复解包scratch，
可从原归档原字节重解。不是原位升级或跨版本迁移证明。

复跑新数据（新name，不能覆盖旧结果）需要namespace/mount权限：

```sh
unshare --mount --net --pid --fork --uts --ipc --kill-child=KILL scripts/integration/b16rc/isolate.sh .local/b16rc/ubuntu-root ubuntu python3 scripts/integration/b16rc/smoke.py --name smokeReview
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/b16rc/reproduce.py
```

用固定官方rootfs解出新的root，绝不复制旧环境。恢复image绑定只能映射到独立
空目标的原逻辑state路径，原路径不可迁移。当前为共享宿主内核/root CLI/受控
loopback显式代理TUN-off；独立会话负责新候选真实Ubuntu/systemd及Alpine/OpenRC
服务运行。本组不据此签收它们、跨主机/独立内核/DNS/NAT/TUN或生产证书生命周期。
旧快照后的撤销/密码/token变更仍须独立记录核对、普通API重新施加后才开放。
