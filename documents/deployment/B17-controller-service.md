# B17 Controller 服务增量：Ubuntu/systemd、Alpine/OpenRC

这是绑定固定B16本地RC的可验签小增量，支持controller-only与分两步完成的both。
B16 Controller/Agent/Installer/Mihomo/Recovery与其原签名清单原字节复用；不重建它们，
不自动升级、跨版本回滚或接管已有独立/恢复实例。原B16 Node安装流程保持不变。

## 信任与入口

从独立认可渠道取得本增量公钥文件SHA、controller-service.sh和meshstrata-service
SHA；自带公钥不自证。B16包也要保持完整，其独立审核公钥文件SHA固定为
9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678，Node清单
SHA256SUMS固定为7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29。
在管理员独占目录解包后：

```sh
svc() { sh ./controller-service.sh --trust-key /media/trusted/b17.pub --trust-key-sha256 APPROVED_B17_KEY_FILE_SHA256 --service-tool-sha256 APPROVED_B17_TOOL_SHA256 "$@" --product-dir /media/b16/roles/node --product-trust-key /media/trusted/b16.pub --product-trust-key-sha256 9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678; }
svc verify
```

bootstrap先固定服务工具字节；工具验本增量Ed25519签名/所有载荷/编译模板，再验
B16内层完整签名与固定Controller50ca5ce8…；安装永远不执行未知来源二进制。
Alpine无需OpenSSL、Python或Go。安装需root与当前正式systemd/OpenRC；不能用
--platform覆盖实际平台，check-input的该参数仅验证输入，不安装、探测服务或读口令。

## Controller-only 首装

公开地址/数值canary均由管理员明确给出，不选默认第三方。以下为本地演练示例，
实际部署应替换为批准的接口、域名/地址、端口与canary；无需手编Controller JSON：

```sh
svc install --role controller-only --public-origin https://PANEL_HOST:8443 --listen 0.0.0.0:8443 --control-origin https://CONTROL_HOST:8444 --control-listen 0.0.0.0:8444 --canary CANARY_NUMERIC_IP:PORT --tls-mode local
```

默认在/dev/tty审阅公开策略并输入APPROVE，随后输入管理员用户名及隐藏口令（至少
12字节）。自动化可显式--approve-local-policy，并用--admin-input-stdin从密码管理器
生成的0600文件/0700父目录或匿名管道提供既有 `{username,password}` JSON；内容不进
argv/env/日志。命令先装真实服务并通过正常HTTPS初始化/登录；重复执行已初始化
实例不重设管理员、不读旧口令、不轮换主密钥、CA或身份。

--tls-mode local复用既有PKI，生成24小时Web叶证书；只适合本地信任/验收，工具输出
Web CA的DER指纹、文件位置、叶证书期限及14天提醒。管理员从本机批准公钥CA后离线
分发给浏览器/客户端，不能从未验证远端下载CA当信任来源。真实管理HTTPS通常导入
已有证书（可含中间链）、匹配私钥和独立批准的Web CA：

```sh
svc install --role controller-only ... --tls-mode import --tls-cert-file /private/web-chain.pem --tls-key-file /private/web-key.pem --web-ca-file /private/web-ca.pem --web-ca-fingerprint APPROVED_WEB_CA_DER_SHA256
```

私钥0600、父目录0700；读取不跟随符号链接/硬链接。安装先校验CA指纹、链、SAN、
有效期和公私匹配。Web TLS与节点管理mTLS是两个不同CA领域；后者由Controller自身
数据库中的管理CA负责。工具健康/初始化请求连接本机数值listen地址，用批准的
public-origin作Host/SNI和Origin，仍验证完整CA/SAN，绝不skip-verify，不要求先伪造DNS。
外部浏览器/节点的正常DNS、路由与端口可达仍需部署者实际配置。

Controller拥有独立meshstrata-controller系统账号/组、禁用登录，/opt/meshstrata-controller
只装固定Controller；/etc/meshstrata-controller/controller.json为root0644公开配置，
keys目录属服务用户0700、秘密0600；/var/lib/meshstrata-controller为服务用户0700。
日志沿用B16受限文件流，服务丢弃stdout/stderr副本；不改全局journald。
Ubuntu有且仅有低端口bind能力，Alpine要求两个服务监听端口>=1024。

## both：控制端与节点同机，独立服务

先用上述命令改--role both。无节点输入时，Controller会完成真实安装/初始化，返回
state=node_setup_required、node_installed=false、退出码3；这不是完整both成功。
普通登录页面新建本机节点，明确公开准备策略、canary/端口/DNS/REALITY目标，下载
现有setup plan/enrollment_token私密输入；保存到0700目录内0600文件，不手编计划JSON。
管理control CA由正常受信管理员节点流程提供，须明确认可DER指纹；不能拿Web CA代替。
继续同一安装：

```sh
svc install --role both --node-input /private/node-setup.input --node-ca-file /private/control-ca.pem --node-ca-fingerprint APPROVED_CONTROL_CA_DER_SHA256 --api-endpoint API_NUMERIC_IP:8443 --protect-endpoint CONTROL_OR_MESH_IP:8444
```

此时不必再次输入管理员口令。增量把原始受限节点输入传给已验B16 Installer；仍显示
并要求批准本机Node保护策略（自动化可显式--approve-local-policy）。原安装器管理
meshstrata-node账号、/opt/meshstrata-node、/etc/meshstrata-node、/var/lib/meshstrata-node，
不与Controller共享身份/目录/socket或停服依赖。完整both已安装后重复安装可省略节点
输入，不重复入网、不重启已健康节点；若此前节点阶段失败，保留原身份/outbox和
Controller，按原输入续试。陈旧计划按页面当前修订重新认可，禁止修改CAS冒充成功。
节点报告接受/服务运行仍不等于业务ready，页面需明确apply并观察当前状态。

## 各自启停、重启、健康

```sh
svc status
svc health --component controller
svc health --component node
svc stop --component controller
svc start --component controller
svc restart --component node
# component=both仅在管理员明确请求同时操作时才处理两项
```

亦可直接用systemctl start|stop|restart meshstrata-controller或rc-service
meshstrata-controller start|stop|restart；Node使用原meshstrata-node命令。两份服务无
相互Wants/Requires/stop关联，Controller-only不会启停既有独立Node。健康与status不
安装、不启动服务；node健康可在Controller停机时单独检查，组件健康不冒称线路可用。
工具对Node生命周期只操作本工具已确认属于该both的固定B16节点，拒绝其他控制端/
身份/配置/服务。未知账号、同名目录/服务、平台覆盖/drop-in、修改的文件均拒绝，
不领养、不删除、不覆盖健康实例。Controller安装可与其他名称实例和平共存，固定
名字或端口冲突则需管理员先选合理部署方式，而不是删原实例再重试。

## 失败、重试与TLS手工更新

根拥有持久意向/阶段和排他操作锁，目录/载荷/密钥发布使用fsync与不覆盖rename。
只有完整密钥组才原子发布；未发布中断暂存不被当作已安装。发布后的主密钥、TLS、
数据库/管理员、Node身份和outbox保留。重试相同政策继续原阶段；不自动“清理重装”。
首次初始化响应丢失会先正常登录确认，不重置管理员。30分钟bootstrap过期或在更新
一对bootstrap文件时中断，可显式续试：

```sh
svc initialize --renew-bootstrap --admin-input-stdin < /private/admin.input
```

仅刷新未取得完成回执的本地一次性证明，不改变数据库/主密钥/CA；数据库原有
initialized约束仍在，绝不创建密码重置后门。已初始化实例可用正常密码登录补回执。

24小时本地证书不能当长期服务证书。到期前由正常签发方提供新证书/key与认可CA，
验证并只切换Controller的Web TLS（Node服务/管理CA/主密钥/数据库不改）：

```sh
svc renew-web-tls --tls-cert-file /private/next-chain.pem --tls-key-file /private/next-key.pem --web-ca-file /private/approved-ca.pem --web-ca-fingerprint APPROVED_WEB_CA_DER_SHA256
```

新私密目录完整写好后记录待提交配置、只停止Controller、原子提交并重启/验证HTTPS；
旧材料保留。若中断，重试start/install会恢复已授权的待提交配置；不采用未知文件。
CA变化须由管理员明确批准并给浏览器重新分发。此功能不是ACME或自动续证。

已有恢复目录不能自动冒充本安装器首次创建的服务。B18业务/密钥恢复与服务重新接线
必须按原版本、UID、路径及安装意向单独审核；本增量不宣称原位升级/跨版本回滚。
本组轻量预检不启停宿主服务；真实Ubuntu/systemd、Alpine/OpenRC首装/重复/中断/
both独立生命周期由独立验收会话消费同一候选验证，不以模板存在或前台run代替。
