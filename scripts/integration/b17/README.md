# B17 Controller 服务增量：产品侧轻量预检

本轮只重建小型服务工具，B16固定角色/模板/源包保持原字节。可执行交接为
`.local/b17-controller-service-handoff.json`，真实argv、公钥/工具/bootstrap/模板/
增量归档指纹和目录均已列出；状态candidate_ready_for_independent_platform_acceptance。

增量目录 `.local/b17-release/controller-service-v1`，归档SHA256为
`4f9179499b4180b58c2e01a6619efaeb212488da7af546ce4a6c7bb35264afe1`。
工具SHA256 `34fcbcb44a0f845686b847df928df46959cfe2b3f55f7cacf5a47cf39df8e7a0`；
独立本地审核公钥文件SHA256 `2e496228d5a143837372f4685004062601a0a9e82d75f7f582f4b80f14f5c1e8`。
源码与模板包含于签名source.tar.gz，编译依赖只来自B16已签源码清单的Installer/
config/PKI闭包，原go.mod/go.sum、Go1.27.3、CGO0、mod=readonly、trimpath、固定
buildid，无网络。新增产物目录+归档约18MiB，小源码/日志约448KiB；编译缓存复用。
没有产生另一份B16全包或复制旧隔离环境，没有删除其他人的包/证据/用户文件。

预检13项通过：固定增量及B16签名/全载荷核验、systemd/OpenRC公开输入校验、
OpenRC低端口拒绝、错误工具/产品指纹拒绝、bootstrap参数覆盖拒绝、模板篡改拒绝、
原增量和B16归档保持、静态ELF、小工具逐字节重建、systemd模板静态verify、OpenRC
shell语法。另有6项定向Go单元：公开HTTPS/canary/端口政策、CA/链/SAN/私钥匹配与
独立CA指纹、不覆盖/同意向续试、符号/硬链接拒绝、受限管理员文件、双信任域及
独立目录配置。go vet通过。

`preflight-sandbox-failure.log` 保留首次静态systemd校验因沙箱禁止SO_PASSRIGHTS/
SO_PASSCRED而exit1。工具权限流程允许静态校验所需socket能力后，原脚本完整通过；
没有执行install或任何systemctl/rc-service启停命令，没有创建宿主系统账号。静态
verify日志只剩宿主既有xfs单位的CPUAccounting弃用提示，非本增量错误。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/b17/preflight.py
```

该脚本仅签名/输入/篡改/重建/静态检查。systemd-analyze verify可能需要环境允许
本地socket能力；它不启动服务。真实运行、账号/文件权限、首次初始化、both分阶段
续试、两项服务独立启停、重复和中断恢复必须由独立Ubuntu/systemd、Alpine/OpenRC
验收消费同一冻结增量完成，本组不把静态模板或前台run当作正式服务通过。

`both` 无节点输入会完成Controller并以退出3/state=node_setup_required明确停在
正常UI生成节点setup输入之前；第二次提供原受限输入由固定B16 Installer处理。
完整成功后可不再给节点输入重复执行；不会重复入网或重启健康Node。管理Web CA与
control CA分离，私密输入仅受限stdin/隐藏TTY/0600文件，无口令或token进入argv/env。

增量不提供升级、跨版本回滚或已有/恢复目录的自动接管。版本/政策/归属不匹配拒绝，
所有已发布身份/密钥/数据库保留；故障与TLS手工更新边界见包内入口说明.md与
`documents/deployment/B17-controller-service.md`。本地审核签名不是生产签名授权。
