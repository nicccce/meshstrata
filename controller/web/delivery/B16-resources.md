# B16 节点资源查询页面

2026-12-05。本批只改 `controller/web`，不修改 Go、控制协议或安装介质。正式节点详情新增独立资源区，按 `.local/b16-resource-api-contract.md` 接入资源 HTTP 契约，不复用旧 `query_status` 任务。

打开节点详情只 GET 当前连接能力和短期状态；点击 Query Status 才 POST 一次默认1000ms采样。页面只对本次pending请求按精确request_id有界读取，单次等待最多15秒（pending轮询最多12秒/25次）；完成、失败、取消或离页后不定时采集。读状态按钮可恢复Controller尚保留的查询；重开页面不会自动采样。不持久化性能历史，也不把旧成功快照挂到新请求ID。

上次成功时间取Controller的completed_at，与Agent采样时间、实际单调窗口及本次状态分开。pending、失败、离线、旧Agent不支持、旧Controller无此API、超时、断线及stale均显示真实状态/错误，失败保留本页上次成功快照。完整不可用的采样结果不覆盖旧成功；部分可用保留有效来源。能力由服务端GET确定，不猜版本；离线/不支持禁用Query Status，显式重读后可恢复。

CPU为0–100%的procfs可见CPU归一化占用；内存不是进程RSS或容器限额；磁盘是Agent state目录所在文件系统容量；网络逐接口按bytes/s显示实际计数间隔，不求跨接口总和，不冒充最大带宽或订阅用量。字节数严格接受0..2^64−1规范十进制字符串，BigInt格式化保留精度；null显示不可用，实测0保留为0，微小正速率不会被舍入为零。按契约不显示本机磁盘路径和接口累计计数。

本页发起的请求离页时发送精确ID的DELETE，并中止/忽略旧界面响应；不会替另一标签页自动取消其查询。显式取消会读取取消回执，区分服务端已取消、已完成和未确认。取消回执与查询结果均有页面代次/节点/请求ID防护；晚到的旧节点或旧取消回执不能替换新节点/新查询。POST结果不明时只读同一ID，不自动重复采样。节点ready、身份、B13位置/标签操作保持独立。

最终编译页面通过18项合成HTTP契约场景（真实生产入口、无JS异常）：显式触发/空闲不轮询、精度/null/0/微小速率、partial、离线/旧Agent/旧Controller、busy、三个失败终态、精确取消、客户端超时、错误节点响应、离页/切节点/迟到结果、双语390px，以及B13区继续可用。另复跑既有20项B09编译入口场景，覆盖ready/BUSY、安装信任字段和演示模式。数据层检查和完整前端检查/类型检查/构建通过；应要求仅整理新增两个文件的分支，前后编译JavaScript结构一致，并快速Vite打包后对最终产物复跑页面测试。

上述页面结果使用明确标记的合成HTTP fixture，不是Controller→已连接Agent或双平台验收。后端与线协议由另一职责同步完成，本前端交接不将其未完成的实测写成成功。组合QA使用 `.local/b16-ui/ready.json` 的最终dist/index/manifest及摘要，嵌入Controller后先核对GET `/` 的index摘要。

可复跑入口：`node controller/web/scripts/check-resource-query.mjs`；带本机Chromium环境运行 `node controller/web/scripts/check-resource-pages.mjs /root/meshstrata <新的私有输出目录>`。真实组合页面入口 `check-resource-live.mjs` 读取私有JSON输入，字段为root/output/origin/web_cert_file/password/node_id；必须使用已连接Agent的自有HTTPS夹具且IPinfo关闭。它不模拟API、不入网或安装，实测正常Query Status、精确取消、离页取消、中文重开及节点/B13元数据不变；只把返回的cancelled计作真正取消，completed竞态另记。该真实组合入口尚待QA运行，不把其脚本存在算作验收。

原始结果与产物摘要在 `.local/b16-ui/`，公开可复核摘要见 `B16-resources-evidence.json`。无外部IPinfo请求、安装重跑或独立QA目录修改。
