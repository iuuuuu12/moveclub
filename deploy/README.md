# Move Club 网页发布

开发在 dev 分支进行。完成测试和代码审查后，将代码快进合并到 main，并为同一提交推送与 VERSION 一致的 vX.Y.Z 标签。同步更新健康接口、个人页和管理后台版本号。

在已配置 MOVECLUB_SIGN_KEY 的发布机运行 `bash deploy/publish-release.sh '本次更新说明'`。签名私钥只保存在发布机。服务器每 10 分钟检查一次 GitHub 最新正式 Release，验签后先备份数据库和应用，再切换版本。单独推送分支或标签不会发布。初次配置、数据库结构、模型和依赖变更需要单独维护。常规自动更新只更换 server 和 web。

用 `systemctl status moveclub-update.timer` 和 `journalctl -u moveclub-update.service` 查看结果。若应用检查失败，自动恢复原代码。手动回退前先暂停定时器，恢复对应备份目录中的 web、server、VERSION，重启 moveclub-app 并核对网站。新增表和字段可保留，避免用旧备份冲掉新数据。恢复自动发布前，先发布更高版本的修复包。

保留正式环境变量、用户库、模型和证书。不要提交访问凭据、个人数据、部署归档或本地测试账号。
