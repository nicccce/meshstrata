# Schema15 新介质：双平台独立首装验收

整理日期：2026-12-10。**Ubuntu/systemd 与无 OpenSSL 的 Alpine/OpenRC 均通过本轮 `both` 首装、真实页面 current ready、Logs 策略确认及最小冷恢复绑定。** 精简机器证据见 [evidence.json](evidence.json)，共享交接为 `.local/b16-schema15-platform-qa.json`。

本轮消费 `b16-schema15-install-dev1`，不沿用旧 Controller 的恢复结论。归档 SHA256 为 `57b81d20edbb2ab925caa97eaf2093306576711898de6f53cc499ec9b0a4e2bf`；实际运行 Controller 为 `131c166c9a6d70a91385e440969abd1357d31e4e0fb8c30f8177744b5114d6df`。Controller 自报该开发版本及带源码快照摘要的 commit；Agent 仍自报 `dev/unknown`，按实际字节 `0c6e2d4e…` 绑定，不声称另行重编。

## 实际覆盖

| 项目 | Ubuntu | Alpine |
|---|---|---|
| 系统/原生管理器 | 24.04.3 / systemd 255 | 3.22.2 / OpenRC 0.62.6 |
| OpenSSL | 原系统自带 | 不存在，未补装 |
| 正式首阶段 / 输入续装退出码 | 3 / 0 | 3 / 0 |
| Controller / Agent 服务 UID | 997 / 996 | 100 / 101 |
| 首次安装开始至页面 current ready | 83.98 秒 | 91.33 秒 |
| 本平台整段验收含恢复/重启/收尾 | 229.57 秒 | 302.59 秒 |
| 首次显式 Observe | 202；自动读取两次 | 真实 409 `OBSERVATION_BUSY`；自动读取两次 |

1. 独立认可本轮本地开发交接的公开指纹，核对归档、入口、公钥、顶层与 Node/Recovery/service 签名索引、角色字节及全部 151 个页面文件。两平台都从只读重挂的介质顶层执行正式 `media.sh verify`，返回 0。此信任仅用于自有隔离验收。
2. 各使用产品账户、配置、状态、unit/init 文件和 `/opt` 程序均为空的新身份环境。正式 `media.sh svc install --role both` 首阶段退出 3，Controller 已由安装器落盘并由真实原生 manager 启动，HTTPS 与内嵌 index 摘要匹配候选。
3. 正常 HTTPS 登录，页面 Nodes 入口新建 Node、认可设置、生成计划、复制安装命令、下载原样受限输入。按正式 both 分步命令和自有 PTY 认可续装；输入摘要保持不变，实际 report 与原计划/outbox 对应。随后由页面明确 apply，并仅点击一次 Observe，同页自动读取到相同 Node/revision/计划的真实、未过期 current ready。两平台 readyHelp 和路由入口都可见；Alpine 的 BUSY 是真实后端响应，没有模拟、刷新、再次 apply 或重装。
4. 核对 `/proc/PID/exe`、非 root UID、服务模板、安装清单、实际角色版本和 stdout/stderr 为 null；重启后再次核对角色字节。浏览器实收的 Node 31 次、Logs 28 次静态资源响应均与同批清单匹配，index 为 `8fe293ad…`。
5. 正式 Settings → Logs 一次保存五项：`warn / 2048 B / 3 files / 6144 B total / 120 s`。页面发出一次 PUT，Controller 与真实 Agent 的私有管理文件均确认为修订 2；两端文件 UID 正确。正常停启原安装服务后 Agent 仍实际 confirmed。保存状态和实际确认分开核对，没有把离线保存当生效，也没有重复旧轮转/debug 矩阵。
6. 从介质正式 `recovery` 入口，为本轮实际已安装组合执行两组件冷备与不存在的空目标还原，全部退出 0。冷源数据库与控制文件不变；原库和还原库均为完整 001–015。还原保留两端策略原始字节/UID，日志目录只含策略控制文件；还原 Node 身份字节和 NodeID 与正常重启后的原实例一致。恢复回执标明管理员会话失效。此处是数据镜像验证，未启动还原镜像为服务。

## 容量、隔离与收尾

只读复用已停机的自有 OS 基线，复制约 3.53 MB/0.37 MB 可变 OS 文件；新程序由安装器实际复制到自有 RAM 根，没有预挂载程序伪装首装。两平台串行，不大拷贝基线、不构建、不动宿主或历史远端服务。

安装程序约 127.3 MB，保守单平台 RAM 预算约 434.0 MB；运行中根卷最低可用约 25.6 MB/30.9 MB，RAM 卷最低约 664.7 MB/532.9 MB，未触发余量中止。独占 cgroup 限额 768 MiB；记录的 `memory.peak` 为约 805.3 MB，包含文件缓存，不应当作进程 RSS 或 OOM 检查结果。

两平台正常 stop 均返回 0，无残留 Controller/Agent/Mihomo；自有 init 和 cgroup 已移除，均未强制清理残余进程。宿主 RAM 挂载 flags 未变，只读介质由发布方继续保管。自有 RAM 根中的安装副本、配置、身份、恢复镜像及私有运行记录仍保留，供后续核验；没有清理他人文件或用户数据。

私有索引保留 `.local/b16platform/prepare1/{ubuntu-run2,alpine-run1}`。`ubuntu-run1` 原失败也保留：当时夹具只认可交接的冻结 status，发布方把同一字节推进为 ready 后被门槛拒绝；未启动平台、未写产品。修正精确 status 白名单后 run2 通过，不算产品失败。本轮未修改已交付 `b16restore`，报告生成时核对该目录相对当前 HEAD 无本地差异；未执行 Git 写入。

## 复跑入口和界限

[candidate.py](candidate.py) 只核验交接与产物；[environment.py](environment.py) 和 [init.sh](init.sh) 只管理自有薄根；[run.py](run.py) 执行正式安装、浏览器、恢复与收尾；[report.py](report.py) 按字段白名单导出证据。只读复用既有 Node/Observe/Logs 浏览器夹具，不修改旧夹具或产品。

已有 prepare1 已完成安装，不可作为新的首装再次执行。需要复跑时先测容量并选择未使用的新索引，再严格串行：

```sh
python3 -B scripts/integration/b16platform/prepare.py --survey
python3 -B scripts/integration/b16platform/prepare.py --run .local/b16platform/prepare2
python3 -B scripts/integration/b16platform/run.py --run .local/b16platform/prepare2 --platform ubuntu --attempt run1
python3 -B scripts/integration/b16platform/run.py --run .local/b16platform/prepare2 --platform alpine --attempt run1
python3 -B scripts/integration/b16platform/report.py --ubuntu .local/b16platform/prepare2/ubuntu-run1 --alpine .local/b16platform/prepare2/alpine-run1
```

原生 init、mount/network namespace、cgroup 和私有 RAM 访问需正常工具审批。前置条件为交接指向的同一签名介质和两份自有只读 OS 基线仍可用。缺产物时停在前置检查，不构成产品安装失败。

结果仅支持这个签名开发 profile 在本机共享内核隔离环境的首装边界；不代表生产信任、独立主机 T04、原位升级/接管、还原镜像的服务部署/登录/转发、全协议或全 debug/轮转矩阵。旧专项证据保持独立。
