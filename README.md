<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.svg" />
  <img alt="Paseo Easy" src="./assets/hero-dark.svg" width="100%" />
</picture>

**免安装单文件引导向导，一键完成 Codex 与 Paseo 多 Agent 协作配置。**

[下载安装](#快速上手) · [五步向导](#五步向导) · [八个角色](#八个角色) · [推荐插件与语音](#推荐插件与本地语音) · [部署与回滚](./Paseo-Easy-部署与配置.md)

</div>

Paseo Easy 是面向 Windows 的安全配置向导与部署工具。它先只读检测本机 CLI、登录状态、Paseo 本地服务与可用 Agent 目录，再按需完成 Codex 规则与默认模型配置、Paseo 八角色协作规则、推荐插件、Better Paseo 翻译与本地语音设置。

所有写入均遵循 **预览绑定 → 私有 ACL 备份 → 原子替换 → 回读校验 → 一键回滚** 机制，保护已有私人规则、非受管插件/连接与自定义路由，不采集任何密钥或历史记录。

## 快速上手

### 方式一：下载单文件免安装版（推荐）

前往 [GitHub Releases](https://github.com/Dave-oioioi/Paseo_Easy/releases) 下载 **`Paseo-Easy.exe`**，无需安装 Python，双击即开、设完即退，不留常驻进程。

### 方式二：从源码运行（Python 3.11+）

下载或克隆本仓库后，直接双击 **`Paseo-Easy-Wizard.cmd`** 启动图形向导，或在 PowerShell 中运行命令行模式：

| 目标 | 命令 | 行为 |
| --- | --- | --- |
| 启动图形向导 | `.\Paseo-Easy-Wizard.cmd` | 弹出五步无边框引导窗口，完成设置后自动退出 |
| 检查本机 | `.\Paseo-Easy.cmd` | 只读检查文件、服务与模型目录 |
| 预览差异 | `.\Paseo-Easy.cmd --mode plan --astra` | 生成脱敏本地报告，不修改文件 |
| 引导部署 | `.\Paseo-Easy.cmd --mode guided --astra` | 输入 `APPLY` 后先处理 Codex，再写入 Paseo |
| 只配置 Paseo | `.\Paseo-Easy.cmd --mode guided --scope paseo` | 保留本机环境设置，备份后一次替换 |
| 只重整 Codex | `.\Paseo-Easy.cmd --mode guided --scope codex --astra` | 检查规则与兼容的默认模型设置 |
| 构建单文件 exe | `.\scripts\build_exe.ps1` | 运行全量单测后使用 PyInstaller 构建 `dist\Paseo-Easy.exe` |

## 五步向导

1. **环境检测**：只读扫描本机 CLI（`paseo` / `codex` / `agy` / `opencode`）、登录状态、Paseo 本地服务与可用 Agent 目录。
2. **Codex 设置**：默认全开启（写入三条全局约定 + 迁移默认模型至 `gpt-6.3-astra`），自动保护已有私人规则、override 与自定义路由。
3. **Paseo 与插件**：默认启用 4 款常用插件（缺失项自动安装）、Better Paseo 免费自动时间线翻译、本地语音与听写（SenseVoice + Kokoro），并支持动态开启本机其他已就绪 Agent。
4. **角色与模型微调**：预置 8 个角色的默认模型与思考强度（目标机缺少某模型时自动降级为「按任务动态选」不阻断部署），支持逐角色下拉调整权限模式（`modeId`）与点击修改入口 Agent/模型/思考强度；后续升级提示词时自动保留你的自选偏好。
5. **确认与完成**：展示目标文件路径与变更摘要，自动创建可回滚私有备份并热重载 Paseo 服务；支持一键撤销，点「完成」后立即退出。

## 八个角色

角色是分工偏好，遵守明确批准的目录与文件边界。下列默认模型在目标机不可用时会自动降级为按任务动态选择：

| 角色 | 职责定位 | 默认入口 | 默认模型与思考强度 | 默认模式 |
| --- | --- | --- | --- | --- |
| **总控调度** | 问答、研究、办公与编程统一入口 | `antigravity` | `gemini-4-neon` · `high` | `full-access` |
| **日常助手** | 轻量问答、翻译、润色与摘要 | `opencode` | `deepseek/deepseek-flash` · `max` | `build` |
| **编码** | 实现、重构、缺陷修复与测试 | `codex` | `gpt-6.3-astra` · `high` | `full-access` |
| **测试** | 验收、审查及获准后的修复 | `codex` | `gpt-6.3-astra` · `medium` | `full-access` |
| **顾问** | 重大取舍、架构决策与长期阻塞 | `antigravity` | `claude-opus-5-5` · `medium` | `full-access` |
| **资料** | 研究、来源核实与材料整理 | `opencode` | `deepseek/deepseek-flash` · `max` | `build` |
| **打杂** | 批量清洗、转换、整理与轻量脚本 | `opencode` | `deepseek/deepseek-flash` · `high` | `build` |
| **兜底** | 原任务受阻，经确认后接续 | `antigravity` | `gemini-4-hydrogen` · `high` | `full-access` |

## 推荐插件与本地语音

向导第 3 步默认开启以下 4 款推荐插件与两项增强体验，均支持随时勾选开关与一键回滚：

| 增强项 | 说明 | 来源 / 配置位置 |
| --- | --- | --- |
| **Better Paseo** | 全主机 Agent 泳道看板 + 高性能时间线 + 默认启用免费自动翻译 | `roundreddot/better-paseo` & `plugin-settings/better-paseo/timeline-translation.json` |
| **Generative UI** | 聊天内联渲染图表、流程图、计划、表单与评审卡片 | `anh-chu/genui` |
| **Bots** | 独立后台工作区的常驻机器人与例行任务 | `oliexe/bots` |
| **Side Chat** | `/btw` 提问、`/side` 干活、`/fork` 平行探索不污染主会话 | `moyf/sidechat` |
| **本地语音与听写** | 听写与聆听默认 `local / sense-voice-int8`，朗读默认 `local / kokoro-int8-multi-lang-v1_1` | `config.json` → `features.dictation` & `features.voiceMode` |

> [!IMPORTANT]
> 五个角色默认沿用 `full-access`，日常助手、资料和打杂使用 `build`，可在向导第 4 步逐项修改。派工确认与高风险操作审批依赖 Agent 遵守规则，实际权限由客户端执行。备份与恢复方法见 [部署与配置指南](./Paseo-Easy-部署与配置.md)。

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源发布。

<div align="center"><sub>Paseo Easy · v1.0.0 · Windows First · MIT License</sub></div>
