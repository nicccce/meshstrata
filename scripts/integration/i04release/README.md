# 第三批独立发布增量夹具

仅写本目录和 `.local/i04release/<new-run>/`；不构建或修改产品、不安装宿主服务、
不操作历史公网目标。依赖上一批已停止的自有安装环境和明确固定的最终候选。

```sh
python3 scripts/integration/i04release/prepare.py .local/i04release/NEW
python3 scripts/integration/i04release/manage.py start .local/i04release/NEW --resume
python3 scripts/integration/i04release/launch.py .local/i04release/NEW
```

prepare 仅从第二批 stopped roots 复制恢复副本，独立 inode、保留 UID/权限，
外层0700、chroot根0755；不复制临时挂载、输入、离线包或旧 cgroup。
Ubuntu/systemd 和 Alpine/OpenRC 分别真实启动，使用新的 PID/mount/UTS/cgroup，
共用新 loopback-only 网络。共享宿主内核，不是多主机/VM/TUN 验收。
使用原控制 CA/配置、普通持久化恢复；TLS 仍是之前显式配置的受信本地 ECDSA CA。

固定候选 Controller 必须为 `6c0d9f2a…`，校验实际 `/proc/PID/exe`、HTTPS index、
完整 frontend manifest 和每次浏览器加载的静态资源字节。页面节点创建、修改端口
范围、认可计划、信任、复制命令和下载均使用真实 UI，无 mock、路由注入或 API 写入。
复制命令与输入私有保存；下载输入用已验签的冻结 source archive 中真实受限输入和
类型校验消费，Go overlay 不改源代码。该差分不重复安装服务；全安装证据仍单独引用
上一批被接受的安装行为证据，不拿最新 marker 给旧链换版本。旧 RESULT 写 `32ebcf93…`，
但保留 raw result/浏览器资源记录 `6c0d9f2a…`，差异在本轮 RESULT 明确列出。

本轮新 UI 订阅 A/B 具有两小时有效期、不同入口身份/端口，引用同一已发布线路。
显式 Copy URL 后正常校验 CA、匿名下载完整配置并交固定 Mihomo 实际加载请求。
客户端仅测试所需 hosts 映射、TUN-off、独立 HTTP mixed-port，默认 TUN 配置仅语法验证。
分别 UI 撤销 A/B，检查下载404、新 TCP 请求拒绝、survivor 正向、入口清理回执与释放。
最后 UI 归档线路的出版引用，检查 worker 的内部链路 cleanup 真实 Applied/confirmed、
所有引用释放、端口可重绑；再普通重启 Controller 和两套正式服务，确认不复活。
生命周期补充读取只用 SQLite `mode=ro` + `PRAGMA query_only` 的白名单列，不读凭据列。

端口重绑使用 `SO_REUSEADDR`，同时保存不带该选项的结果和 TCP 状态，避免把连接
TIME_WAIT 误记为仍在监听。新的独占监听仍会阻止该 bind；不使用 SO_REUSEPORT。
`launch.py` 无论成功或失败均正常停止产品服务、终止仅验证过的自有 namespace init、
等待并移除本轮空 cgroup；私有证据保留。

本轮定向续跑：

```sh
python3 scripts/integration/i04release/manage.py start .local/i04release/run1 --resume
python3 scripts/integration/i04release/launch.py .local/i04release/run1 .local/i04release/run1/journey2
```

该续跑只适用于原 A 已由真实 UI 撤销、B 仍有效的状态；保留 journey2 的 UI/双阳性
前缀和失败结果，在新 journey 读回原 A 的撤销现状，检查 B 再执行 UI 撤销与归档。
不会重建身份、直接写 API 或把此前通过的安装虚构成本次重新安装。
最后归档后的状态不可用该 resume 参数再跑整条；完整复跑需 NEW 恢复副本。

外部 T04：用户明确本轮没有授权目标，只交付本地增量与外部待验条件；不连接历史地址。
