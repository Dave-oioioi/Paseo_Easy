# Paseo Easy 维护约定

- 在 Windows 上使用 Python 3.11+ 标准库。修改后运行 `python -B -m unittest discover -s tests -v` 和 `git diff --check`。
- 测试使用临时用户目录和模拟 CLI。仅在用户明确要求本机运行时执行实际部署，先预览备份再回读，不采集凭据和历史。
- 角色与提示以 `paseo/managed.json` 为准。Paseo 按运行环境生成完整候选，现有配置只重建全局提示和八个角色。改动策略时同步 README、部署文档及迁移测试。
- 保持 Codex 和 Paseo 可独立运行。Codex 保留未知配置，Paseo 先备份整份配置，校验备份与回读，阻止覆盖后续用户修改。
