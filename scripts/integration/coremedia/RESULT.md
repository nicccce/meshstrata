# 固定候选离线介质：独立搬移验收

2026-12-02（Asia/Shanghai）。**本地限定范围通过**：同一签名候选在不同挂载名、没有原仓库/旧缓存/网络/私有签名目录的 Alpine 目标上，指南正式只读 verify 成功；错误角色归档被维护入口拒绝，已有完整介质保持不变。没有运行安装、恢复或流量矩阵。

## 输入、独立信任与实际产物

固定 profile `b16-egress-controller-v1`。实际 `media.sh` SHA256：
`baffa2123172e3804853721d5945e4e652dd2c9fd21cfb0a461efe954c684dc1`。
维护机入口 SHA256 `ab4266385dc8272c15c70f5c18e5ccbe4deaf79bf30da4f9e2c63c720e47a833`。

[approved-pins.json](approved-pins.json) 沿用此前独立验收公开记录中的三个原归档及公钥/入口/工具指纹；新 media.sh 的指纹由独立交接明确提供，并核对已审阅源码。QA 从三个已批准归档逐文件计算内容摘要，加上已审阅入口、中文指南与明确元数据 schema，独立推导出：

- `MEDIA.json`：`3b9d13651169d02919268773c38d82642b282cdf58c36f17c6c90e2179d42c8e`
- `SHA256SUMS`：`921744e7f21a4ab4050f1fe6135039f2df63034abd6ec4e6b0770dd7ea1ed149`

实际778文件、208,220,978字节与这份来源清单完全一致。没有额外复制三个外层归档；原签名树中的合法内层归档保持原样。上述两个文件仍是未签名搬运索引，信任由外部批准指纹及原签名验证建立，不将索引自证当作新签名。

## 搬移目标与正式命令

实际目标为 **Alpine Linux 3.22.2 amd64 运行时**：只读复用该发行版的静态系统目录，使用私有 PID/mount/net/UTS/IPC 命名空间，共享宿主内核，不是独立 VM。UID0 的有效 capabilities 已清零。目标没有 Python、Go、Node 或 OpenSSL CLI，环境仅提供 PATH/LANG。

原介质只读 bind 到 **`/media/qa-relocated-volume`**，没有建立硬链接或复制大型 payload。目标 PID1 自身已 chroot，`/proc/1/root` 不暴露宿主；确认 `/root/meshstrata`、原临时交付目录、旧 candidate/addon 路径均不存在。目标仅取得介质、普通运行时和 QA 的公开批准指纹，未挂载私有签名目录或维护机 handoff。

按介质指南先比较独立批准的入口和外层清单摘要，再执行：

```sh
cd /media/qa-relocated-volume
sh ./media.sh verify
```

退出 **0**；stderr为空，输出 `OFFLINE_MEDIA_VERIFIED profile=b16-egress-controller-v1`。实际返回原 B16 正式验证结果，以及服务适配器的 addon、Controller delta、product、recovery 验证全部 true；组合 Controller 指纹仍为 `ec73363b…`。历史 manifest 构建路径未改写，运行时按搬移后的相对布局验签。

挂载记录确认为 ro；目标网络命名空间独立、路由表为空。64份跟踪文件记录 **connect调用0次**。因此本次成功不依赖原路径、原缓存、网络或额外私有签名输入。含隔离设置及跟踪的正式验证阶段为 **23.42秒**，通过 runner 含独立清单重算为32.56秒，不是纯签名计算性能指标。

## 有判别力的负例与输出完整性

在维护机用**真实且已批准的 B16 归档**填入 `--controller-archive`，其他输入正确，`--destination` 指向**已有健康完整介质本身**。这验证存在成品时仍须检查本次输入，不能直接返回 already_ready。

结果：退出 **1**，`INPUT_ARCHIVE_UNTRUSTED`，耗时 **3.52秒**；没有创建新的 `.offline-media-stage-*`。完整介质778个文件的内容摘要、大小、权限和属主与前值一致，原输出未被污染。负例直接复用原文件，无错误归档大副本，也未改动原归档。

负例实际在私有 run2 执行。通过目标位于 run4；复用负例前核对合同、原介质清单、维护入口指纹完全相同，通过后再次核对介质。未为复用夹具重复安装/恢复/流量测试。

## 保留的夹具探针与收尾

保留 run1 对合法内层归档的误判、run2 chroot 后 Python ctypes 惰性导入失败、run3 外层 nodev 导致私有 `/dev/null` 不可用的记录。前两项在产品命令前修正；第三项通过自有正常 dev tmpfs 和执行前设备检查修正。介质及产品源码未改，错误探针不计作产品失败或通过，也不改写原始记录。

当前目标进程全部退出，网络命名空间无存活进程，私有执行暂存为空。所有原介质文件仍为单链接；无宿主服务操作，无大型 payload 副本。保留私有原始记录，公开仅选取 [evidence.json](evidence.json) 中的脱敏断言与指纹。

结论限于本次 Linux amd64/Alpine 运行时的逻辑搬移和正式只读验证，不延伸为物理介质运输、其他架构、安装/恢复或公网业务签收。
