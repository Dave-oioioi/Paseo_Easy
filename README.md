<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.svg" />
  <img alt="Paseo Easy" src="./assets/hero-dark.svg" width="100%" />
</picture>

<br />

**为 Paseo 一键配置多 Agent 协作规范**

[快速上手](#快速上手) &nbsp;·&nbsp; [角色矩阵](#角色矩阵) &nbsp;·&nbsp; [配套插件](#配套插件) &nbsp;·&nbsp; [安全与边界](#安全与边界) &nbsp;·&nbsp; [完整部署文档 →](./Paseo-Easy-部署与配置.md)

</div>

---

## 快速上手

新机无需旧电脑、原仓库或额外脚本。将 [`Paseo-Easy-部署与配置.md`](./Paseo-Easy-部署与配置.md) 发送给具备本地文件与终端权限的 Agent，并附上下列指令：

> 请读取这份 Markdown 文件，检查当前电脑环境，按照文档中的标准配置部署 Paseo。保留已有私人数据，遇到缺失依赖或模型不可用时先向我确认，完成后逐项验证并汇报结果。

1. **审阅预览** — 确认 Agent 展示的字段差异与受影响配置，再授权写入。
2. **官方登录** — 如需登录服务，直接在官方客户端完成，勿向 Agent 提供密钥或备份。
3. **开始使用** — 新建会话选择 **总控调度**；轻量闲聊可手选 **日常助手**。

---

## 角色矩阵

默认启用 `antigravity`、`codex`、`opencode` 三个 Provider 及四组内置工具，元数据草稿统一由 `deepseek-flash` 生成。

| 角色 | Profile ID | 模型 | 模式 / 档位 | 定位 |
| :--- | :--- | :--- | :---: | :--- |
| **总控调度** | `paseo-easy-coordinator` | `gemini-4-neon` | `full-access` · `high` | 主入口与唯一编排角色 |
| **日常助手** | `paseo-easy-daily` | `deepseek-flash` | `build` · `default` | 独立轻量对话，不自动路由 |
| **编码** | `paseo-easy-coder` | `gpt-6.3-astra` | `full-access` · `medium` | 实现、重构与缺陷修复 |
| **测试** | `paseo-easy-tester` | `gpt-6.3-astra` | `full-access` · `medium` | 独立验收与只读代码审查 |
| **顾问** | `paseo-easy-advisor` | `claude-opus-5-5` | `full-access` · `high` | 重大架构与高风险决策 |
| **资料** | `paseo-easy-research` | `gemini-4-hydrogen` | `full-access` · `high` | 多源调研与事实核查 |
| **打杂** | `paseo-easy-operator` | `deepseek-flash` | `build` · `default` | 批量清洗、转换与轻量脚本 |
| **兜底** | `paseo-easy-fallback` | `gemini-4-hydrogen` | `full-access` · `high` | 经确认的应急替补接续 |

---

## 配套插件

默认开启 `pluginsEnabled` 并通过官方插件源安装以下三款扩展（需 Paseo `>=0.17.0`）：

| 插件 | 安装来源 | 作用 |
| :--- | :--- | :--- |
| **Better Paseo** | `roundreddot/better-paseo` | 跨端 Tasks 看板与更清晰的语法高亮时间线 |
| **Generative UI** | `anh-chu/genui` | 对话内联渲染图表、流程图、表单与交互卡片 |
| **Usage Monitor** | `aborakati/usage-monitor` | 模型用量限额、余额与历史监控 |

---

## 安全与边界

| 维度 | 机制 |
| :--- | :--- |
| **完整性校验** | 内置 JSON 配置包采用 LF + UTF-8 的 SHA-256 校验，防截断与误改 |
| **增量合并** | 仅更新受管字段与八个 Profile ID，完整保留私人设置、插件与历史记录 |
| **预览核验** | 写前预览字段差异并留存本地备份，原子替换后回读核验 |
| **显式授权** | 派工、高成本调用、安装依赖及 Git 提交/推送均需确认，禁止静默降级 |

---

## 仓库结构

```text
.
├── README.md                    # 项目总览
├── Paseo-Easy-部署与配置.md     # 完整部署流程、提示词阅读版与机器可读 JSON 配置包
└── assets/                      # 自适应深浅色矢量题图
```

<div align="center">
  <sub>Paseo Easy · Snapshot 2026-12-16 · Windows x64 Verified / macOS Pending</sub>
</div>
