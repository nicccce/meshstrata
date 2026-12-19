# Meshstrata 快速部署

## 首装 Controller

将 Quickstart 的 `.tar.gz` 和同名 `.sha256` 文件一起复制到 Linux amd64 主机。从可信渠道取得校验值，在存放归档的目录执行以下命令。把 `archive` 设为实际归档名。

```sh
archive=meshstrata-quickstart-linux-amd64.tar.gz
sha256sum -c "$archive.sha256"
tar -xzf "$archive"
cd quickstart
sha256sum -c SHA256SUMS
```

也可直接复制完整的 `bin/quickstart/`。始终把 `meshstrata-node.tar.gz` 与 `meshstrata-controller` 放在同一目录。

准备 Python 3.8 或更新版本、可信的 HTTPS 完整证书链和未加密的 PEM 私钥。推荐由同机 Nginx 公开提供管理页面、订阅和安装包下载。准备一个证书覆盖的 DNS 域名，例如 `controller.example.com`，并将它的 A 记录指向 Nginx 的公网 IPv4。向导会根据节点控制域名解析 Controller 的 IPv4，自动配置内置检测服务。地址有多个或尚未解析时，按提示选择节点能够直达的 IPv4，也可以传入 `--setup-ip` 指定。

| 连接 | 快速部署使用的端口和协议 |
| --- | --- |
| 浏览器、订阅客户端和子机安装器到 Nginx | 公网 TCP 443 上的 HTTPS。 |
| Nginx 到 Controller 管理接口 | 同机 `127.0.0.1:8443` 上的 HTTPS，Nginx 验证上游证书。 |
| Agent 到 Controller | 直达 TCP 8444。首次入网使用 HTTPS。续证、取配置包和上报估算用量使用双向认证 HTTPS，长连接使用 WSS 和 mTLS。 |
| 节点到 Controller 内置检测服务 | 直达 TCP 8445。提供独立的 TLS 目标和定长回显检测，只需允许节点访问。 |
| Mihomo 客户端到节点、节点间转发 | 线路配置分配的端口。快速部署线路使用 VLESS + REALITY/Vision over TCP。 |
| Mihomo 到业务 DNS 上游 | 生成的订阅配置使用 DoH，向所配置的 DNS 上游发起 HTTPS 请求。 |

子机需要访问管理 HTTPS 的 443、节点控制的 8444 和内置检测的 8445。如果管理域名经过前置代理，给节点控制配置一个能直达 Controller 的域名或 IPv4 地址。订阅客户端需要访问管理域名和所选线路的入口端口。部署方在相应主机和网络防火墙上放行这些端口。

### 用安装向导配置 Nginx

```sh
./quick-controller.py setup
```

选择默认的 `nginx`，填写域名、证书和首个管理员凭据。向导默认在当前目录创建 `controller-data`。管理员用户名为 1–64 个英文字母、数字、`.`、`_` 或 `-`，密码为 12–1024 字节，由终端隐藏输入。

脚本通过本机回环 HTTPS 验证证书并创建管理员，随后退出临时运行的 Controller。此步骤可以在启用 Nginx、发布 DNS 之前完成。生成的 `controller-data/meshstrata-nginx.conf` 保留公网域名作为上游请求的 Host，管理 API 和订阅链接以 `https://controller.example.com` 为对外地址。它引用你提供的证书、私钥和信任包路径。

安装带 TLS 1.3 支持的 Nginx 后，将生成的配置放进 Nginx 的 `http` 配置所包含的目录。以下命令适用于使用 systemd 且包含 `/etc/nginx/conf.d/*.conf` 的系统。已有同域名站点时，把生成配置合并到对应站点。按顺序执行，先确认配置检查通过，再启用并加载站点。

```sh
sudo install -m 0644 controller-data/meshstrata-nginx.conf /etc/nginx/conf.d/meshstrata.conf
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
./quick-controller.py start --directory "$PWD/controller-data"
```

从另一个终端运行 `curl --fail --show-error https://controller.example.com/readyz` 验证 HTTPS，再用浏览器访问该域名并登录。使用私有 CA 时，验证命令加 `--cacert /path/to/ca.pem`，浏览器、子机和订阅客户端也须信任该 CA。子机安装页面会尽量预填管理端点。请核对它是否为子机可访问的 Nginx IPv4 和端口 443，安装命令仍以管理域名请求 HTTPS。

### 命令行首装、重试和重启

脚本化部署可以使用以下参数配置相同的 Nginx 拓扑。将示例域名和路径替换为实际值。

```sh
./quick-controller.py init \
  --mode nginx \
  --directory "$PWD/controller-data" \
  --host controller.example.com \
  --tls-cert /path/to/fullchain.pem \
  --tls-key /path/to/privkey.pem \
  --admin-file /private/admin.json
```

`--admin-file` 须归运行账户所有，权限为 0600，内容为含 `username` 和 `password` 的 JSON。交互终端可以省略此参数。使用私有 CA 时传入 `--web-ca /path/to/ca.pem`。脚本默认使用首装机的系统 CA 包。节点控制使用 Controller 单独签发的 mTLS 证书。可以用 `--control-host` 指定直达节点控制监听器的域名或 IPv4，用 `--control-port` 调整节点控制端口。

直接 HTTPS 仍可使用。省略 `--mode nginx`，把 `--host` 设为证书覆盖的公网 DNS 域名或 IPv4。以下以 IPv4 为例。

```sh
./quick-controller.py init \
  --directory "$PWD/controller-data" \
  --host 203.0.113.10 \
  --tls-cert /path/to/fullchain.pem \
  --tls-key /path/to/privkey.pem

./quick-controller.py start --directory "$PWD/controller-data"
```

将示例 IP 和路径替换为实际值。仅有 IP 证书时缺少可用的 SNI 域名，需要在节点的高级网络选项中另选 TLS 站点。证书的 IP SAN 须包含实际地址。Controller 本机、浏览器和子机须能访问实际的管理地址，例如 `https://203.0.113.10:8443`。可用 `--https-port`、`--control-port`、`--control-host` 和 `--listen-ip` 自定义。选择低于 1024 的监听端口时，运行账户须有绑定该端口的权限。

每次首装需使用新的数据目录。初始化失败且已生成 `controller.json` 时，解决报错显示的问题，在首次生成凭据后的 30 分钟内停下 Controller，然后执行 `./quick-controller.py initialize-admin --directory "$PWD/controller-data"` 重试。

`start` 在前台运行。按 Ctrl+C 停止，再执行同一条 `start` 命令即可重启并保留数据。保存 `controller-data`，其中包括 SQLite、密钥和 TLS 文件。保持安装目录和数据目录的位置。证书续期时，更新 Nginx 引用的证书及私钥，也更新数据目录内 `keys/web-cert.pem` 和 `keys/web-key.pem` 的副本并保留私有权限，然后重启 Controller，检查并重载 Nginx。

### 已安装早期版本的服务器

用原运行账户停止旧 Controller，备份整个原数据目录。将新版解压到独立目录，保留旧目录和数据的原路径。进入新版 `quickstart` 后执行以下命令，将第一行换成原数据目录的绝对路径。已启用内置检测的服务器跳过 `enable-defaults`。

```sh
DATA=/path/to/old/quickstart/controller-data
./quick-controller.py enable-defaults --directory "$DATA"
./quick-controller.py start --directory "$DATA"
```

`enable-defaults` 只执行一次，会校验新配置，将原配置备份为 `controller.json.before-defaults`，保留现有检测地址并将内置地址置于首位。普通重启只使用 `start`。原管理员、证书和数据库继续使用。旧节点不会自动切换检测目标，请保留其外部回显服务。若要改用已占用的端口以外的端口，使用 `--setup-port` 指定，并在防火墙上允许节点访问。

## 安装子机

1. 在「节点」点击「添加节点」。系统推荐节点名，只需填接入地址。管理地址默认复用接入地址，可在高级选项中单独指定。
2. 核对平台和对外 IPv4，确认配置后生成安装计划。默认使用 Cloudflare DNS 和独立检测端口的 TLS 服务。管理域名用作 SNI，客户端可见。若要更换，可在高级网络选项中输入自有 TLS 站点域名并点击「解析域名并填入目标」，核对解析的 IP 和端口。使用中转线路时，先注册出口节点。安装入口节点时展开「允许中转到其他节点」，勾选出口节点。
3. 在「在线安装」核对管理端点。使用 Nginx 时填写其对外 IPv4 和 443。点击「复制安装命令」，在全新的 Linux amd64 子机上执行。Ubuntu 使用 sudo，Alpine 使用 root。子机需要 `curl`、`tar` 和 `sha256sum`，并信任管理 HTTPS 证书。命令含有效期最长五分钟的一次性领取码，请在私密终端执行，过期后重新复制。
4. 回到节点页面点击「检查安装报告」，核对后点击「应用报告」，再点击「检查节点就绪状态」。

## 卸载与移除节点

先迁移使用该节点的线路，然后在节点详情展开「卸载与移除节点」。在节点主机执行预览命令，核对清单后再卸载。普通卸载保留配置和身份，勾选「同时清空节点配置和数据」会在命令中加入 `--purge`。如需撤销该节点的入网凭据和证书，再从 Controller 移除节点。旧版节点和完整命令见[节点卸载指南](NODE-UNINSTALL.md)。

## 生成 Mihomo 配置与链接

- **单节点直连**　选择一个就绪节点，保留「使用节点自身网络」，点击「创建并发布」。线路名、接入协议和端口从节点配置生成。快速安装只提供 VLESS + REALITY，端口为 0 时由系统分配。
- **双节点中转 A → B**　先注册 B，再在 A 的安装配置中授权 B。新建线路，选「中转线路」，入口选 A，出口选 B。客户端连接 A，网站看到 B 的出口地址。确认 A 能访问 B 的监听端口。
- **多节点中转 A → B → C**　安装时从 C 开始，B 授权 C，A 授权 B。创建线路时先选 A 和 C，再点击「插入中转节点」选择 B。系统按最终顺序逐段校验授权，整条线路最多 8 个节点。已部署节点需要调整授权时，先迁移相关线路，解除引用并等待监听清理，再重新部署。
- **出口方式**　默认复用最后一个节点的网络，无需手动创建目标和策略。仅在需要已有策略或外部代理时选择「自定义出口」。历史同名配置可通过名称旁的短编号区分。
- **发布**　点击「创建并发布」后自动检查线路。有警告时确认后继续，有阻止项时修改草稿再发布。待发布任务成功后创建订阅。安装计划的 30 分钟有效期用于安装、上传报告和首次应用。

### 选择线路并导入客户端

1. 在「客户端配置 → 订阅」点击「创建配置」，勾选一条或多条已发布线路。新配置默认有效期 30 天。
2. 默认使用「日常分流」。可以展开「查看、粘贴或修改规则」自定义，也可以选择之前在「规则配置」中保存的规则。使用模板时，保存会先创建同名规则，再创建订阅。
3. 点「创建配置并生成订阅」。页面自动跟踪同步状态，确认后可预览分组和规则、复制 HTTPS 订阅链接或下载完整配置。文件和链接都含访问权限，请私下传递。
4. 在 Mihomo 中导入配置，选择**规则模式**。默认仅监听本机 `127.0.0.1:7890`，在客户端启用系统代理，或给应用设置对应的 HTTP/SOCKS 代理。需要接管系统流量时，可在配置页选择 TUN，并授予客户端虚拟网卡权限。当前使用 IPv4，订阅默认不代理应用 UDP。

使用本轮源码构建的版本可在首次部署时加 `--udp-probe`，然后在线路和 TUN 订阅上分别启用业务 UDP。已有部署、端口限制和手动准备 TUIC v5 或 AnyTLS 的步骤见[协议与 UDP 转发指南](PROTOCOLS-UDP.md)。

新配置默认启用自动选择。`All-Proxies` 提供以下选项。

| 选项 | 作用 |
| --- | --- |
| 自动选择 | 每 300 秒通过所选线路请求 `https://www.gstatic.com/generate_204`，按延迟选路，容差 50 毫秒。 |
| 故障转移 | 按选中顺序使用可用线路。自动选择和故障转移都只包含已选线路。 |
| DIRECT | 用户手动让发往此组的请求直连。 |
| 线路名 | 固定走该线路。重名时附加标识。 |

### 编辑分流和 DNS

日常分流包含局域网、常用国内网站和 `.cn` 直连规则，部分广告域名会被拒绝，其他请求走代理。此模板无需额外的地理数据库。要按国家或地区匹配，请选择 Geo 模板并确保客户端有对应的 GeoSite 和 GeoIP 数据。

规则按顺序匹配，首条命中生效，唯一的 `MATCH` 作为兜底。下例让指定子域名走代理，其余同后缀网站直连。

```yaml
rules:
  - DOMAIN,app.example.com,PROXY
  - DOMAIN-SUFFIX,example.com,DIRECT
  - DOMAIN-KEYWORD,adservice,REJECT
  - IP-CIDR,192.168.0.0/16,DIRECT,no-resolve
  - MATCH,PROXY
```

`PROXY` 对应 `All-Proxies`。仅代理指定网站时改用 `MATCH,DIRECT`。粘贴包含独立 `rules:` 列表的完整配置时，编辑器提取规则并将兜底代理组映射为 `PROXY`，请核对其他自定义组。域名集可在「规则配置」中选择并插入 `RULE-SET`。

「DNS 设置」中，启动解析与代理主机名默认直连 `223.5.5.5` 和 `119.29.29.29`。直连域名使用阿里和腾讯的 DoH，代理域名通过对应线路组访问 Cloudflare DoH。可改为自己的 HTTPS 或 TLS 解析器。域名规则决定查询走向，IP、端口和协议条件无法预先确定 DNS 出口。`no-resolve` 表示只检查已知 IP。应用自带的加密 DNS 可能绕过客户端 DNS。

已有订阅保留原规则版本。修改规则后，在订阅详情点「更换或更新规则」并确认新版本，再在客户端刷新原链接。旧订阅可通过「编辑」打开自动选择，按需恢复推荐 DNS 后保存。

## 从当前源码构建版本包

使用 Python 3.11 或更新版本及 OpenSSL。运行 `make web-build` 后，提供已锁定的 Linux amd64 Mihomo 和保存在私有目录中的 Ed25519 签名密钥。构建脚本会验证节点包，再将节点归档、公钥和安装器的 SHA-256 固定到外层 Controller。

```sh
python3 scripts/release/package-quickstart.py \
  --version "${VERSION:?请先指定要构建的版本号}" \
  --mihomo /path/to/mihomo \
  --signing-key /private/release-key.pem \
  --output "/path/to/meshstrata-quickstart-${VERSION}-linux-amd64.tar.gz"
```

`make quickstart` 继续从已审核的 B16 Node 角色构建早期 Quickstart 包。该节点包没有内置卸载命令，首装需显式指定 `--canary IP:端口`。使用外部 TCP 回显服务时，保留自定义 REALITY 目标和 SNI。
