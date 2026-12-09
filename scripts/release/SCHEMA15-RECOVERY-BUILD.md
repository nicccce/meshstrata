# Schema15 恢复验收包的维护机重建

这是 Linux amd64 本地开发信任下的恢复验收准备入口，仅构建 Recovery；Controller、Agent、Installer、Mihomo 均复用已冻结字节。每次执行使用新目录、新开发签名身份和新 handoff，不覆盖已签收候选、旧介质、私钥或 `.local/b16-recovery-ready.json`。不包含安装、服务部署或原位升级。

输入是本仓库工作站的明确冻结记录，不能把源码检出本身当成具备全部输入：

- 不可变冷基线：`.local/b16restore/seed1/seed-result.json`，文件 SHA256 `d94e165339f63a26921eb24c040271c49b5bf28124b280379f70326b0e849f1a`。通过 `proof.roles`、实际进程字节和连续001–015 schema核对。脚本不读取会被验收结果覆盖的 `.local/b16-recovery-qa.json`；`--seed-index` 可指定该文件的原字节副本，仍须通过固定摘要。
- 冻结角色/源码依据：`.local/b16-log-policy-final-ready.json` 所列 Agent、Controller、源清单、UI overlay 和其声明基线的 Controller 主入口。Agent `0c6e2d4e…`、Controller `9e6b5fa3…` 保留其实际 `dev/unknown` 身份。Node 中直接包含该 Controller，无需 composite。
- 恢复实现依据：`.local/b16-recovery-schema15/ready.json` 的 owned-source/dependency 清单，必须与当前源码逐文件一致；缺失或漂移会拒绝，不能改摘要来绕过。相邻 Go 依赖/001–015迁移、模块锁和嵌入UI另按真实依赖图冻结。
- 原 B16：`.local/b16rc-delivery/meshstrata-b16-local-rc1`。原公钥文件 SHA256 `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`，原 Node 索引 `7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29`。复用前正式验签、校验全部索引文件；Installer 和 Mihomo 也有固定摘要。旧 schema12 恢复工具/profile保留独立入口。

输入包含本机冻结路径，迁移维护机时须按原记录提供相同受审字节及可验证来源；这不是在线下载器。发布脚本会把实际输入及 dirty 来源写入新签名包，不将历史开发二进制冒称为当前干净 HEAD 的构建。Node 和 Recovery 各有自己的完整源输入清单。

## 资源与执行

需要 Python3、OpenSSL Ed25519、锁定 Go 工具链和已缓存的模块。`--work` 应位于独占、可执行、容量受限的临时卷；构建前至少留有320MiB可用空间，通常准备512MiB，同时确认可用内存。不能把这些文件解包或缓存到接近满载的根卷。下列例子由有权限的维护管理员执行，挂载动作在受限执行环境须走该环境正常审批；不要覆盖已有挂载点。

```sh
# 在仓库根目录；选择此前不存在的工作目录与handoff名。
export RECOVERY_BUILD=/tmp/meshstrata-schema15-rebuild-v2
mkdir -m 700 "$RECOVERY_BUILD"
sudo mount -t tmpfs -o size=512m,mode=0700,nodev,nosuid tmpfs "$RECOVERY_BUILD"
mkdir "$RECOVERY_BUILD/cache" "$RECOVERY_BUILD/scratch" "$RECOVERY_BUILD/lower-go"
sudo mount --bind "$PWD/.local/cache/go" "$RECOVERY_BUILD/lower-go"
sudo mount -o remount,bind,ro "$RECOVERY_BUILD/lower-go"

# 只读下层：大数据项只建引用，Go索引/元数据复制到本轮私有缓存。
python3 -B - <<'PY'
import os, shutil
from pathlib import Path
work = Path(os.environ['RECOVERY_BUILD'])
for source in (work / 'lower-go').rglob('*'):
    target = work / 'cache' / source.relative_to(work / 'lower-go')
    if source.is_dir():
        target.mkdir(exist_ok=True)
    elif source.name.endswith('-d'):
        target.symlink_to(source)
    else:
        shutil.copyfile(source, target)
PY

GOCACHE="$RECOVERY_BUILD/cache" GOTMPDIR="$RECOVERY_BUILD/scratch" \
TMPDIR="$RECOVERY_BUILD/scratch" GOMAXPROCS=1 MESHSTRATA_BUILD_JOBS=1 \
flock -w 120 .local/cache/backend-check.lock \
python3 -B scripts/release/package-schema15-recovery.py \
  --work "$RECOVERY_BUILD" \
  --seed-index .local/b16restore/seed1/seed-result.json \
  --handoff .local/b16-recovery-rebuild-v2-ready.json
```

省略 `--handoff` 时默认只输出到 `$RECOVERY_BUILD/HANDOFF.json`。显式指定时，该内部副本与外部 handoff 内容一致；外部父目录须已存在。两者均原子发布且禁止覆盖已有文件或符号链接。重复执行或中断留下的目录不会当作全新构建复用；先保留现场、另选全新目录，不能删除旧私钥、替换原角色或拼接旧ready。

正常完成布局：

```text
WORK/
  private/review.pem          # 本轮0700目录内0600私钥，禁止随包分发
  trust/schema15-review.pub   # 新公钥；必须独立认可文件SHA256
  release15/                 # 原生Node包、签名、完整源清单/归档
  recovery15/                # 本次实际构建Recovery及签名、完整源清单/归档
  final-profile/             # PROFILE.json、公开角色指纹、指南，三者共同签名
  node-native-verify.json
  HANDOFF.json
```

`PROFILE.json` 绑定实际 Node/Recovery 索引、所有角色摘要、Recovery 构建身份、旧12入口和源记录。handoff 同时提供 `recovery_package`、新旧 release、独立公钥文件摘要、原生验证命令。先从另一个可信渠道认可新的公钥、索引和工具指纹，再执行；包内公钥不能自证信任。私钥、恢复秘密、管理员凭据及节点状态不会进入发布角色包。

```sh
python3 -B scripts/integration/b16restore/run.py --preflight \
  --handoff .local/b16-recovery-rebuild-v2-ready.json
```

预检必须返回 `verified_recovery_QA_inputs`。按 handoff 的 `verify_profile_signature` 命令验签，并在 `verify_profile_files_cwd` 执行 `sha256sum -c SHA256SUMS`。新包的普通冷备/空目标恢复命令见 [恢复指南](schema15-recovery-guide.md)；独立真实执行流程见 [恢复验收入口](../integration/b16restore/README.md)。临时卷须保留到验收完成，并将需要保留的**公开包**复制到有容量的持久卷；不能将整个WORK（含private/cache）当成发布包搬走。

## 定向回归与证据边界

不重编角色即可验证本轮发布修复：使用已冻结候选作只读夹具，测试只对其公开文件建立本轮只读引用，生成一次性测试签名和独立 handoff，最后清理自己的临时夹具。fixture 与 scratch 须位于同一私有文件系统。

```sh
python3 -B scripts/release/test-schema15-recovery.py \
  --fixture-root /tmp/meshstrata-b16-recovery-release/candidate-v1 \
  --scratch /tmp/meshstrata-b16-recovery-release -v
```

覆盖不可变seed及可变QA汇总拒绝、默认/显式handoff、已有文件/符号链接拒绝覆盖、角色不匹配、已签但绑定别的Node的Recovery拒绝，以及生成结果通过独立preflight/签名profile校验。本轮定向回归不新建全量候选、不运行恢复实例；此前通过的真实恢复只属于当时精确的工具、profile和角色字节，不自动授予新构建、安装服务、跨boot或生产信任。
