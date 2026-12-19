# 协议与 UDP 转发

本文适用于包含迁移 019 的源码版本。升级前备份 Controller 数据库、配置和密钥，更新 Controller、Web 与相关 Agent 后再启用新功能。旧版签名包和已有线路不会自动获得新能力。快速安装仍准备 VLESS + REALITY，使用它就可以转发 UDP。

## 已有 VLESS 线路如何开通 UDP

1. **准备探测目标。** 新安装可运行 `./quick-controller.py setup --udp-probe`。已使用内置 TCP 检测的 Controller 可在停机后向原配置的 `secure` 对象添加 `"enable_udp_probe": true`，保留原有 `enable_v2`、`setup_listen_address` 和 `egress_probes`，检查配置后再启动。该选项默认关闭。内置服务在同一 IPv4 地址和端口增加 UDP 监听，默认端口为 8445。防火墙仅向参与测试的节点出口地址开放该端口的 TCP 和 UDP。
2. **检查 Agent。** 每个 Agent 的首个已批准 `egress_probes` 地址都要能从实际出口访问。使用外部探测服务时，在同一个数值 IP 和端口提供受控的 TCP、UDP 回显即可，无需打开内置监听。不要把 `--canary` 和 `--udp-probe` 一起传给安装命令。
3. **发布线路。** 在正式管理页选择直连节点和节点默认出口，勾选「转发业务 UDP」，保存并发布。页面会检查每跳端口类型。HTTP 出口不支持 UDP，自定义出口的 TCP 观测也不能证明 UDP 可用。
4. **更新订阅。** 选用刚发布的线路版本，选择 TUN 并勾选「代理业务 UDP」。所有选中版本都必须已开启，包括自动选择和故障转移的备选线路。已有订阅固定了旧版本时，先更新它引用的版本。若还要保留纯 TCP 线路，可放在另一份订阅里。
5. **等入口同步确认。** 在 Mihomo 导入或刷新完整配置并使用规则模式，给客户端授予 TUN 权限。可用已有的 UDP 应用验证实际网络。单跳线路发布时可能尚无用户入口，发布成功本身不能证明 UDP 已经可用。

### 关闭时会发生什么

- **关闭订阅开关**后刷新客户端。对于支持 UDP 的线路，完整配置按原顺序匹配 UDP 规则。原先发往代理的连接会被拒绝，明确匹配 `DIRECT` 的仍可直连，TCP 顺序不变。开启后仍尊重已有的 `REJECT` 规则，例如禁止 UDP/443 的规则。
- **关闭线路开关**并发布新版本，让订阅采用它，可在服务端限制业务 UDP。仅修改客户端偏好不会撤销入口权限。单独下载的 provider 只有代理节点，使用者需要自行配置分流规则。需要禁止某用户转发 UDP 时，请给它分配仅 TCP 的线路并清理原入口。
- **停用内置探测**前先迁移仍依赖它的线路。若探测目标不可达，后续应用和复验会失败。无须为了关闭某个订阅而关闭整个探测服务。

## 新增协议与端口

| 协议 | API 值 | 外层监听 | 节点准备 |
| --- | --- | --- | --- |
| TUIC v5 | `tuic` | UDP | TLS 证书和私钥，独立 UUID 与密码 |
| AnyTLS | `anytls` | TCP | TLS 证书和私钥，密码 |
| Hysteria 2 | `hysteria2` | UDP | TLS 证书和私钥 |
| Trojan | `trojan` | TCP | TLS 证书和私钥 |
| VLESS + REALITY | `vless` | TCP | REALITY 材料、目标和短 ID |
| Shadowsocks 2022 | `ss2022` | 关闭时 `tcp`，开启时 `tcp_udp` | 选择对应端口池和加密方式 |

外层监听决定节点防火墙需要放行的传输类型。即使只代理网页 TCP，TUIC 和 Hysteria 2 仍然要放行节点的 UDP 端口。AnyTLS 和 VLESS 可以在 TCP 上承载应用 UDP。表中的业务端口与 Controller 探测端口分开配置。

### 手动准备 TUIC v5 和 AnyTLS

按 [README 的 V2 普通运行流程](../../README.md#阶段三-v2-普通运行显式启用)配置手动管理的节点。下面的 Python 3 示例读取业务叶证书，生成两个端口池共用证书的公开配置。请根据实际情况调整绑定地址和端口范围，保存第一次输出以便两端复用，重复执行会生成新的引用。

```python
import hashlib, json, secrets, subprocess

def ref(kind):
    return kind + "_" + secrets.token_hex(16)

leaf = subprocess.check_output(["openssl", "x509", "-in", "leaf.pem", "-outform", "DER"])
cert = {"id": ref("material"), "purpose": "tls_certificate"}
key = {"id": ref("material"), "purpose": "tls_private_key"}
sockets = []
for protocol, transport, first in [("tuic", "udp", 24000), ("anytls", "tcp", 24100)]:
    # 顺序与 control.SocketSpec 一致，摘要只覆盖 spec。
    spec = {
        "tls_leaf_sha256": hashlib.sha256(leaf).hexdigest(),
        "address": "0.0.0.0", "requested_port": 0, "transport": transport,
        "certificate": cert, "private_key": key, "reality_key": None,
        "reality_destination": "", "server_names": [], "short_ids": []
    }
    data = json.dumps(spec, separators=(",", ":")).encode()
    pin = {"id": ref("socket"), "revision": 1, "digest": hashlib.sha256(data).hexdigest()}
    sockets.append({"protocol": protocol, "pin": pin, "spec": spec,
                    "pool_first": first, "pool_last": first + 49})
print(json.dumps({"materials": [cert, key], "sockets": sockets}, indent=2))
```

1. 将生成的 `materials` 合并到 Agent 的 `runtime.materials`，将 `sockets` 合并到 `runtime.provisioning.sockets`。保留在用的其他材料和端口池。通过 Agent 的 `import-materials` 在本机导入对应的非 CA 叶证书及私钥。私钥内容只留在节点上。
2. 用管理员会话向 `PUT /api/v1/nodes/{id}/preparation` 提交相同的完整 `sockets` 数组和已批准的 `dns`、`expected_revision`、`idempotency_key`。保存后等待 Agent 在当前修订上完成观测。
3. 在线路编辑器中选该节点和对应端口池，填写可达地址、拨号 IP 和证书对应的 SNI。Controller 为入口和内部连接分别生成凭据。证书变更时更新材料引用、叶证书摘要和端口配置修订，再发布线路。

## 验证与排查

Agent 通过实际入口发送 64 字节带标记的随机挑战。内置 UDP 服务只对长度和标记正确的请求返回 32 字节 SHA-256 摘要，每秒最多响应 128 次。Agent 核对来源地址、端口和内容，外部服务也可以原样回显。TCP 成功、UDP 超时或内容错误时，候选入口不会确认为可用。

若同步没有通过，先检查首个探测目标的 TCP 和 UDP 端口、出口防火墙以及节点外层监听，再核对证书摘要、SNI 和端口池。验证通过表示应用时这条路径可以传输探测数据。跨公网 NAT、不同客户端 TUN 权限、实际应用报文大小与网络变化仍需在部署环境确认。
