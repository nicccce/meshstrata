# Meshstrata v0.1.0-rc.2

面向 Linux amd64 的 Quickstart 预发行版，包含 Controller、一键入网所需的签名节点包及锁定的 Mihomo v1.19.33。

## 相比 rc.1

- 订阅详情可以显式采用新版线路。候选入口确认后，现有订阅链接返回新版配置。等待确认期间，原配置继续服务。
- 活动页按节点、订阅和线路显示过去 1 小时或 24 小时的估算流量。双跳用量从入口采样，界面标注缺测和短连接漏计。
- 已用最终归档完成公网 IPv4 管理登录、Ubuntu/systemd 在线安装和 mTLS 入网。Ubuntu 测试机运行 Controller 和隔离入口，另一台 Alpine 测试机运行出口 Agent。Mihomo 通过匿名订阅配置完成单跳和双跳 TCP 转发，停止和重启对应节点时分别验证了中断和恢复。

## 下载与部署

同时下载 `meshstrata-quickstart-v0.1.0-rc.2-linux-amd64.tar.gz` 和同名 `.sha256` 文件，在下载目录核对归档后解包。

```sh
sha256sum -c meshstrata-quickstart-v0.1.0-rc.2-linux-amd64.tar.gz.sha256
tar -xzf meshstrata-quickstart-v0.1.0-rc.2-linux-amd64.tar.gz
cd quickstart
sha256sum -c SHA256SUMS
```

Canary 使用各节点都能访问的 TCP 原样回显服务。管理、订阅和节点下载入口支持以带 IP SAN 的可信证书直接通过 IPv4 访问。完整参数见[部署指南](https://github.com/nicccce/meshstrata/blob/v0.1.0-rc.2/documents/deployment/QUICKSTART.md)。

已验收归档的 SHA-256 为 `b20a89e7618d518a9638e29863c0e2fcdda3eb6ae23190aa6e583e79e709ec56`。包内节点签名清单保留生成候选时的源码快照，摘要前缀为 `2d394ad8c1def30d`。后续文档补充记录了 TCP 回显要求及最终验收结果。[开发与验收记录](https://github.com/nicccce/meshstrata/blob/v0.1.0-rc.2/documents/Meshstrata_开发日志.md#2026-12-15rc2-快速部署候选)

本轮实测使用 Mihomo 显式代理。Alpine/OpenRC 在线安装及客户端系统 TUN/DNS 仍待验收。原位升级仍属于后续维护批次。

归档内包含上游原样 Mihomo 二进制。[Mihomo v1.19.33 上游发布](https://github.com/MetaCubeX/mihomo/releases/tag/v1.19.33) · [对应源码](https://github.com/MetaCubeX/mihomo/tree/v1.19.33)
