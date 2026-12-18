"""Codex-only inspection, global guidance and reviewed TOML migration."""
import os
import re
import tomllib
from collections import Counter
from pathlib import Path

from .storage import Blocked, local, parse, read

ASTRA = "gpt-6.3-astra"
GUIDE = "AGENTS.md"
OVERRIDE = "AGENTS.override.md"
DRAFT_KEYS = {"model", "model_reasoning_effort", "service_tier", "developer_instructions",
              "model_instructions_file", "compact_prompt", "model_verbosity",
              "model_context_window", "model_auto_compact_token_limit"}


def toml(data):
    return tomllib.loads((data or b"").decode("utf-8-sig"))


def skill_counts(folders):
    names = Counter()
    skipped = 0
    for folder in set(folders):
        if not folder.is_dir():
            continue
        try:
            for root, dirs, files in os.walk(local(folder)):
                path = Path(root)
                keep = []
                for name in dirs:
                    if name in {".git", "node_modules", "__pycache__", ".venv"}:
                        continue
                    try:
                        local(path / name)
                        keep.append(name)
                    except (Blocked, OSError):
                        skipped += 1
                dirs[:] = keep if len(path.relative_to(folder).parts) < 8 else []
                if "SKILL.md" in files:
                    names[path.name.casefold()] += 1
        except (Blocked, OSError):
            skipped += 1
    return {"found": sum(names.values()), "same_folder_names": sum(n > 1 for n in names.values()),
            "skipped_links_or_dirs": skipped}


def hooks_summary(path):
    try:
        obj = parse(read(path) or b"{}")
    except (ValueError, Blocked):
        return {"state":"需人工检查"}
    if not isinstance(obj, dict):
        return {"state":"需人工检查"}
    return {"state":"存在" if obj else "未发现",
            "events":len(obj),
            "handlers":sum(len(v) if isinstance(v, list) else int(bool(v)) for v in obj.values())}


def chain(home, project, cfg):
    docs = []
    if cfg.get("developer_instructions") is not None:
        value = cfg.get("developer_instructions")
        n = len(value.encode()) if isinstance(value, str) else 0
        docs.append({"scope":"global", "file":"config.toml instructions", "state":"selected" if n else "empty", "bytes":n})
    files = [(home, [OVERRIDE, GUIDE])]
    if project:
        cwd = local(Path(project).absolute())
        if not cwd.is_dir():
            raise Blocked("项目工作目录不存在")
        folders = [cwd, *cwd.parents]
        idx = next((i for i, d in enumerate(folders) if (d / ".git").exists()), 0)
        fallback = cfg.get("project_doc_fallback_filenames", [])
        if not isinstance(fallback, list) or any(not isinstance(x, str) or not x
                or x in (".", "..") or any(c in x for c in "/\\:") for x in fallback):
            raise Blocked("规则回退名称需复核")
        files.extend((d, [OVERRIDE, GUIDE, *fallback]) for d in reversed(folders[:idx+1]))
    report = docs
    for i, (folder, candidates) in enumerate(files):
        active = False
        for name in dict.fromkeys(candidates):
            data = read(folder / name)
            if data is None:
                continue
            content = data.decode("utf-8-sig").strip()
            state = "empty" if not content else "shadowed" if active else "selected"
            report.append({"scope": "global" if i == 0 else "project-" + str(i),
                           "file": name if name in (GUIDE, OVERRIDE) else "fallback",
                           "state": state, "bytes": len(data)})
            active |= bool(content)
    return report


def known_model(value):
    return value if isinstance(value, str) and re.fullmatch(r"gpt-[0-9.]+(?:-astra)?", value) else "自定义或未设"


def managed_edit(data, original):
    """Touch simple top-level scalar assignments only, then prove semantic equivalence."""
    source = (data or b"").decode("utf-8-sig")
    if "model" in original and not isinstance(original["model"], str):
        raise Blocked("TOML 把 model 定义为表，保留配置并交由 Agent 审阅")
    desired = dict(original, model=ASTRA)
    native = original.get("model_provider") in (None, "openai") and not original.get("openai_base_url")
    if native and original.get("service_tier") == "ultrafast":
        desired.pop("service_tier")
    lines = source.splitlines(keepends=True)
    if "model" not in original:
        lines.insert(0, 'model = "' + ASTRA + '"\n')
    for i, line in enumerate(lines):
        if line.lstrip().startswith("["):
            break
        m = re.fullmatch(r'''(\s*(model|service_tier)\s*=\s*)("[^"]*"|'[^']*')([ \t]*(?:#[^\r\n]*)?)(\r?\n)?''', line)
        if m and m[2] in original and original[m[2]] != desired.get(m[2]):
            lines[i] = ((m[1] + '"' + ASTRA + '"') if m[2] == "model" else "") + m[4] + (m[5] or "")
    result = "".join(lines).encode("utf-8-sig" if data and data.startswith(b"\xef\xbb\xbf") else "utf8")
    if toml(result) != desired:
        raise Blocked("复杂 TOML 需 Agent 提供经审阅的候选，保留原文件")
    return result


def same_value(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_value(v, b[k]) for k,v in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(same_value(x,y) for x,y in zip(a,b))
    return a == b


def changes_to_config(base, proposal):
    changed = []
    for key in sorted(set(base) | set(proposal)):
        if same_value(base.get(key), proposal.get(key)):
            continue
        if key in DRAFT_KEYS:
            if key == "model" and proposal.get(key) != ASTRA:
                raise Blocked("仅支持迁移到目标 Astra 模型")
            if key in {"developer_instructions", "compact_prompt", "model_instructions_file"} and key in proposal:
                raise Blocked("仅可移除已获准的旧指令，将新规则写入规则草案")
            if key in proposal and key != "model":
                if key in ("model_context_window", "model_auto_compact_token_limit"):
                    if type(proposal[key]) is not int or proposal[key] < 1:
                        raise Blocked("窗口参数无效")
                elif proposal[key] not in {
                    "model_reasoning_effort": ("low","medium","high","xhigh","max"),
                    "service_tier": ("fast","default"), "model_verbosity": ("low","medium","high")
                }.get(key, ()):
                    raise Blocked("未识别的模型选项")
            changed.append(key)
        elif key == "mcp_servers":
            old, new = base[key], proposal[key]
            if old.keys() != new.keys():
                raise Blocked("禁止增删 MCP 定义")
            for server, cfg in old.items():
                if not same_value(cfg, new[server]):
                    if not same_value(dict(cfg, enabled=False), new[server]):
                        raise Blocked("MCP 仅支持经批准的逐项停用")
                    changed.append("mcp_servers.[已隐藏].enabled")
        else:
            raise Blocked("候选 TOML 涉及非受管字段")
    return changed


def build(plan, args, info, root):
    home = plan.targets["toml"].parent
    if not local(home).is_dir():
        plan.audit["codex"] = {"config":"CODEX_HOME 不存在","status":"跳过写入"}
        plan.skip("Codex", "未发现有效 Codex home，需先安装并正常启动")
        return
    data = read(plan.targets["toml"])
    cfg = toml(data)
    docs = chain(home, args.project, cfg)
    size = sum(d["bytes"] for d in docs if d["state"] == "selected")
    flags = cfg.get("features", {})
    memory = cfg.get("memories", {})
    agents = cfg.get("agents", {})
    agent_files = list(local(home / "agents").glob("*.toml"))
    files = local(home / "hooks.json")
    user_skills = Path.home() / ".agents" / "skills"
    project_root = local(Path(args.project).absolute()) if args.project else None
    project_configs = [p for p in (
        project_root / ".codex/config.toml" if project_root else None,
        project_root / ".codex/config.local.toml" if project_root else None
    ) if p and p.is_file()]
    layer_overrides = []
    for layer in [plan.targets["toml"], *project_configs]:
        try:
            layer_cfg = toml(read(layer) or b"")
            layer_overrides.append({
                "scope": "global" if layer == plan.targets["toml"] else "project",
                "model": known_model(layer_cfg.get("model")),
                "developer_instructions": "已配置" if layer_cfg.get("developer_instructions") else "未发现",
                "model_instructions_file": "已配置" if layer_cfg.get("model_instructions_file") else "未发现",
                "mcp_servers": len(layer_cfg.get("mcp_servers", {})),
                "hooks": "已配置" if layer_cfg.get("hooks") else "未发现"
            })
        except (ValueError, Blocked):
            layer_overrides.append({"scope":"需人工检查","config":"格式无法核实"})
    plugins = cfg.get("plugins", {})
    marketplaces = cfg.get("marketplaces", {})
    report = {
        "custom_route": bool(cfg.get("openai_base_url") or cfg.get("model_catalog_json")
                             or os.getenv("OPENAI_BASE_URL") or cfg.get("model_provider") not in (None,"openai")),
        "home_source": "CODEX_HOME" if os.getenv("CODEX_HOME") else "default",
        "config": "present" if data is not None else "absent",
        "model": known_model(cfg.get("model")),
        "effort": cfg.get("model_reasoning_effort") if cfg.get("model_reasoning_effort")
                  in ("low","medium","high","xhigh","max","pro") else "默认或自定义",
        "instruction_chain": docs,
        "instruction_overrides": layer_overrides,
        "possible_truncation": size >= int(cfg.get("project_doc_max_bytes", 32768)),
        "model_instructions_file": "已配置" if cfg.get("model_instructions_file") else "未发现",
        "old_directives": sorted(k for k in cfg if k in DRAFT_KEYS - {"model","model_reasoning_effort","service_tier"}),
        "skills": skill_counts([home / "skills", home / "plugins", user_skills,
                                project_root / ".agents/skills" if project_root else home / "missing",
                                project_root / ".codex/skills" if project_root else home / "missing"]),
        "mcp": {"configured": len(cfg.get("mcp_servers", {})),
                "disabled": sum(v.get("enabled") is False for v in cfg.get("mcp_servers", {}).values())},
        "hooks": {"file": hooks_summary(files),
                  "inline_events": len(cfg.get("hooks", {}))
                                   if isinstance(cfg.get("hooks"), dict) else 0,
                  "notify": "已配置" if cfg.get("notify") else "未发现"},
        "custom_agents": {"toml_files": len(agent_files), "inline": sum(isinstance(x, dict) for x in agents.values())},
        "plugins": {"configured": len(plugins) if isinstance(plugins, (dict, list)) else 0,
                    "marketplaces": len(marketplaces) if isinstance(marketplaces, (dict, list)) else 0},
        "memory": {k: v if type(v) is bool else "unknown" for k,v in (
            ("feature", flags.get("memories")), ("use", memory.get("use_memories")),
            ("generate", memory.get("generate_memories")))},
    }
    report["memory"].update({d: local(home / d).is_dir() for d in ("memories","memories_v2")})
    plan.audit["codex"] = report
    plan.manual.append("清空自动记忆仅由本人在官方设置确认，可能同时清除 Computer History，文件回滚无法恢复。")
    if any([report["old_directives"], report["hooks"]["file"]["state"] == "存在",
            report["hooks"]["inline_events"],
            report["hooks"]["notify"] == "已配置", report["skills"]["same_folder_names"], agent_files,
            report["mcp"]["configured"], report["custom_agents"]["inline"],
            report["plugins"]["configured"]]):
        plan.manual.append("参照《Codex 全面重制》核查旧指令、Skills、MCP、Hooks 与自定义 Agent。未自动删除。")
    if info["offline"] or not re.match(r"^\d+\.", info["tools"].get("codex", "")):
        plan.skip("Codex", "离线或 CLI 未就绪，保留配置")
        return
    if info["auth"].get("codex") == "需核实登录":
        plan.skip("Codex 登录", "请通过官方客户端登录，跳过模型切换")
    current = read(plan.targets["rules"])
    template = (root / "codex/AGENTS.template.md").read_text(encoding="utf8").encode()
    apply_rules = getattr(args, "apply_rules", True)
    if not apply_rules and not args.rules:
        pass
    elif any(d["scope"] == "global" and d["file"] == OVERRIDE and d["state"] == "selected" for d in docs):
        plan.skip("AGENTS.md", "全局 override 生效，需先人工整合")
    elif args.rules:
        candidate = read(Path(args.rules).absolute())
        if not candidate or not candidate.decode("utf-8-sig").strip():
            raise Blocked("规则草案缺失或为空")
        plan.change("rules", current, candidate, ["经审阅的全局规则全文"])
    elif current is None or not current.decode("utf-8-sig").strip():
        if any(cfg.get(k) for k in ("developer_instructions","model_instructions_file","compact_prompt")):
            plan.skip("AGENTS.md", "已有指令来源，请审阅后使用 --rules")
        else:
            plan.change("rules", current, template, ["新增三条全局工作约定"])
    elif current.decode("utf-8-sig").strip() != template.decode().strip():
        plan.skip("AGENTS.md", "已有私人规则，保留原文，合并后可传 --rules")
    if args.astra and report["effort"] == "pro":
        plan.skip("config.toml", "无法确认本地 pro 档位兼容性，请审阅后使用候选配置")
        return
    if args.mode == "auto" and args.astra and cfg.get("model") != ASTRA:
        if cfg.get("model") is not None and not re.fullmatch(r"gpt-(?:[45](?:[.]\d+)?|6[.][012](?:-astra)?)", known_model(cfg["model"])):
            plan.skip("config.toml", "当前模型无法识别，保留并交由人工审阅")
            return
        catalog = info.get("providers", {}).get("codex", {})
        if catalog.get("available") and ASTRA not in catalog.get("models", {}):
            plan.skip("config.toml", "可用目录未列出目标模型，保留现有默认模型")
            return
    if args.astra and not args.config_draft:
        proposal = managed_edit(data, cfg)
        keys = changes_to_config(cfg, toml(proposal))
    elif args.config_draft:
        proposal = read(Path(args.config_draft).absolute())
        if not proposal:
            raise Blocked("缺少 TOML 候选")
        keys = changes_to_config(cfg, toml(proposal))
        if not keys:
            return
    else:
        if cfg.get("model") != ASTRA or cfg.get("service_tier") == "ultrafast":
            plan.manual.append("如需迁移本机默认模型，核实当前账号支持目标模型后在预览与应用时同时指定 --astra。")
        return
    if "model" in keys and info["auth"].get("codex") != "已配置，未验证推理":
        plan.skip("config.toml", "当前登录未核实，跳过模型变更")
        return
    if ("model" in keys or args.astra) and (cfg.get("profile") or cfg.get("model_provider") not in (None,"openai")
                            or cfg.get("openai_base_url") or cfg.get("model_catalog_json") or os.getenv("OPENAI_BASE_URL")):
        plan.skip("config.toml", "使用指定 profile 或自定义 Provider，需单独核对模型")
        return
    if keys:
        plan.change("toml", data, proposal, keys)
