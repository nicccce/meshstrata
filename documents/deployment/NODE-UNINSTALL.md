# 卸载 Linux 节点

在节点所在主机执行以下命令。新版签名节点包在安装时会写入本机维护命令，适用于 Ubuntu/systemd 和 Alpine/OpenRC 上由 Meshstrata 节点安装器管理的 Linux amd64 安装。

## 预览

```sh
sudo /etc/meshstrata-node/meshstrata-installer uninstall
```

预览验证本机安装记录，并列出该节点的服务、启动项和待删除的程序。预览清除配置和私钥的范围时，加上 `--purge`。

## 卸载程序并保留节点数据

```sh
sudo /etc/meshstrata-node/meshstrata-installer uninstall --confirm
```

安装器停止节点服务并移除受管的开机启动项、服务定义和节点程序，保留维护命令、专用服务账户、配置、身份、私钥和运行状态。

## 同时清除本机节点数据

```sh
sudo /etc/meshstrata-node/meshstrata-installer uninstall --purge --confirm
```

这会永久删除该节点的受管配置和信任文件、身份、私钥、日志及其他状态，并在验证后移除专用服务账户和组。可以在普通卸载后执行。以后重新部署时需要新的节点安装输入。Controller 上的节点记录和凭据管理独立于本机卸载。单独安装的 Controller 及其他节点服务继续运行。

安装器在发现不匹配的所有权标记、文件摘要、服务覆盖配置或不安全路径时会停止。若专用目录下存在未识别的内容，先检查报错路径再决定如何处理这些文件。

## 没有本机维护命令的既有安装

从可信渠道获取带卸载功能的新版节点包，解压到私有目录。在该目录中使用从可信渠道独立获取的发布摘要执行预览。替换下列命令中的两个摘要占位符。

```sh
sudo sh ./install.sh uninstall \
  --trust-key "$PWD/review-key.pub" \
  --trust-key-sha256 '<发布公钥文件的 SHA-256>' \
  --installer-sha256 '<安装器的 SHA-256>'
```

预览通过后可在命令末尾添加 `--confirm`，或者添加 `--purge --confirm`。安装器会同时验证新版签名包和旧节点现存的受管安装记录。
