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

准备 Python 3.8 或更新版本、可信证书链和 PEM 私钥。管理地址可直接使用 Controller 的公网 IPv4。使用 IPv4 时，证书的 IP SAN 须包含该地址。Controller 本机、浏览器和子机均须能访问管理地址。Canary 由管理员提供，填写子机可访问并获准使用的 TCP 回显服务的数字 IP 和端口。线路验证会向 Canary 发送随机字节并核对回包，服务须原样返回收到的字节。

| 连接 | 快速部署使用的端口和协议 |
| --- | --- |
| 管理 API、订阅和安装包下载 | TCP 8443 上的 HTTPS。 |
| Agent 到 Controller | TCP 8444 上的节点接口。首次入网使用 HTTPS。续证、取配置包和上报估算用量使用双向认证 HTTPS，长连接使用 WSS 和 mTLS。 |
| Mihomo 客户端到节点、节点间转发 | 线路配置分配的端口。快速部署线路使用 VLESS + REALITY/Vision over TCP。 |
| Mihomo 到业务 DNS 上游 | 生成的订阅配置使用 DoH，向所配置的 DNS 上游发起 HTTPS 请求。 |

子机需能访问 Controller 的两个端口。客户端需能访问订阅地址和所选线路的入口端口。网站域名、DNS 和访问代理配置由部署方管理。

```sh
./quick-controller.py init \
  --directory "$PWD/controller-data" \
  --host 203.0.113.10 \
  --tls-cert /path/to/fullchain.pem \
  --tls-key /path/to/privkey.pem \
  --canary APPROVED_IP:PORT

./quick-controller.py start --directory "$PWD/controller-data"
```

把示例 IP、路径与 Canary 替换为实际值。使用私有 CA 时传入 `--web-ca /path/to/ca.pem`，并让浏览器、子机和使用订阅链接的客户端信任同一 CA。默认使用首装机的系统 CA 包。节点控制端口使用 Controller 单独签发的 mTLS 证书。可用 `--https-port`、`--control-port`、`--control-host` 和 `--listen-ip` 自定义。选择低于 1024 的监听端口时，运行账户须有绑定该端口的权限。

`init` 要求新的数据目录，提示输入首个管理员用户名及密码，通过可信 HTTPS 完成初始化后退出。用户名为 1–64 个英文字母、数字、`.`、`_` 或 `-`，密码为 12–1024 字节。非交互部署可传 `--admin-file /path/to/private-admin.json`，文件须归当前账号所有、权限为 0600，内容是含 `username` 和 `password` 的 JSON。初始化失败且已生成 `controller.json` 时，先解决报错显示的问题，再在首次生成凭据后的 30 分钟内、Controller 停止时，用 `./quick-controller.py initialize-admin --directory "$PWD/controller-data"` 重试。

`start` 在前台运行。按 Ctrl+C 停止，再执行同一条 `start` 命令即可重启并保留数据。保存 `controller-data`，其中包括 SQLite、密钥和 TLS 文件。使用脚本时，保持安装目录和数据目录的位置。用浏览器打开实际的管理地址，例如 `https://203.0.113.10:8443`，以刚创建的管理员登录。

## 安装子机

1. 在「节点」创建直连节点。在设置页确认目标平台、端口池、DNS、Canary 和协议对应的配置。计划使用组合连接时，先注册出口节点，再把它添加到入口节点的「允许的下一跳节点」。生成当前安装计划及入网凭据。
2. 在「在线安装」填写从子机访问 Controller 管理 HTTPS 的数字 IPv4 地址和端口，用于保护该管理连接。点击「复制一键安装命令」并在全新的 Linux amd64 子机上执行。Ubuntu 使用 sudo，Alpine 使用 root。子机需有 `curl`、`tar` 和 `sha256sum`，并信任管理 HTTPS 证书。
3. 命令含有效期最长五分钟的一次性领取码，请在私密终端执行且避免保存历史。命令过期时在页面重新生成。安装后回到设置页刷新，检查并应用安装报告，等待当前状态为 ready。

## 生成 Mihomo 配置与链接

1. 在「线路」新建或编辑。选「直连 · 单节点」用于单节点接入，或选「组合连接 · 入口 → 出口」并选两个不同节点。组合连接的入口安装计划须允许所选出口，随后按页面检查并发布线路。已应用安装报告、仍显示就绪的节点可以同时作为直连节点和组合线路的出口。安装计划的 30 分钟有效期用于安装、上传报告和首次应用。
2. 在「订阅」创建订阅，引用已发布线路。等待同步确认后，在订阅详情点击「下载 Mihomo 配置」或「复制 URL」。
3. 在 Mihomo 客户端导入 YAML 文件，或添加 HTTPS 订阅 URL。两者均含访问权限，请私下传递。

## 从当前源码构建候选包

使用 Python 3.11 或更新版本及 OpenSSL。运行 `make web-build` 后，提供已锁定的 Linux amd64 Mihomo 和保存在私有目录中的 Ed25519 签名密钥。构建脚本会验证节点包，再将节点归档、公钥和安装器的 SHA-256 固定到外层 Controller。

```sh
python3 scripts/release/package-quickstart.py \
  --version v0.1.0-rc.2 \
  --mihomo /path/to/mihomo \
  --signing-key /private/release-key.pem \
  --output /path/to/meshstrata-quickstart-v0.1.0-rc.2-linux-amd64.tar.gz
```

`make quickstart` 继续从已审核的 B16 Node 角色构建早期 Quickstart 包。
