# Q1-B 离线安装器独立验收

本目录交付实际验收脚本、结果和复核命令；安装使用说明在
`installer/README.md`，页面合同在
`/root/meshstrata/.local/i04-batch2-installer-contract.md`。

最终离线目录：`/root/meshstrata/.local/i04-batch2-release/linux-amd64/`。
可转移归档：`/root/meshstrata/.local/i04-batch2-release/meshstrata-node-linux-amd64.tar.gz`
（52,556,733 字节，SHA256
`5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8`）。
归档只有固定包文件和公开审核公钥，未包含输入、token、CA私钥或签名私钥。

构建基线 `5017722fda7b5f7b6623829da21b4ca62a2570aa`，实际版本
`5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.f871c6a30fe3ab1c`。
835 个实际构建输入逐文件锁定，含当前 Go/SQL、嵌入 UI、安装器/服务模板、
打包脚本及现有版本锁。没有把工作树产物标成干净 HEAD，也没有把嵌入 UI
冒称为本批重新编译的前端。三份二进制从签名源码快照逐字节重建相同。

以下是**只读且可直接执行**的复核命令。这里的公钥及安装器 hash 是本批
本地审核材料，需由操作者通过认可的独立渠道批准；包自带公钥不自证受信，
不宣称存在生产发布公钥：

```sh
sh /root/meshstrata/.local/i04-batch2-release/linux-amd64/install.sh --trust-key /root/meshstrata/.local/i04-batch2-release/linux-amd64/review-key.pub --trust-key-sha256 19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189 --installer-sha256 303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d --verify-only
python3 scripts/integration/i04q1b/package_check.py --package .local/i04-batch2-release/linux-amd64 --output .local/i04q1b/independent-review.json
```

第二条无需私钥，验证 bootstrap/Go verifier、篡改/路径边界和静态 ELF，
并从包内 `source.tar.gz`/`source-files.json` 使用现有 Go 缓存、
`-mod=readonly`、`GOPROXY=off` 重建三个二进制并比对字节。
可选 `--signing-key <本地测试审核私钥>` 增加合法签名但错误平台/元数据/
路径的故障注入。完整 18 项已经通过；不需要给独立验收者提供私钥。

实际组件命令：

```sh
GOMAXPROCS=2 CGO_ENABLED=0 GOCACHE=/root/meshstrata/.local/cache/go GOTMPDIR=/root/meshstrata/.local/cache/go-tmp go test -p 2 ./installer/... ./agent/internal/agent ./agent/internal/control ./agent/internal/runtime ./internal/config
GOMAXPROCS=2 CGO_ENABLED=0 GOCACHE=/root/meshstrata/.local/cache/go GOTMPDIR=/root/meshstrata/.local/cache/go-tmp go vet -p 2 ./installer/...
```

接口库存和现有 runtime 测试需要 socket/netlink 权限；沙箱拒绝时已通过
正常工具审批运行，没有绕过或把被拒绝的首次运行记为通过。

`boot-rootfs.sh`、`init-rootfs.sh` 使用本批自有根目录、PID/network/mount/
cgroup namespace、独立 `/run` 和只读 sysctl。`instance.py` 同时核对自有
根路径、标记、专属 cgroup 和 namespace PID1，拒绝主机 PID1。
`local.py` 在相同私有网络内启动自有 Controller/SQLite/mTLS/目标，实际调用
离线入口，再经现有 setup/apply/观察取得当前 ready。
Ubuntu 24.04.3/systemd 255.4、Alpine 3.22.2/OpenRC 0.62.6 分别通过。
最终 Alpine 只具备标准 OpenRC/account/BusyBox 工具，没有 OpenSSL、Python
或编译器；bootstrap 先核对独立安装器 hash，再由受信 Go 验签后读 stdin。

最终结果是 Ubuntu 23 项、Alpine 13 项。均覆盖外来服务/数据拒绝、干净或
正常恢复安装、已消费 token/空 token 身份复用、非私有 stdin 文件拒绝、
真实报告与 apply 分离、当前 ready、服务 stop/start/restart 后同身份/材料
恢复、已有 listener 时重复安装，以及真实重签后 stale 撤销 ready。
Ubuntu 另实际中断九个持久阶段，逐段复用身份/REALITY/运行时钥匙；公共
outbox 中断后先在 Controller 离线时启动普通服务，再普通重启 Controller，
精确同一 report 获得 receipt。没有自动重写 revision/CAS。
`override-check.py` 另验证 systemd drop-in/OpenRC conf.d 均被拒绝，保留原
覆盖、配置与身份/材料。`service-proof.py` 记录真实 init 状态、专用用户、
实际二进制 hash、权限及离线普通服务健康，随后停止服务。

所有最终明细、服务证明、包检查及组件日志摘要见 `evidence.json`。
原始私有输入/日志/失败实例在 `.local/i04q1b/` 保留，不进入公开交付。
`teardown.py` 已验证产品进程停止、停止仅自有 namespace PID1 并移除空的
测试 cgroup，完整保留身份/数据；不把工具收尾当成 Controller 业务 cleanup
receipt。此前包解码/目录布局失败、沙箱权限拒绝与隔离启动失败均保留，
没有改写成 pass。

已知边界：本批为 Linux amd64，实际运行是两个发行版用户空间的独立
namespace，**共享宿主 Linux 7.0 内核，不是 VM/裸机或 T04 多机验收**。
state 文件系统需支持 Linux user xattr。Alpine 当前服务不自动授予低端口
能力，因此明确拒绝 pool_first<1024；Ubuntu 仅授予 CAP_NET_BIND_SERVICE。
未验证公网/NAT、真实国内网络、主机 TUN、多架构、在线分发或自动升级。
正式服务不更改通用 Mihomo、网络接口、防火墙或既有身份。
页面仍需实现受限输入下载/命令呈现和现有 setup API 的报告/apply/ready
接线；capabilities 安装器/journey 门禁仍保持 unavailable，由唯一集成写者
在页面与专门验收完成后处理。本批不宣称完整快速安装页面旅程已上线。
