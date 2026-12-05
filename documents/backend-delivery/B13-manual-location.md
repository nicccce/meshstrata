# B13：手工位置与节点标签

2026-12-05，Asia/Shanghai。依据产品设计 2.2。本批只交付管理员在真实节点详情读写手工国家/地区、城市、节点网络监管标签及自定义标签的完整流程；IPinfo、Cloudflare 和双平台安装不在本批运行范围。

## 已有实现与真实缺口

002 中已有 `nodes.country/city/manual_location`，但管理 API 的 Node DTO 和写接口没有接通它们。真实详情没有位置编辑；原演示编辑器只修改本地 workspace。数据库也没有标签/监管标签的持久结构。现有 RenameNode 会推进用于配置与身份的 nodes.revision，因此不能拿它保存地理显示数据，否则会让已认可 setup 计划 stale。

本批复用原三个位置列，仅用实际连续迁移 `013_b13_node_metadata.sql` 补独立显示元数据 CAS 修订/更新时间/监管字段与关系化标签。没有重复增加位置列，没有把整个 Workspace 写成 JSON，也没有补空迁移。原保留槽位登记已说明实际013及后续连续分配原则。本迁移属于新源码Controller；旧冻结Controller不能直接用于已升级数据库的降级运行，升级/冷备仍须遵循发布批次流程。012→013 升级和重复迁移测试保留既有手填位置、node revision 和原更新时间。

## 用户流程与接口

正常登录 → Nodes → 已有节点详情（或新建节点后进入详情）→「节点位置与标签」→「编辑位置与标签」。填写国家/地区、城市，明确选择监管标签；自定义标签每行一个。保存成功后显示服务端值、手工覆盖标志、独立元数据修订号及时间。页面刷新、返回列表后重新打开均从 Controller 读回。支持清空；完整手工保存包括空字段都成为受保护的手工覆盖，不隐式恢复自动定位。监管标签不按国家/IP推断，也不修改客户端网络偏好。

- `GET /api/v1/nodes/{node_id}/metadata` 返回显示 DTO；旧节点无新表记录时 revision=1、监管未知、空标签数组，原位置保留。
- `PATCH` 完整替换四个字段，要求 country/city/regulation/tags 均明确存在，空字符串/空数组可清除；缺失或 null 字段拒绝。国家/城市各最多80个Unicode字符，最多16个唯一标签、每个1–32字符，拒绝控制字符。
- expected_revision 是**元数据** CAS，node_revision 只供读取参考。409 显示当前修订并保留编辑内容，用户需明确重新读取；没有自动覆盖或 CAS 重试。未知写结果只重放原不可变请求/幂等键；同键异体冲突，旧请求重放读取当前已保存值，沿用现有管理写语义。
- 管理会话、Origin、CSRF 和 no-store/no-referrer 沿用现有守卫/HTTP边界。位置更新、标签清理/写入与 B02 幂等账本同事务；失败完整回滚。

保存不会推进 nodes.revision、nodes.updated_at、DNS/Socket/配置 Pin、setup plan/report/applied，也不更换节点 ID、证书、入网 generation 或撤销 epoch。UI 不会为保存显示信息而重新签发/安装/apply。元数据编辑独立于 setup 能力；仅支持 nodes 的节点页或反向节点也能使用此编辑区。

## 实测

机器结果见 [B13-manual-location-evidence.json](B13-manual-location-evidence.json)。原始自有配置/口令与日志仅位于 `.local/b13/`。

- enrollment/business/storage 三包测试、go vet、sqlc 生成一致性通过；包含12→13迁移、数据库重开、元数据 CAS 竞争仅一个成功、精确幂等重放、异体冲突、失败回滚、输入边界和已有管理证书继续认证。
- 在 Go 组件测试中，用实际 setup API 生成计划、登记公共报告、apply，并用受控库存构造有效 ready；通过真实 metadata HTTP 保存显示值后，再读 setup。完整 ready JSON 前后逐字节一致。这是组件证据，不冒称真实节点安装或公网转发。
- 组合前端检查与生产构建通过。实际 HTTPS Controller + SQLite + 编译页面完成6组中英文流程检查：字段及强/弱/未知监管标签读回、刷新/正常导航重开、双窗口真实409且保留草稿、清空后手工保护、390px布局及完整运行时Node DTO不变。5次真实 metadata PATCH 中包括一次预期并发冲突。另实测匿名GET 401、错误CSRF PATCH 403且不修改值。零pageerror、零外部请求。
- 原20组编译节点页/接入/观察回归通过，使用已编译资源清单逐字节核对；新增元数据区没有破坏原 BUSY、ready 与演示边界。该套HTTP为受控夹具，不当作平台验收。

首轮本地浏览器夹具错误地把 Fetch 的 `Response.ok` 当作函数，在任何 metadata 写入前失败，原失败目录 `live1` 保留；修正测试后，后续真实运行通过。最初普通沙箱拒绝已有TLS测试的loopback监听，按正常执行权限重跑三包测试通过，没有把被拒运行算作通过。后续增加必填字段拒绝与证书断言后，使用最终Controller再验页面及鉴权。

复核命令：

```sh
python3 scripts/check_generated.py
GOCACHE="$PWD/.local/cache/go" GOTMPDIR="$PWD/.local/cache/go-tmp" GOMAXPROCS=2 CGO_ENABLED=0 \
  go test -mod=readonly -p 2 ./controller/internal/enrollment ./controller/internal/business ./controller/internal/storage
bash controller/web/scripts/check-pages.sh
python3 scripts/integration/b13/live.py \
  --controller .local/b13/meshstrata-controller-final --output .local/b13/live-repeat
```

最后一项每次使用新的私有目录，需本机loopback执行权限和已有浏览器依赖。本批没有安装 Agent 或调用地理位置提供商。IPinfo 的配置/密钥、自动查询、缓存/失效、批量补全及自动更新的手工优先级联调仍待后续；Cloudflare DNS-01 自动证书仍是另批范围。本次源码并未替换已签介质或已有冻结候选。
