"""Plan an exact, backed-up replacement of Paseo config.json."""

import copy
import json

from .probe import supports, triple
from .storage import Blocked, encoded, parse, read, sha


def validate(obj):
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != 1:
        raise Blocked("需由 Paseo 初始化 v1 配置")
    for attr in ("daemon", "agents"):
        if not isinstance(obj.get(attr, {}), dict):
            raise Blocked("配置结构不兼容")
    daemon = obj.get("daemon", {})
    profiles = daemon.get("agentProfiles", [])
    if not isinstance(profiles, list) or any(
        not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k].strip()
        for k in ("id", "name", "provider")) for p in profiles
    ) or len({p["id"] for p in profiles}) != len(profiles):
        raise Blocked("角色缺少必需字段或 ID 重复")
    if not isinstance(daemon.get("appendSystemPrompt", ""), str):
        raise Blocked("全局规则类型不兼容")
    if not isinstance(obj.get("agents", {}).get("providers", {}), dict):
        raise Blocked("Provider 结构不兼容")
    return obj


RECOMMENDED_PLUGINS = (
    {"id": "better-paseo", "name": "Better Paseo", "registry": "roundreddot/better-paseo", "desc": "泳道看板 + 时间线 + 翻译"},
    {"id": "genui", "name": "Generative UI", "registry": "anh-chu/genui", "desc": "聊天内联图表、计划与表单"},
    {"id": "paseo-bots", "name": "Bots", "registry": "oliexe/bots", "desc": "独立工作区常驻机器人"},
    {"id": "paseo-sidechat", "name": "Side Chat", "registry": "moyf/sidechat", "desc": "/btw /side /fork 旁路对话"},
)

DEFAULT_BETTER_TRANSLATION = {
    "enabled": True,
    "mode": "free",
    "freeService": "automatic",
    "endpoint": "",
    "endpointModel": "",
    "customModel": False,
    "disableThinking": True,
    "provider": "",
    "model": "",
    "thinkingOptionId": "",
    "targetLanguage": "interface",
}

DEFAULT_VOICE_FEATURES = {
    "dictation": {
        "enabled": True,
        "stt": {
            "provider": "local",
            "model": "sense-voice-int8",
        },
    },
    "voiceMode": {
        "enabled": True,
        "stt": {
            "provider": "local",
            "model": "sense-voice-int8",
        },
        "tts": {
            "provider": "local",
            "model": "kokoro-int8-multi-lang-v1_1",
        },
    },
}


def policy(root):
    data = read(root / "paseo" / "managed.json")
    if not data:
        raise Blocked("缺少目标配置")
    spec = validate(parse(data))
    roles = spec["daemon"]["agentProfiles"]
    required = {"coordinator", "daily", "coder", "tester", "advisor", "research", "operator", "fallback"}
    if {role["id"] for role in roles} != {"paseo-easy-" + k for k in required}:
        raise Blocked("目标配置的八个角色不完整")
    if not spec["daemon"].get("appendSystemPrompt") or not spec["daemon"].get("tools"):
        raise Blocked("目标协作提示或工具配置缺失")
    if any(not r.get("systemPrompt") or not r.get("modeId")
           or ("model" in r and (not isinstance(r["model"], str) or not r["model"].strip()))
           or ("thinkingOptionId" in r and (not isinstance(r["thinkingOptionId"], str) or not r["thinkingOptionId"].strip()))
           for r in roles):
        raise Blocked("角色必须具备职责、模式及合法的模型选项")
    return spec


def fingerprint(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode())


MANAGED_ROLE_KEYS = ("id", "name", "notes", "systemPrompt", "color")
USER_PREF_KEYS = ("provider", "modeId", "model", "thinkingOptionId")


def managed_role_part(role):
    return {k: role.get(k) for k in MANAGED_ROLE_KEYS if k in role}


def environment(obj):
    """Everything outside the two managed keys must round-trip unchanged."""
    result = copy.deepcopy(obj)
    daemon = result.setdefault("daemon", {})
    daemon.pop("agentProfiles", None)
    daemon.pop("appendSystemPrompt", None)
    return result


def _merge_roles(existing_roles, target_roles, known, role_overrides=None):
    expected = {r["id"]: r for r in target_roles}
    existing_map = {}
    for role in existing_roles:
        key = role["id"]
        if key not in expected:
            raise Blocked("存在私有角色或角色定制，未覆盖原文件")
        exact_known = (
            role == expected[key]
            or any(fingerprint(role) == rev["profiles"].get(key) for rev in known.values())
        )
        same_managed = (
            managed_role_part(role) == managed_role_part(expected[key])
            and set(role.keys()).issubset(set(MANAGED_ROLE_KEYS) | set(USER_PREF_KEYS))
        )
        if not exact_known and not same_managed:
            raise Blocked("存在私有角色或角色定制，未覆盖原文件")
        existing_map[key] = role

    overrides = role_overrides or {}
    merged = []
    for base in target_roles:
        role = copy.deepcopy(base)
        prev = existing_map.get(role["id"])
        # Preserve user-selected provider/mode/model/thinking across upgrades when managed fields match
        if prev is not None and managed_role_part(prev) == managed_role_part(base):
            for k in USER_PREF_KEYS:
                if k in prev and prev[k] is not None and str(prev[k]).strip():
                    role[k] = prev[k]
        ov = overrides.get(role["id"])
        if isinstance(ov, dict):
            if "provider" in ov and isinstance(ov["provider"], str) and ov["provider"].strip():
                role["provider"] = ov["provider"].strip()
            if "modeId" in ov and isinstance(ov["modeId"], str) and ov["modeId"].strip():
                role["modeId"] = ov["modeId"].strip()
            if "model" in ov:
                model_val = (ov["model"] or "").strip() if isinstance(ov["model"], str) else ""
                if model_val:
                    role["model"] = model_val
                    think_val = (ov.get("thinkingOptionId") or "").strip() if isinstance(ov.get("thinkingOptionId"), str) else ""
                    if think_val:
                        role["thinkingOptionId"] = think_val
                    else:
                        role.pop("thinkingOptionId", None)
                else:
                    role.pop("model", None)
                    role.pop("thinkingOptionId", None)
            elif "thinkingOptionId" in ov and role.get("model"):
                think_val = (ov["thinkingOptionId"] or "").strip() if isinstance(ov["thinkingOptionId"], str) else ""
                if think_val:
                    role["thinkingOptionId"] = think_val
                else:
                    role.pop("thinkingOptionId", None)
        merged.append(role)
    return merged


def _apply_provider_toggles(complete, enabled_providers, info):
    if not enabled_providers:
        return []
    changed = []
    providers_info = (info or {}).get("providers") or {}
    agents_cfg = complete.setdefault("agents", {})
    providers_cfg = agents_cfg.setdefault("providers", {})
    for pid, want in enabled_providers.items():
        if not isinstance(pid, str) or not pid.strip() or not isinstance(want, bool):
            raise Blocked("Agent Provider 开关参数无效")
        pdata = providers_info.get(pid, {})
        if want and not (pdata.get("available") or pdata.get("status") == "available"):
            raise Blocked(f"Agent {pid} 未就绪，无法开启")
        entry = providers_cfg.get(pid)
        if not isinstance(entry, dict):
            entry = {}
            providers_cfg[pid] = entry
        if entry.get("enabled") is not want:
            entry["enabled"] = want
            changed.append((pid, want))
    return changed


def _apply_plugin_toggles(complete, plugin_toggles):
    if not plugin_toggles:
        return [], []
    changed = []
    missing_to_install = []
    reg_map = {p["id"]: p["registry"] for p in RECOMMENDED_PLUGINS}
    want_any = any(bool(v) for v in plugin_toggles.values())
    if want_any and complete.get("pluginsEnabled") is not True:
        complete["pluginsEnabled"] = True
        changed.append(("pluginsEnabled", True))
    plugins_cfg = complete.get("plugins")
    if not isinstance(plugins_cfg, dict):
        plugins_cfg = {}
    for pid, want in plugin_toggles.items():
        if not isinstance(pid, str) or not pid.strip() or not isinstance(want, bool):
            continue
        entry = plugins_cfg.get(pid)
        if isinstance(entry, dict):
            if entry.get("enabled") is not want:
                entry["enabled"] = want
                changed.append((pid, want))
        elif want and pid in reg_map:
            missing_to_install.append({"id": pid, "registry": reg_map[pid]})
    return changed, missing_to_install


def _apply_voice_features(complete, voice_enabled):
    if voice_enabled is None:
        return False
    features = complete.get("features")
    if not isinstance(features, dict):
        if not voice_enabled:
            return False
        features = {}
        complete["features"] = features
    before = copy.deepcopy(features)
    if voice_enabled:
        features["dictation"] = copy.deepcopy(DEFAULT_VOICE_FEATURES["dictation"])
        features["voiceMode"] = copy.deepcopy(DEFAULT_VOICE_FEATURES["voiceMode"])
    else:
        dic = features.get("dictation")
        if isinstance(dic, dict) and dic.get("enabled") is not False:
            dic["enabled"] = False
        vm = features.get("voiceMode")
        if isinstance(vm, dict) and vm.get("enabled") is not False:
            vm["enabled"] = False
    return fingerprint(features) != fingerprint(before)


def candidate(obj, spec, root, *, role_overrides=None, enabled_providers=None,
              plugin_toggles=None, voice_enabled=None, info=None, effective_roles=None):
    source = obj.get("daemon", {})
    target = spec["daemon"]
    known = parse(read(root / "paseo/legacy.json"))
    prompt = source.get("appendSystemPrompt")
    if prompt and prompt != target["appendSystemPrompt"] and not any(
            fingerprint(prompt) == rev["prompt"] for rev in known.values()):
        raise Blocked("存在自定义全局提示，需单独审阅后再替换")
    merged_roles = effective_roles if effective_roles is not None else _merge_roles(
        source.get("agentProfiles", []),
        target["agentProfiles"],
        known,
        role_overrides=role_overrides,
    )
    complete = environment(obj)
    daemon = complete["daemon"]
    daemon["agentProfiles"] = merged_roles
    daemon["appendSystemPrompt"] = target["appendSystemPrompt"]
    provider_changes = _apply_provider_toggles(complete, enabled_providers, info)
    plugin_changes, missing_plugins = _apply_plugin_toggles(complete, plugin_toggles)
    voice_changed = _apply_voice_features(complete, voice_enabled)
    if not provider_changes and not plugin_changes and not voice_changed and fingerprint(environment(complete)) != fingerprint(environment(obj)):
        raise Blocked("运行环境字段校验失败")
    if fingerprint(complete) == fingerprint(obj):
        return None, merged_roles, provider_changes, plugin_changes, missing_plugins, voice_changed
    payload = encoded(validate(complete))
    if len(payload) > 16 * 1024 * 1024 or fingerprint(parse(payload)) != fingerprint(complete):
        raise Blocked("目标过大或序列化验证失败")
    return payload, merged_roles, provider_changes, plugin_changes, missing_plugins, voice_changed


def translation_candidate(existing_bytes):
    if existing_bytes is not None:
        obj = parse(existing_bytes)
        if not isinstance(obj, dict):
            raise Blocked("Better Paseo 翻译配置格式异常")
        out = copy.deepcopy(obj)
    else:
        out = {"version": 1, "values": {}}
    out.setdefault("version", 1)
    vals = out.get("values")
    if not isinstance(vals, dict):
        vals = {}
        out["values"] = vals
    for k, v in DEFAULT_BETTER_TRANSLATION.items():
        if k == "enabled":
            vals["enabled"] = True
        else:
            vals.setdefault(k, v)
    new_bytes = encoded(out)
    if existing_bytes is not None and fingerprint(parse(existing_bytes)) == fingerprint(out):
        return None
    return new_bytes


def build(plan, args, info, root):
    path = plan.targets["paseo"]
    data = read(path)
    spec = policy(root)
    detected_plugins = info.get("plugins") or {}
    recommended = tuple(p["id"] for p in RECOMMENDED_PLUGINS)
    plugin_audit = {key: detected_plugins.get(key, "未核实或缺失") for key in recommended}
    for key, val in detected_plugins.items():
        plugin_audit.setdefault(key, val)
    audit = plan.audit["paseo"] = {
        "strategy": "replace_preserving_environment", "config": "存在" if data is not None else "不存在",
        "roles": [], "plugins": plugin_audit, "plugins_to_install": []}
    if data is None and not args.init_paseo:
        plan.skip("Paseo", "请先打开客户端完成初始化，或在本地服务就绪后指定 --init-paseo")
        return
    obj = validate(parse(data)) if data is not None else {"version": 1}
    daemon = obj.get("daemon", {})
    current = {r["id"]: r for r in daemon.get("agentProfiles", [])}
    targets = spec["daemon"]["agentProfiles"]
    removed = len(current.keys() - {r["id"] for r in targets})
    audit.update(profiles_total=len(current), profiles_target=len(targets), removed_profiles=removed,
                 prompt_length=len(daemon.get("appendSystemPrompt", "")),
                 target_prompt_length=len(spec["daemon"]["appendSystemPrompt"]))
    role_overrides = getattr(args, "role_overrides", None)
    enabled_providers = getattr(args, "enabled_providers", None)
    plugin_toggles = getattr(args, "plugin_toggles", None)
    better_translation = getattr(args, "better_translation", None)
    voice_enabled = getattr(args, "voice_enabled", None)
    actions = [f"先备份再整份替换，角色 {len(current)} → {len(targets)}",
               "更新全局协作规则与默认角色配置，保留用户自选偏好",
               "保留本机插件、连接、工具及其他非受管设置"]
    if data is not None:
        after, effective_roles, provider_changes, plugin_changes, missing_plugins, voice_changed = candidate(
            obj, spec, root,
            role_overrides=role_overrides,
            enabled_providers=enabled_providers,
            plugin_toggles=plugin_toggles,
            voice_enabled=voice_enabled,
            info=info,
        )
    else:
        base_init = copy.deepcopy(spec)
        effective_roles = _merge_roles([], spec["daemon"]["agentProfiles"], {}, role_overrides=role_overrides)
        base_init["daemon"]["agentProfiles"] = effective_roles
        provider_changes = _apply_provider_toggles(base_init, enabled_providers, info)
        plugin_changes, missing_plugins = _apply_plugin_toggles(base_init, plugin_toggles)
        voice_changed = _apply_voice_features(base_init, voice_enabled)
        after = encoded(validate(base_init))
    audit["plugins_to_install"] = missing_plugins
    if provider_changes:
        on_list = [p for p, flag in provider_changes if flag]
        off_list = [p for p, flag in provider_changes if not flag]
        if on_list:
            actions.append("开启 Agent：" + ", ".join(on_list))
        if off_list:
            actions.append("关闭 Agent：" + ", ".join(off_list))
    if plugin_changes or missing_plugins:
        actions.append("同步推荐插件开关" + (f"（待安装 {len(missing_plugins)} 个）" if missing_plugins else ""))
    if voice_changed:
        actions.append("启用本地语音（SenseVoice 听写 + Kokoro 朗读）" if voice_enabled else "关闭语音模式")
    audit["environment_preserved"] = data is not None
    if data is None:
        actions.append("首次初始化使用模板的工具、Provider 和后台元数据默认设置")
    if info["offline"]:
        return
    if info.get("daemon") not in ("desktop", "local") or not path.parent.is_dir():
        plan.skip("Paseo", "CLI、目标 home 或本地服务未确认")
        return
    if triple(info.get("daemon_version")) < (0, 17, 0):
        plan.skip("Paseo", "服务版本未知或低于项目验证范围")
        return
    enabling = {p for p, flag in (enabled_providers or {}).items() if flag}
    explicit_ids = set((role_overrides or {}).keys())
    blocked = False
    degraded = []
    for role in effective_roles:
        issue = supports(role, info, enabling=enabling)
        # Graceful fallback: if default template model/thinking is absent on target PC, fall back to dynamic selection
        if issue in ("模型未列出", "思考档位未列出") and role["id"] not in explicit_ids:
            pdata = info.get("providers", {}).get(role["provider"], {})
            if pdata.get("models"):
                role.pop("model", None)
                role.pop("thinkingOptionId", None)
                issue = supports(role, info, enabling=enabling)
                if not issue:
                    degraded.append(role["name"])
        if issue:
            plan.skip(role["name"], issue)
            blocked = True
        status = {k: role[k] for k in ("name", "provider", "modeId")}
        status.update(
            model=role.get("model") or ("手动选择" if role["id"] == "paseo-easy-coordinator" else "派工确认"),
            thinkingOptionId=role.get("thinkingOptionId") or "按任务",
            state="未就绪" if issue else ("已降级动态" if role["name"] in degraded else "已核实目录"),
        )
        audit["roles"].append(status)
    if blocked:
        plan.skip("Paseo", "入口能力未就绪，跳过整份替换")
        return
    if degraded:
        actions.append("目标机缺少部分默认模型，已自动降级为动态选择：" + "、".join(degraded))
        if data is not None:
            after, _, _, _, _, _ = candidate(
                obj, spec, root,
                role_overrides=role_overrides,
                enabled_providers=enabled_providers,
                plugin_toggles=plugin_toggles,
                voice_enabled=voice_enabled,
                info=info,
                effective_roles=effective_roles,
            )
        else:
            base_init["daemon"]["agentProfiles"] = effective_roles
            after = encoded(validate(base_init))
    if after is not None:
        plan.change("paseo", data, after, actions)
    if better_translation and "better_translation" in plan.targets:
        tpath = plan.targets["better_translation"]
        old_t = read(tpath)
        new_t = translation_candidate(old_t)
        if new_t is not None:
            plan.change("better_translation", old_t, new_t, ["启用 Better Paseo 时间线翻译（免费自动）"])
