# Meshstrata 快速部署

## 首装 Controller

将 `meshstrata-quickstart-linux-amd64.tar.gz` 和同名 `.sha256` 文件一起复制到 Linux amd64 主机。从可信渠道取得校验值，在存放归档的目录运行：

```sh
sha256sum -c meshstrata-quickstart-linux-amd64.tar.gz.sha256
tar -xzf meshstrata-quickstart-linux-amd64.tar.gz
cd quickstart
sha256sum -c SHA256SUMS
```

也可直接复制完整的 `bin/quickstart/`。始终把 `meshstrata-node.tar.gz` 与 `meshstrata-controller` 放在同一目录。

准备 Python 3.8 或更新版本、管理域名的可信证书链和 PEM 私钥。让 Controller 本机、浏览器和子机都能解析并访问管理域名。默认监听 TCP 8443（管理和订阅）与 8444（节点控制）。两个端口须从子机可达。Canary 由管理员提供，填写子机可访问并允许探测的数字 IP 和 TCP 端口。

```sh
./quick-controller.py init \
  --directory "$PWD/controller-data" \
  --host controller.example.com \
  --tls-cert /path/to/fullchain.pem \
  --tls-key /path/to/privkey.pem \
  --canary APPROVED_IP:PORT

./quick-controller.py start --directory "$PWD/controller-data"
```

把示例域名、路径与 Canary 替换为实际值。使用 `--web-ca /path/to/ca.pem` 导入私有 HTTPS CA，并让浏览器和子机系统信任同一 CA。默认使用首装机的系统 CA 包。节点控制端口使用 Controller 单独签发的 mTLS 证书。可用 `--https-port`、`--control-port`、`--control-host` 和 `--listen-ip` 自定义。选择低于 1024 的监听端口时，运行账户须有绑定该端口的权限。

`init` 要求新的数据目录，提示输入首个管理员用户名及密码，通过可信 HTTPS 完成初始化后退出。用户名为 1–64 个英文字母、数字、`.`、`_` 或 `-`，密码为 12–1024 字节。非交互部署可传 `--admin-file /path/to/private-admin.json`，文件须归当前账号所有、权限为 0600，内容是含 `username` 和 `password` 的 JSON。初始化失败且已生成 `controller.json` 时，先解决报错显示的问题，再在首次生成凭据后的 30 分钟内、Controller 停止时，用 `./quick-controller.py initialize-admin --directory "$PWD/controller-data"` 重试。

`start` 在前台运行。按 Ctrl+C 停止，再执行同一条 `start` 命令即可重启并保留数据。保存 `controller-data`，其中包括 SQLite、密钥和 TLS 文件。使用脚本时，保持安装目录和数据目录的位置。用浏览器打开 `https://controller.example.com:8443`，以刚创建的管理员登录。

## 安装子机

1. 在「节点」创建直连节点。在设置页确认目标平台、端口池、DNS、Canary 和协议对应的配置。计划使用组合连接时，先注册出口节点，再把它添加到入口节点的「允许的下一跳节点」。生成当前安装计划及入网凭据。
2. 在「在线安装」填写从子机访问 Controller 管理 HTTPS 的数字 IPv4 地址和端口，用于保护该管理连接。点击「复制一键安装命令」并在全新的 Linux amd64 子机上执行。Ubuntu 使用 sudo，Alpine 使用 root。子机需有 `curl`、`tar` 和 `sha256sum`，并信任管理 HTTPS 证书。
3. 命令含有效期最长五分钟的一次性领取码，请在私密终端执行且避免保存历史。命令过期时在页面重新生成。安装后回到设置页刷新，检查并应用安装报告，等待当前状态为 ready。

## 生成 Mihomo 配置与链接

1. 在「线路」新建或编辑。选「直连 · 单节点」用于单节点接入，或选「组合连接 · 入口 → 出口」并选两个不同节点。组合连接的入口安装计划须允许所选出口，随后按页面检查并发布线路。已应用安装报告、仍显示就绪的节点可以同时作为直连节点和组合线路的出口。安装计划的 30 分钟有效期用于安装、上传报告和首次应用。
2. 在「订阅」创建订阅，引用已发布线路。等待同步确认后，在订阅详情点击「下载 Mihomo 配置」或「复制 URL」。
3. 在 Mihomo 客户端导入 YAML 文件，或添加 HTTPS 订阅 URL。两者均含访问权限，请私下传递。

仓库维护者可运行 `make quickstart` 构建并打包。首次打包需要已审核 B16 Node 角色目录，`scripts/release/quick-node.sh` 从该目录生成摘要固定的节点归档。
