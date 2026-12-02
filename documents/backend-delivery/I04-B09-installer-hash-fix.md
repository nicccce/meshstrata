# B09 安装器指纹与冻结入口对齐

2026-11-30，Asia/Shanghai。仅修改产品前端、相关检查与本次证据；冻结离线包、原 B09/Q1-B/第一批证据保持原字节。未 push，未重跑独立双节点整链。

页面新增“独立认可的安装器二进制 SHA256”字段，严格要求 64 位小写十六进制，生成真实 `--installer-sha256` 参数。它、签名公钥文件 SHA256、Controller CA 证书 DER 指纹分别采集，产品没有本批测试值，也不会读取待验包、manifest 或在线服务来填充指纹。页面说明从认可的独立离线渠道取得这些材料。

平台选择提前到设置认可之前。Alpine/OpenRC 的 pool_first<1024 会显示具体提示，并阻止生成计划、复制命令与下载安装输入；1024 边界可用。Ubuntu/systemd 保留已认可低端口的合法情况。平台改变会撤销设置/信任认可。另对齐冻结入口的确定拒绝语义：保护接口名最多 15 字符、保护网络必须是没有主机位的规范 IPv4 CIDR、API/保护端点不接受 IPv4 组播。

## 候选定向回归及修复

第一次直接服务已交接候选的编译产物，核对每个实际加载资源与冻结 manifest 后，由真实页面填写指纹并点击 Copy。该 clipboard 命令已实际通过下述无 OpenSSL 差分，但端口中间态检查发现产品缺陷：将端口池起始从 23000 改成 1023 时，原结束端口尚为 23003，暂时超过允许范围。原 computed getter 抛出 APIError，Vue 的响应式刷新在下游 try/catch 之外传播，节点内容消失。原失败结果和截图保存在 `.local/i04b09/hash-fix/browser-initial-candidate/`，没有改写为通过；其成功 bootstrap 证明保存在 `bootstrap-initial-candidate/`。

修复只改变这一前端计算方式：在 computed getter 内捕获不合法/未填完的设置并返回 undefined；有效性、计划匹配与提交守卫显式处理该状态。输入中间态仍可继续编辑，提交保持禁用。没有改变 setup wire、revision/CAS、后端源文件、安装器 hash、信任语义或平台规则。

由于发现实际缺陷，原候选已明确标为需要替换，原二进制/前端与交接快照完整保留。按原约定只对此修复重做组合检查及候选构建；新交接写入同一个 `.local/i04-batch2-ui-handoff.json`，记录 supersedes 指纹和具体差异，版本产物位于 `hash-fix/artifacts-v2/`。后端源清单必须与初次候选一致，否则构建交接脚本拒绝。

## 证据范围与复核

最终 13 组编译页面回归与 5 项无 OpenSSL bootstrap 差分全部通过，零 pageerror/异常 console。机器结果见 [I04-B09-installer-hash-fix-evidence.json](I04-B09-installer-hash-fix-evidence.json)。交接指向的 `targeted_browser_result`、`targeted_bootstrap_result` 均已实际生成并绑定 hash。

最终 Controller SHA256：`6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016`；前端 index SHA256：`da236a5f4d1f0b210649e83f3a0c93d0968a9400f2c2f22e55d318d18ba23779`；完整 manifest 文件 SHA256：`654ba4fae93120c0c984ceae0df940b4b6196de391c8a391fa99c5f7ba3919a8`。产物路径与实际 UI 步骤在 `.local/i04-batch2-ui-handoff.json`。本次输入中间态修复前后的 OpenRC clipboard 命令 hash 一致，未改变已通过的指纹/参数合同。

浏览器回归使用已交接候选的冻结 index/JS/CSS，不通过开发服务器重编译页面；API 为受控模拟。覆盖独立安装器指纹为空/格式错误时禁止复制、正确值进入 clipboard 且三指纹不混用、OpenRC 1023 拦截与 1024 放行、Ubuntu 低端口保留、无效端口范围中间态保持页面挂载，以及已有隐私/刷新/重签/报告/应用/观察等页面回归。每个实际服务资源都与候选 manifest 的字节 hash 相等。该模拟 report/ready 不作为真实安装或双节点转发证据。

无 OpenSSL 差分以**上述页面实际 Copy 的 OpenRC 命令**为输入，保留全部公开参数，只移除 shell stdin 重定向并增加实际入口的 `--verify-only`。在本次自有的最小 Alpine 3.22.2 BusyBox/musl chroot 中确认 `command -v openssl` 不存在，运行未修改的冻结 bootstrap 与包内 Go verifier：缺失安装器 hash、错误有效 hash、错误格式 hash、错误 signer hash 都须返回 INSTALL_PACKAGE_UNTRUSTED；正确命令须 package_verified=true，且 installed/service_running/setup_reported 均为 false。提供无效 stdin 哨兵，verify-only 不消费计划，也不创建账户、配置或服务。

测试用指纹来自协调已冻结合同的明确审核值，作为独立认可的本地测试输入，产品没有硬编码这些值；这不是已有生产发布信任。测试复制冻结包到自有 chroot，原冻结包目录、离线归档及既有证据在前后做完整 hash 比对。

可重复执行的检查（每次使用新的私有输出目录）：

```sh
MESHSTRATA_B09_HANDOFF="$PWD/.local/i04-batch2-ui-handoff.json" \
LD_LIBRARY_PATH="$PWD/.local/browser-check/libs/usr/lib/x86_64-linux-gnu" \
FONTCONFIG_FILE="$PWD/.local/browser-check/fonts.conf" \
flock .local/frontend-check.lock node scripts/integration/i04b09/browser.mjs \
  "$PWD" "$PWD/.local/i04b09/hash-fix/browser-repeat" \
  "$PWD/.local/i04b09/hash-fix/approved-trust.json"

python3 scripts/integration/i04b09/bootstrap-check.py \
  --command .local/i04b09/hash-fix/browser-repeat/openrc-command.txt \
  --approved-trust .local/i04b09/hash-fix/approved-trust.json \
  --output .local/i04b09/hash-fix/bootstrap-repeat
```

浏览器需要本机 loopback 权限；chroot 只针对自有目录，需要相应执行权限。全段真实 HTTPS 双节点安装/报告/应用/观察/线路/订阅/原生转发仍由独立联合验收运行，不以本次定向检查替代。
