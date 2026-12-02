# B09 页面检查

使用已有依赖和 `.local/frontend-check.lock`，不下载安装依赖，不操作真实主机服务。

```sh
bash controller/web/scripts/check-pages.sh
```

完整入口的浏览器流程使用模拟 HTTP，安装/报告/ready 的模拟结果不能作为平台验收。需要本机 loopback 浏览器运行权限；复用现有浏览器依赖：

```sh
LD_LIBRARY_PATH="$PWD/.local/browser-check/libs/usr/lib/x86_64-linux-gnu" \
FONTCONFIG_FILE="$PWD/.local/browser-check/fonts.conf" \
flock .local/frontend-check.lock node scripts/integration/i04b09/browser.mjs \
  "$PWD" "$PWD/.local/i04b09/browser-next"
```

将实际 UI 下载文件保存在 0700 目录、文件设为 0600，验证实际安装入口的受限 stdin 与 typed plan gate；不会安装服务或写 installer 源码：

```sh
python3 scripts/integration/i04b09/check-input.py \
  --input .local/i04b09/browser-next/node-setup.input \
  --output .local/i04b09/input-next
```

真实 HTTPS/SQLite/嵌入正式 UI 前缀需要已用本次前端组合构建的 Controller，并将接受测试用发布公钥快照置于 `.local/i04b09/review-key.pub`。该本地测试公钥不代表生产独立信任。每次必须新建私有输出目录：

```sh
python3 scripts/integration/i04b09/live.py \
  --controller .local/i04b09/meshstrata-controller \
  --approved-trust .local/i04b09/hash-fix/approved-trust.json \
  --output .local/i04b09/live-next
```

真实流程不 mock API、不写 SQL、不合成 report/ready；首个未验断点是将下载文件/公开命令交给真实目标平台的可信安装器。完整验收步骤和责任边界见 `documents/backend-delivery/I04-B09.md`。敏感文件均在私有目录，公开结果仅保存状态/检查项/hash。
