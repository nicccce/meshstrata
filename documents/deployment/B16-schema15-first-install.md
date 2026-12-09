# B16 schema15 离线首装开发候选（2026-12-09）

新 profile 为 `b16-schema15-install-dev1`，面向 Linux amd64 的隔离本地开发验收。正式入口与用户步骤见 [介质说明](../../scripts/release/schema15-media/guide.md)。它支持新空环境的 controller-only、可续办 both 和独立 Node；不声明旧实例接管、原位升级或生产信任。

## 冻结交付与实际角色

- 总交接：`/root/meshstrata/.local/b16-schema15-media-ready.json`。
- 完整介质：`/tmp/b16-log-policy-schema15-media/media`。
- 可转移归档：`/tmp/b16-log-policy-schema15-media/b16-schema15-install-dev1.tar.gz`，73,185,425字节；SHA256 `57b81d20edbb2ab925caa97eaf2093306576711898de6f53cc499ec9b0a4e2bf`。
- 入口 `media.sh` SHA256：`7fe20c946243e17dcf02fd6933d9f9ce9e02851f8084a430b5ee9c57e9b355f5`。
- 新开发公钥**文件** SHA256：`d1b9b8c3c3aecb20174a91133abdd7c8cd673755ef90c2ddbd42862f78c4c6cc`。Node、Recovery、service 和顶层索引均以此独立开发密钥签名；批准仅限本批隔离开发用途，随包公钥/摘要不自行建立信任。

新 Controller SHA256 为 `131c166c9a6d70a91385e440969abd1357d31e4e0fb8c30f8177744b5114d6df`。它在原恢复 QA 完整后端源清单上，只替换 cd9af68 的实际 UI 资产后重建一次；新版本和 working-tree source digest 注入实际 buildinfo。完整前端源码与提交 `cd9af68d0d9087be816e99ea14943fe890dc7fbb` 逐项 Git blob 核对，151个编译资产均有清单，index SHA256 为 `8fe293adada9b81b21047d8079e2b80f8b60aef5f42b4fc3c00e438426d05557`。

复用 Agent `0c6e2d4e436bfa8f16bb9b51090eff1b79038d8c9ffa541a7e86465b73ffb59e`、Installer `dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad`、Mihomo `19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa`、Recovery `a9b1ab4a944f6a1aaae60d4757ec0c8797fb6278f731180412f7052ddba600be` 的原字节；没有将它们的实际 dev/unknown 或原 Recovery buildinfo 改称新 Controller 的构建身份。来源、源包和各阶段 recipe 均保留。Node 源包与 service 源包分别记录其构建时的生成脚本快照；顶层 `source/` 另保留最终完整组装脚本/入口模板，以免后续交接完善被误称为 earlier binary 的源码变动。

Node 新签名索引为 `34c28ea772faf981a1baba42322b77626d19cc32ad2519824f70653cc22693a1`；Recovery 新索引为 `35669e2831ff5d1b3f5df06e2b20a8fe70ccb1a88897be4c073046e214a3e262`。服务适配器由现有 service 图冻结后，仅替换三份绑定源文件的角色/key/index/manifest/profile 常量，运行测试与 vet 后重建。原系统服务模板及 bootstrap 字节复用；介质入口按同样独立指纹复制/执行模式，使用调用者 TMPDIR 做原生 service 暂存。

## 恢复组合不能沿用旧验收

此前恢复 QA 的 Controller 为 `9e6b5fa3…`，本批为 `131c166c…`。即使 Agent/Recovery 字节相同，新 Node 索引和 Controller 绑定都不同，旧通过结果仅是实现/来源基线。新的匹配交接是 `/root/meshstrata/.local/b16-schema15-recovery-handoff.json`，通过原只读 preflight 的完整签名、源包、001–015和角色核对。

本批 `media.sh recovery` 固定新 Node 包、key和实际 Controller 指纹；调用者不能覆盖这些参数。Recovery manifest 重新绑定新 Node 索引，service 也固定该新 Recovery 索引。普通 `svc backup/restore` 继续要求本 profile 自身的安装/所有权标记；没有为旧服务增加接管或跳过验证。

## 已执行检查

精确日志/结果及 SHA256 均列于总交接：

- 前端共享检查、双语、数据契约（含 cd9af68 启动 slog 兼容）、类型检查及一次干净 Vite 构建通过。
- 新 service 图的 Go test/vet/build 通过；所有可执行角色静态 ELF，无动态解释器。
- 6组 producer 静态检查：完整正式签名/角色、顶层开发签名、systemd/OpenRC both 参数、OpenRC低监听拒绝而Ubuntu合法情况保留、固定pin覆盖拒绝、前端源码/全部资产一致。check-input不是平台安装。
- 新网络命名空间中的真实 Controller 普通 HTTPS/CLI：实际 PID/exe 与新 hash 相同，151个 served 资产逐字节一致；新 profile 控制台状态自然产生并消费 debug 后，经本批公开恢复入口完成冷备和空目标恢复，控制文件保持、流文件排除、旧会话失效、登录/目录保持、原 debug 请求重放不续期，恢复后151资产再次一致。原 schema12 profile 在建目标前拒绝新归档。
- 实际冻结 bootstrap 与公开 `media.sh node --verify-only` 在自有 mount namespace、OpenSSL不可用及私有/tmp中执行：缺失/错误 Installer 指纹均退出1，正确指纹退出0，公开入口退出0。没有把这个分支算作真实 Alpine 安装。
- 流式核对真实导出 tar：205个成员、144,854,667字节文件内容，安全相对路径、仅目录/普通文件，每个文件与冻结介质一致；没有再复制整个介质。

旧介质、原恢复QA候选、旧源包/结果均保留；没有修改宿主生产服务，没有 push、commit或暂存。实际构建只生成一次新前端、一次 Controller、一次 service，Agent/Installer/Mihomo/Recovery不重建。构建与 runtime scratch 位于专用512MiB可执行tmpfs，保留该挂载供后续验收；只分发归档或 `media/`，**不要复制父目录的 private/work**。

## 独立验收下一步与首断点

先独立认可本批 key/入口/索引/工具完整指纹，实际解包到新安全目录，执行 verify。普通 Ubuntu/systemd、Alpine/OpenRC 各以新空状态走 `svc install --role both`：首次隐藏输入管理员口令，首阶段若退出3应提示 node_setup_required；正常页面生成同一计划/一次性输入，再续办 Node、apply和当前ready。首个尚未覆盖断点是**该新 service/profile 的原生双角色安装**，不是旧介质已验的安装结果。

随后检查正常中文/英文入口、cd9af68 startup报告兼容、离线/旧 Agent、显式资源/Usage/Logs、B13元数据持久化。新 profile 的真实 Agent V2 only与Controller+Agent冷备恢复也需独立补验；本批producer只做了新 Controller-only 的匹配恢复，未冒充旧完整Agent结果。受控定位，不调用外部IPinfo；不重跑广泛转发/B18或宣称公网T04。

构建复跑使用 [生成器](../../scripts/release/package-schema15-media.py) 的 `roles → service → finish` 三个不可覆盖阶段，前置是新可执行工作挂载、专属 cache/scratch/runtime及使用既有 `build-log-policy-ui.sh` 输出的一份干净 frontend；不要在已冻目录重建。检查入口为 [check.py](../../scripts/release/schema15-media/check.py)（`--runtime`要求自己的netns）与 [noopenssl.py](../../scripts/release/schema15-media/noopenssl.py)（要求自己的mount namespace并实际无OpenSSL）。恢复生成脚本仍由原负责人维护，本批没有编辑。
