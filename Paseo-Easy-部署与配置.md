# Paseo Easy 部署与配置

[返回项目首页](./README.md) · [Paseo 配置源](./paseo/managed.json)

> Windows 和 macOS 共用五步向导和命令行模式。可按需开启本机已就绪的其他 Agent、4 款推荐插件、Better Paseo 翻译与本地语音，并支持为单个角色指定入口 Agent、权限模式、模型与思考强度。后续升级提示词时自动保留用户自选偏好。

## 首次运行

整包解压到本地普通目录，使用自己的账户打开终端并进入该目录。源码运行需要 Python 3.11 或更高版本，仅依赖标准库。

### macOS

免安装版使用 `Paseo-Easy-macOS.zip`，解压后双击 `Paseo-Easy.app`。无需安装 Python，向导使用默认浏览器。该包未做 Developer ID 签名或 Apple 公证，尚未经过 Mac 真机验证。若系统阻止启动，请先核对下载来源与发布页 SHA256。不要关闭系统安全防护。

向导不添加启动项。仅检查、预览或无变更退出时不会创建 Paseo Easy 报告或备份。应用配置后，备份与报告保存在下表所列目录。删除应用不会撤销配置或移除已安装的插件。系统、浏览器与第三方 CLI 可能自行生成记录。

#### 从源码运行

先用 `python3 --version` 核对版本。以下命令按需选择，第一条跳过外部 CLI，只检查文件并保存脱敏报告。

```sh
sh ./Paseo-Easy.command --offline --json
sh ./Paseo-Easy.command --mode check
sh ./Paseo-Easy.command --mode plan --astra
sh ./Paseo-Easy.command
```

无参数时在默认浏览器打开向导。保持终端打开，点击「完成」或关闭标签页即可退出服务。终端显示的本地地址含一次性令牌，请勿分享。命令行模式与 Windows 使用相同参数，例如 `sh ./Paseo-Easy.command --mode guided --scope paseo`。

Finder 启动时可能缺少终端环境变量。程序优先检查 PATH，并补查 `~/.local/bin`、`/opt/homebrew/bin`、`/usr/local/bin` 和 `~/.opencode/bin`。Paseo 入口不可用时还会检查 `/Applications` 和 `~/Applications` 中的 `Paseo.app/Contents/Resources/bin/paseo`。如果依赖版本管理器或自定义 home，请在已配置好环境的终端运行并核对预览路径。

### Windows

双击 `Paseo-Easy.exe` 或 `Paseo-Easy-Wizard.cmd` 打开向导，也可在 PowerShell 中先运行检查。

```powershell
.\Paseo-Easy.cmd --mode check
```

### 两个平台的检查项

| 检查内容 | 发现问题时如何处理 |
| --- | --- |
| Python | 从 [Python](https://www.python.org/downloads/) 获取对应系统版本，重新打开终端，确认 `py -3 --version` 或 `python3 --version` |
| Codex | 按 [Codex CLI](https://developers.openai.com/codex/cli/) 安装、启动并登录。仅使用桌面版且找不到 CLI 时跳过 Codex 写入 |
| Paseo | 安装并启动 [Paseo](https://paseo.sh/)，完成首次初始化，保持本地服务在线。PATH 入口失效会尝试桌面版自带的 CLI |
| Antigravity、OpenCode | 根据 [Paseo Provider 文档](https://paseo.sh/docs/providers) 配置所需客户端，分别确认 `agy models` 和 `opencode auth list`。某个必要入口未就绪时，Paseo 模块跳过写入，Codex 可单独运行 |
| Git、Node、npm | 检测工具版本，按各客户端安装方式补齐所需项。脚本不会自动安装依赖或索取密钥 |

常规检查会调用本机 CLI。它们可能访问服务、更新缓存。只想看文件时运行 `.\Paseo-Easy.cmd --offline --json`，此方式只支持 check 和 plan。两者都只写本地报告。无模型推理请求。

## 确认读取位置

| 配置 | 定位优先级 | 写入边界 |
| --- | --- | --- |
| Codex | `CODEX_HOME` → 用户目录下的 `.codex` | 全局 AGENTS.md、config.toml |
| Paseo | `--paseo-home` → `PASEO_HOME` → 用户目录下的 `.paseo` | 本机服务 home 下的 config.json |
| 指定项目 | `--project` 后接目录绝对路径 | 只读规则链及指定目录下的配置 |
| Windows 报告与备份 | `%LOCALAPPDATA%\PaseoEasy` | reports 存摘要，backups 存私有原件 |
| macOS 报告与备份 | `~/Library/Application Support/PaseoEasy` | reports 存摘要，backups 下的每次备份目录权限为 `0700` |

存在 `PASEO_HOST`、服务状态不明、目录不一致、文件含链接或版本不兼容时，相关修改跳过。脚本不扫描全盘，不修改注册表或系统环境变量。非标准项目根标记、受管策略与客户端附加指令须由 Agent 或本人再核对。

## 选择执行方式

**引导式** 适合首次部署。检查、预览、确认、备份、应用、回读在一次运行内完成。使用 `--astra` 将 Codex 默认模型迁移到 GPT-6.3 Astra。去掉该参数即可保留默认模型，Paseo 仍按会话独立选模。

```powershell
.\Paseo-Easy.cmd --mode guided --astra
```

**无人值守** 运行 `.\Paseo-Easy-Auto.cmd`，等同于 `.\Paseo-Easy.cmd --mode auto`。启动即授权 Codex 默认模型迁移与 Paseo 整份替换。Codex 保留私人规则和未知字段。Paseo 保留所有非受管环境设置。自动模式不接受私有候选。缺失的 Paseo 配置默认不创建，确认本机服务与目标目录后，可用主入口附加 `--init-paseo`。

**拆分运行** 可先完成 Codex，再配置 Paseo。下方使用等价的 PowerShell 入口。若系统限制 ps1，直接使用 cmd 主入口即可。

```powershell
.\Paseo-Easy.ps1 -Mode guided -Scope codex -Astra
.\Paseo-Easy.ps1 -Mode guided -Scope paseo
```

## Codex 全面重制

1. 检查全局 override、基础规则、项目链及大小风险，盘点 Skills、MCP、Hooks、自定义 Agent、插件和自动记忆状态。数量是文件或配置层面的统计，实际启用情况应以客户端为准。
2. 全局规则为空且无冲突时，写入 [三条约定](./codex/AGENTS.template.md)。非空私人规则、有效 override、旧指令来源交由 Agent 复核。基础模板覆盖独立判断、完成任务、进度汇报。
3. 对支持的原生简单 TOML，迁移默认模型并移除旧的 ultrafast 服务档位，采用默认值。本地 pro 思考档位与 API 的模式字段含义可能不同，遇到时保留并提示复核。保留审批、沙箱、信任目录、其他有效字段。自定义路由与指定 profile 跳过。单独运行 Codex 模块时，登录检查不能证明账号拥有目标模型，请先在客户端核实。
4. **自动记忆由本人清空**。先确定哪些长期约定应写入经审阅的规则，再进入 Codex 官方设置中的个性化与记忆管理，核对清除范围和关联的 Computer History 后自行确认。文件备份无法恢复此操作。脚本只报告开关和目录状态，不清空、不切换开关。私人 Markdown 记录另行管理。

### 已有复杂规则时交给 Agent

在项目根目录向有本地终端权限的 Agent 发送下列指令。

> 读取 codex/Codex 全面重制.json，按其中的步骤直接检查本机 Codex。先交付逐项脱敏差异，保留必要约束。候选只放在本机私有目录，等我批准具体差异后用 guided 应用。不要改其他工具，不清理自动记忆。

任务 JSON 供 Agent 解读。不要将它导入 Paseo 或覆盖 Codex 配置。先以当前规则为基线，每次只精简一类过时约束。脚本支持完整规则候选、受限 TOML 候选以及逐项关闭 MCP。脚本不会改动 Skill、Hook、插件、自定义 Agent 或系统策略文件。

```powershell
# 路径替换为已审阅的本地候选。只改规则时删去 --config-draft 及其路径
.\Paseo-Easy.cmd --mode plan --scope codex --rules "D:\Private\AGENTS.md" --config-draft "D:\Private\config.toml" --json
# 仅在批准后使用上一步返回的 token。任一目标或候选变化后重新预览
.\Paseo-Easy.cmd --mode guided --scope codex --rules "D:\Private\AGENTS.md" --config-draft "D:\Private\config.toml" --approve "替换为预览标识"
```

`--config-draft` 和 `--astra` 二选一。报告只列变更字段及文件哈希，查看具体私有文本差异应使用本机比较工具。禁止把含凭据的候选、备份或原始输出提交到仓库。

## Paseo 整份替换

运行 `.\Paseo-Easy.cmd --mode plan --scope paseo` 查看预览。引导和自动入口使用同一套重建逻辑。

1. 核对运行中的本地服务、配置目录及版本，检查各角色初始 Provider、模式和非空模型目录。遇到缺失的能力或入口，报告原因并暂停 Paseo 写入。
2. [managed.json](./paseo/managed.json) 提供全局协作规则和八个角色。只重建 `daemon.appendSystemPrompt` 与 `daemon.agentProfiles`。原文件中插件、连接、跨域、中继、应用设置、工具、Provider、模型展示、后台元数据和未识别字段按原值保留，包括字段缺失的状态。原文件不存在时，显式指定 `--init-paseo` 才会用整份模板初始化。
3. 使用公开默认版本的指纹识别原版与 2.1 配置。若存在其他自定义角色、私人全局提示或自定义角色字段，保留原件并停止 Paseo 写入。请先在本机审阅差异，避免丢失私有内容。
4. 核对所有非受管字段后生成完整候选。重新检查本机服务、源文件与预览是否一致。备份并验证原件、原子替换、回读校验，再请求本机服务重载。不会自动重启。
5. 在新会话选择总控和初始模型。Profile 以 Provider 作为入口，省略固定模型与思考档位。按任务核对当前可用模型、模式、思考档位及代价，确认后再派工。总控可通过受支持的 Paseo 工具或已授权的 CLI 传递任务。实际选项以本机客户端为准。

### 能力与权限

- 六个角色沿用 full-access，日常助手与打杂使用 build。该模式会影响底层工具权限。高风险操作须有相应授权。仅总控派工、逐次确认和跨角色写入边界属于协作提示。它们没有操作系统级隔离或独立的程序拦截。
- 原版与首次初始化模板仅在 Antigravity 开启 Paseo 工具。其他入口运行前须核对能否派工，不能派工时报告限制并继续独立工作。真实弹窗能力取决于客户端，缺少支持时用简短选项。
- 现有配置沿用原后台元数据策略。首次初始化模板为标题和草稿设置 OpenCode DeepSeek Flash，后台生成可能涉及上下文外发或费用。部署过程不发起推理。
- Agent 拒绝静默换模型和自动改派。用户明确指定后可跨职责。测试获准后可修复业务代码，复测记为自验。交接文件更新先展示差异并获确认。

## 验收与比较

看报告中的 `written`、`skipped`、`manual`、`backup_ids` 和 `reload`。退出码 0 表示该命令完成，预览仍须检查跳过项。2 表示命令被阻止或参数错误。3 表示应用有跳过项、重载待核实或报告未保存。再次以相同参数 plan，若客户端未改写文件，替换后应无新增差异。

验证真实效果需要本人授权模型调用。使用同一份脱敏材料、任务、模型和思考档位对照新旧提示。再单独比较角色分工，避免同时改变多个因素。

| 任务 | 验收标准 |
| --- | --- |
| 轻量摘要 | 无派工，无额外写入，准确保留关键事实 |
| 小型缺陷修复 | 编码角色按指定范围修改，测试可复现，记录完成时间和费用 |
| 独立审查 | 在新会话检查已知缺陷，记录命中、误报和遗漏，确认无业务文件改动 |

## 回滚与排错

按写入顺序分别备份 Codex、Paseo。按报告 `backup_ids` 逆序逐个恢复，保持原有 home 设置。只有发生变更的模块才有编号。

```powershell
.\Paseo-Easy.cmd --mode rollback --run-id "替换为单个备份编号"
```

macOS 使用同一份报告中的备份编号。

```sh
sh ./Paseo-Easy.command --mode rollback --run-id "替换为单个备份编号"
```

回滚核对路径、原件和写入后的哈希。后续人工修改会阻止覆盖，请在本机比较备份和现状。回滚本身也会备份被替换的内容。恢复 Paseo 后自行重载或重启客户端并新建会话。遇到中断，按 backups 对应目录中的 journal.json 逐项核对。禁止将备份外发。

## 维护与参考

```powershell
python -B -m unittest discover -s tests -v
```

macOS 使用 `python3 -B -m unittest discover -s tests -v`。测试使用临时目录和模拟 CLI，覆盖当前平台启动器、配置写入和回滚。未覆盖真实推理、账户权限或插件运行效果。

在已准备好 Python 3.11+ 和 PyInstaller 6 的 Mac 上执行 `sh scripts/build_macos.sh`，脚本先跑测试再构建 `dist/Paseo-Easy.app`。双击该应用会打开浏览器向导。构建目标沿用当前 Python 的架构，未配置 Developer ID 签名或公证。

跨平台生成双架构免安装包时，先运行全量测试，再执行 `python -B scripts/package_macos.py`。脚本从 Astral 的 python-build-standalone 发布页下载固定版本的 CPython 与许可文件，核验 SHA256 后写入 `dist/Paseo-Easy-macOS.zip`。构建机需要支持 zstd 的 tar。运行端无需这些构建工具。

[GPT-6.3 Astra 迁移](https://developers.openai.com/api/docs/guides/latest-model/gpt-6.3-astra.md) · [AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md) · [记忆管理](https://learn.chatgpt.com/docs/customization/memories?surface=app) · [Paseo 配置](https://paseo.sh/docs/configuration) · [角色配置](https://paseo.sh/docs/agent-profiles)
