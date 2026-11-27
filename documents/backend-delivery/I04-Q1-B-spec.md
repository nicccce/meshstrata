# I04-Q1-B：可信分发、一次安装入口与正式服务（待实现）

2026-11-27（Asia/Shanghai）。Q1-A已实现受信本地二进制上的核心API、typed setup CLI、本地REALITY材料及报告桥接；**没有完成快速安装**。本文件冻结下一小阶段范围，不是安装使用说明。以Q1-A最终完整commit为产品基线，由主协调审核后另派，不自动执行。

## 必须完成的最小范围

- 静态受审核发布目录及固定manifest：完整产品commit、双CLI/锁定Mihomo的具体平台/hash、安装器hash与已有受信验证公钥。允许先实现受信离线包；若提供HTTPS下载，只访问manifest内固定路径、禁止redirect/任意URL代理，先校验来源/固定信任/hash后执行。不要扩建在线签名服务、更新平台、自动升级/回滚平台。私有CA先由用户认可的离线链/指纹建立信任，不从同一未验证服务自证。
- 一条实际可执行的非敏感安装命令；不`curl | sh`，token不进入argv/env/history/普通日志。通过有界受限stdin/隐藏输入传递typed一次性材料。内部调用A的身份/材料/运行时组件，不能要求用户手改JSON或复制多条专家CLI；清楚区分已安装与已报告/已apply/当前观察ready。
- 生成明确本地审批配置，保留DNS、REALITY目标/SNI、端口池、控制/API/mesh/本地服务endpoint、fake-IP/TUN/接口保护与数值canary，以及Controller独立allowlist。A已有`runtime.setup.choices/material`，可从页面计划生成；不能为自动安装方便清空原保护或覆写已有身份/Mihomo。
- 最小正式服务：Ubuntu/systemd与Alpine/OpenRC，独立服务名/state/socket/用户与明确二进制路径；普通启停/重启复用A的runtime/outbox。不覆盖其他Mihomo实例。分别交付运行证明，不能用本机Linux代替Alpine；跨机验证仍归T04。

## A的精确接入点及已知多步

HTTP：`POST nodes/{id}/setup-plan`200、`GET nodes/{id}/setup`200、`POST nodes/{id}/setup-apply`202；均为secure API，plan/apply持久幂等。A CLI：`meshstrata-agent setup -config <受信配置> -input-stdin`，stdin `{contract:'meshstrata.setup.v1',plan:SetupPlanWire,enrollment_token:string}`。现有身份后token可为空；终态receipt仅代表公共报告登记。普通`run`会恢复公共outbox。

节点enrollment材料重新签发可能推进revision：旧revision生成的plan届时stale，A不静默改CAS。B09必须GET当前revision、让用户重新认可同一choices、以新mutation计划，旧身份/私钥可复用，不手改数字。A的普通本地测试应记录实际次数；B可把安装内部身份阶段提前，使页面在实际enrolled后首次计划，或在一次安装进程内等待页面明确重新认可。不得用无人确认的自动CAS重试掩盖这一状态。若要增加最小认证plan接收消息，先冻结完整Pin/session合同并由唯一共享写者接入；不要把任意远端配置执行当简化。

A约束：REALITY destination与canary为明确数值IPv4；SNI/DNS单独批准，requested_port=0是池意向。若B支持hostname，必须展示解析出的数值endpoint并重新认可、同时满足控制与本机allowlist，不能默认第三方目标/DNS/443。

## 验收及能力门禁

覆盖可信包/签名/hash/路径/平台错误拒绝；干净安装、重复安装、每个持久阶段中断与普通服务重启、已消费token但身份仍可复用；秘密边界；Ubuntu/systemd与Alpine/OpenRC正式运行。依赖/真实409/完整Pin/旧session/旧plan/异体report必须沿用A的拒绝语义，不能扩大旧协议。

A默认P1 v1能力字节保持；显式frontend.v2中`setup.api_installed=true`、`setup.installer='unavailable'`、所有四个journey仍unavailable。B只有在真实分发、安装、服务及页面完整接入后，才向唯一集成写者申请更改对应新版本能力；不能只改一个enum就放行全局live。B后仍须B09页面、I04集成和专门Ubuntu+Alpine多机验收，dual_reality正式旅程另审。

A的普通新建实测无需第二份计划：POST节点附首token后，首个enroll保持node revision，单plan+单setup即可报告，再apply/observe。明确重签enrollment才会推进revision，A实测该分支需要重新认可第二个plan，并复用身份/私钥。B优先保留普通一路通，只对真实stale作页面确认，不把第二次输入当每次必选步骤。

A的advertise_host同样要求明确数值IPv4，hostname显式SETUP_UNSUPPORTED，后续按批准DNS解析再确认；ready.hop.dial_ip保持该已批准公开地址，不把NAT公网地址或hostname暗换成本机私网接口。实际接口观察仅证明本地listen绑定，公网可达性仍由发布/转发验证，不据材料ready冒认。
