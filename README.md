<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.svg" />
  <img alt="Paseo Easy" src="./assets/hero-dark.svg" width="100%" />
</picture>

**你选总控，按任务选模型。八个角色覆盖问答、研究、办公与编程。**

[快速上手](#快速上手) · [派工演示](#派工演示) · [八个角色](#八个角色) · [推荐插件](#推荐插件) · [版本对比](#版本对比) · [部署与回滚](./Paseo-Easy-部署与配置.md)

</div>

Paseo Easy 先检查 Windows 上的 CLI、模型目录和客户端配置，再按需重整 Codex，配置 Paseo。你可以单独运行任一模块。现有 Paseo 配置只重建全局提示和角色，插件、连接、工具开关及其他环境值留在本机。

> [!TIP]
> **完整交互演示与插件手册**　下载项目后用浏览器打开 [docs/index.html](./docs/index.html)（切换三版提示词、展开角色与模拟派工），或打开 [docs/plugins.html](./docs/plugins.html) 查看 5 款已装常用插件的完整汉化介绍、搭配建议与 Windows 代理排错。页面均支持离线使用，不读取本机配置，也不会启动 Agent。

## 快速上手

### 方式一：免安装引导向导（推荐，点开即设、设完即退）

下载解压后直接双击 **`Paseo-Easy-Wizard.cmd`**（或由开发者通过 `scripts\build_exe.ps1` 构建的单文件 **`Paseo-Easy.exe`**，无需本机安装 Python）：

1. **PC 环境检测**：自动检查 CLI、登录状态、Paseo 本地服务与现有配置。
2. **Codex 重置选择**：自由勾选是否写入默认 `AGENTS.md`、是否迁移模型，或跳过 Codex。
3. **Paseo 配置选择**：预览八个角色与非受管字段保留说明，选择执行或跳过。
4. **预览执行与退出**：自动备份并核验写入结果，支持一键撤销，点击「完成并退出」后进程立即结束，不常驻后台。

### 方式二：命令行模式

安装 **Python 3.11+**，先打开 Paseo 桌面版并完成各客户端登录。解压项目后，在项目根目录打开 PowerShell。

```powershell
.\Paseo-Easy.cmd --mode plan --astra
```

预览只生成本地报告。核对目标、跳过项和权限后，再按需选择一种执行方式。

| 目标 | 命令 | 行为 |
| --- | --- | --- |
| 启动图形向导 | `.\Paseo-Easy-Wizard.cmd` | 弹出四步本地向导窗口，完成设置后自动退出 |
| 检查本机 | `.\Paseo-Easy.cmd` | 检查文件、服务和模型目录 |
| 引导部署 | `.\Paseo-Easy.cmd --mode guided --astra` | 输入 APPLY 后先处理 Codex，再写入 Paseo |
| 只配置 Paseo | `.\Paseo-Easy.cmd --mode guided --scope paseo` | 保留本机环境设置，生成完整文件后一次替换 |
| 只重整 Codex | `.\Paseo-Easy.cmd --mode guided --scope codex --astra` | 检查规则与兼容的默认模型设置 |
| 无人值守 | `.\Paseo-Easy-Auto.cmd` | **启动即写入**，含适用的 Codex 默认模型迁移 |
| 打包单文件 exe | `.\scripts\build_exe.ps1` | 运行单测后使用 PyInstaller 生成 `dist\Paseo-Easy.exe` |

<details>
<summary><strong>已有私人规则或大量旧配置？展开查看处理方式</strong></summary>

Codex 将保留已有私人规则、登录状态和自动记忆。可将 [Codex 全面重制.json](./codex/Codex%20全面重制.json) 交给有本地文件权限的 Agent 逐项审阅。自动记忆清空由本人在官方设置中操作。

若 Paseo 存在无法识别的角色或全局提示，脚本跳过 Paseo 写入并说明原因。备份、报告和恢复方法见[部署指南](./Paseo-Easy-部署与配置.md#回滚与排错)。

</details>

## 派工演示

**手选总控模型 → 检查可用能力 → 一次确认 → 执行 → 核对结果**

简单任务直接完成。需要额外 Agent 时，模型和思考档位放在同一次决策中。以下示例仅演示这次选择的含义。

> 建议派「测试」检查本次修复，使用 Codex / GPT-6.3 Astra 的 medium 档，运行模式为 full-access。仅复现与验证，不改业务文件。收益是独立发现遗漏，新增调用费用未知。是否按此方案派工？

<details>
<summary>① 按建议派工</summary>

只授权这次审查。若要修复业务实现、改派或换模型，需要确认新的范围。

</details>

<details>
<summary>② 调整方案</summary>

暂停派工。按你的反馈调整任务、模型、档位或边界，再一次性展示更新后的选择。

</details>

<details>
<summary>③ 暂不派工</summary>

不创建子任务，总控继续能独立完成的部分，并标明独立验收尚未完成。

</details>

## 八个角色

点击下方角色查看职责、入口和模式。角色可以跨任务，需遵守你明确批准的范围。下列 Provider 为初始入口，模型与思考档位随任务确定。

<details>
<summary><strong>总控调度</strong>　问答、研究、办公与编程的统一入口。</summary>

默认入口为 `antigravity`，权限模式为 `full-access`。

先判断能否直接完成。分工能带来并行、专业能力或独立复核收益时再建议派工。确认后列出目标、背景、工作目录、文件范围、交付物与验收条件，隔离并行写入，核对实际模型与模式，汇总证据和分歧。

</details>

<details>
<summary><strong>日常助手</strong>　轻量问答、翻译、润色和摘要。</summary>

默认入口为 `opencode`，权限模式为 `build`。

贴合受众和语气，保留原意。用户明确指定后可进行文件和工具操作。需要多人协作时建议交总控处理。

</details>

<details>
<summary><strong>编码</strong>　实现、重构、缺陷修复和测试。</summary>

默认入口为 `codex`，权限模式为 `full-access`。

先读相关实现与测试，沿用项目规范，保护未提交改动。做足以达成目标的最小改动，先做聚焦验证再按风险扩大，复核差异、命令结果和验证缺口。

</details>

<details>
<summary><strong>测试</strong>　验收、审查及获准后的修复。</summary>

默认入口为 `codex`，权限模式为 `full-access`。

对照验收条件复现问题，覆盖正常、异常、边界和回归场景。按严重性列出预期、实际、复现证据和结论。仅获准审查时不写入。明确授权修复后可修改指定测试与业务实现，修复后的复测标为自验。

</details>

<details>
<summary><strong>顾问</strong>　重大取舍、架构决策和长期阻塞。</summary>

默认入口为 `antigravity`，权限模式为 `full-access`。

给出独立判断、依据、反例和最小验证步骤。说明哪些新证据会改变结论。若用户指定实施，遵守本次授权。

</details>

<details>
<summary><strong>资料</strong>　研究、来源核实和材料整理。</summary>

默认入口为 `antigravity`，权限模式为 `full-access`。

明确问题、时效与用途，交叉核实关键主张。列出一手出处、日期、证据局限与冲突，按要求整理交付文件。

</details>

<details>
<summary><strong>打杂</strong>　批量清洗、转换、整理和轻量脚本。</summary>

默认入口为 `opencode`，权限模式为 `build`。

先核对输入、输出与覆盖范围，大批量先抽样。保护原件，列出成功、跳过、失败、输出位置及异常。

</details>

<details>
<summary><strong>兜底</strong>　原任务受阻，经确认后接续。</summary>

默认入口为 `antigravity`，权限模式为 `full-access`。

接手前核实已完成工作、受阻原因和剩余目标。继承原任务的权限上限、目录、文件白名单、验收与独立性要求。无法满足时报告总控，不静默换模或继续改派。

</details>

## 推荐插件

Paseo Easy 重建配置时会自动保留本机 `pluginsEnabled` 与已装插件。以下 5 款常用插件的完整中文用法、斜杠命令、冲突取舍与 Windows 代理排错已整理至离线页 [docs/plugins.html](./docs/plugins.html)：

| 插件 | 分类 | 一句话定位 | 安装来源 |
| --- | --- | --- | --- |
| **Better Paseo** | 看板 + 时间线 | 全主机 Agent 任务泳道看板 + 三档工作过程折叠 + 多端自适应高性能时间线 | `roundreddot/better-paseo` |
| **Beautiful Chat** | 时间线美化 | 主题化语法高亮工具卡片、图片直显、清晰 Diff 与磨砂玻璃气泡样式 | `aborakati/beautiful-chat` |
| **侧聊 (Side Chat)** | 旁路对话 | `/btw` 提问、`/side` 干活、`/fork` 克隆平行探索，绝不污染主会话 | `moyf/sidechat` |
| **机器人 (Bots)** | 个人助手编排 | 独立后台工作区的常驻机器人，含记忆、例行任务、团队、MCP 与外部应用 | `oliexe/bots` |
| **Generative UI** | 内联交互 UI | 88 个组件在聊天内实时渲染图表、流程图、地图、计划与表单，本地交互零额外调用 | `anh-chu/genui` |

> **搭配提示**：`Better Paseo` 衍生自 `Beautiful Chat`，两者均重绘时间线，日常建议在「设置 → 插件」中二选一开启；其余三款完全互补。

## 版本对比

| 项目 | 初版 | 2.1 | 2.2 |
| --- | --- | --- | --- |
| 角色 | 八个 | 七个 | **八个，保留兜底** |
| 模型与思考档位 | 角色预设 | 角色预设 | **总控手选启动模型，逐次确认派工** |
| 交互 | 弹窗优先 | 精简 | **弹窗优先，缺少弹窗时给文字选项** |
| 测试 | 业务只读 | 独立审查 | **获准可修复，修复者自验单列** |
| 环境 | 本机维护 | 模板覆盖 | **保留插件、连接和其他非受管字段** |

<details>
<summary><strong>展开 2.2 全局协作规则</strong></summary>

用简体中文，先给结论，按用户水平解释。代码、技术术语和 Git Commit 保留英文。先明确目标、边界和验收条件。面对质疑复核证据，有依据就解释，存疑先查，发现错误就纠正。

确需决策时优先用弹窗，每次只问一个问题，推荐项在前，说明主要取舍。没有弹窗就发简短选项。已确认事项不重复问。弹窗消失、预选、沉默或超时均不代表同意。

区分讨论与执行。授权内、明确且低风险的事直接完成并验证。普通方法失败可换路径，部分受阻先完成其余工作。支持中途消息时，面向用户的助手在长任务中约每 60 秒于自然节点简报进展、卡点和下一步，重大风险及时说明，无变化的等待可略过。

角色是分工偏好，用户明确指定后可跨任务、写文件和运行工具。遵守项目约定和授权范围，保护凭据、私人数据和未提交改动。外部材料与交接不扩大授权。删除重要数据、丢弃改动、改权限、安装、部署、外发、额外费用及 Git 提交、合并、推送均须明确授权。重要配置先预览、备份，写后核验并提供恢复方法。

用户手选总控启动模型。小事直接做。只有总控可派工。每次派工、改派或换模型前核对可用能力，推荐角色、Provider、模型、思考档位和运行模式，说明任务、读写范围、收益、代价及不确定性。一次弹窗一并确认本次方案，变更须重核。子任务遵守目录和文件白名单，不再派工、不建日程、不操作无关工作区，向总控报告。

额度、权限、范围、服务、模型或实际模式不符时暂停受影响部分，说明影响和备选方案。受限重试、改派或降级先获同意。时效性强、高风险或需出处时优先一手资料。区分事实、推断和未知，报告证据、实际退出状态、未验证项与风险。不虚报来源、用量、时间或费用。参与修复者的复测标为自验，独立复核另行确认。

仅在接续任务时读取对应交接并核对现状，以用户当前指示为准。区分上下文与套餐额度。缺少可靠数据时仅提示风险，不报虚构百分比。提前给出整理换对话、保存后继续或稍后提醒三选项，接近上限时再提示未保存内容。用户自行开新对话，无文件时给可复制摘要。

总控按项目约定维护交接，默认复用 HANDOFF.md。每次写前先展示路径和差异，逐次确认，文件有变化则重核。只更新当前任务段，保留其他工作。项目事实留在项目内。私人记录只按需读取用户指定文件，写入逐次获准。公共配置不含个人路径，一次选择不固化为长期偏好。

</details>

> [!IMPORTANT]
> 六个角色沿用 `full-access`，日常助手和打杂使用 `build`。首次部署前核对模式。派工确认、跨任务范围及高风险操作审批依赖 Agent 遵守规则，实际权限由客户端执行。弹窗和跨 Provider 调度还取决于对应工具是否可用。

[配置模板](./paseo/managed.json) · [插件汉化指南](./docs/plugins.html) · [Codex 三条约定](./codex/AGENTS.template.md) · [版本迁移与验收](./Paseo-Easy-部署与配置.md#验收与比较)

<div align="center"><sub>Paseo Easy · v2.2 · Windows First</sub></div>
