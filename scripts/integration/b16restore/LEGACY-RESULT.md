# Schema12 原入口基线｜2026-12-09

这是先行原工具基线，以下待验描述为当时状态；后续新工具/schema15真实CLI结果见[最终报告](RESULT.md)。

**原签名schema12包/原Recovery CLI通过**，耗时6.51秒。私有索引`.local/b16restore/legacy1`，精简证据见[legacy-evidence.json](legacy-evidence.json)。这不是新Recovery工具的兼容性通过，也不是schema15恢复通过。

- 独立认可的旧公钥文件hash `9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678`；Node签名索引 `7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29`；实际原工具hash `e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21`。
- 签名、所有索引payload、source.tar.gz与完整source-files映射及连续001–012迁移已独立校验；没有重编工具或构造新签名。
- 新建自有Controller真实初始化/HTTPS管理员登录，正常停机，正式keygen→backup→不存在的空目标restore。两次CLI耗时分别2.07秒、1.98秒。
- 还原数据库仍为001–012；正常Controller启动后旧session拒绝，原管理员密码登录成功；源库hash不变。
- 自有普通root CLI，独立net/mount namespace和cgroup，没有平台服务安装或宿主操作。注册进程退出，自有cgroup和RAM scratch移除；无需强杀/容量中止，cgroup实测内存峰值180,781,056B。

原加密归档和独立恢复秘密保留在私有相互分离目录，供新工具读取这一真实旧格式归档；未公开凭证/数据库/原始日志。新工具/schema15/完整签名介质仍须后续实际执行，不能据此提前签收。
