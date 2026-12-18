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
    if any("model" in r or "thinkingOptionId" in r or not r.get("systemPrompt")
           or not r.get("modeId") for r in roles):
        raise Blocked("角色必须具备职责与模式，模型及档位按任务选择")
    return spec


def fingerprint(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode())


def environment(obj):
    """Everything outside the two managed keys must round-trip unchanged."""
    result = copy.deepcopy(obj)
    daemon = result.setdefault("daemon", {})
    daemon.pop("agentProfiles", None)
    daemon.pop("appendSystemPrompt", None)
    return result


def candidate(obj, spec, root):
    source = obj.get("daemon", {})
    target = spec["daemon"]
    known = parse(read(root / "paseo/legacy.json"))
    prompt = source.get("appendSystemPrompt")
    if prompt and prompt != target["appendSystemPrompt"] and not any(
            fingerprint(prompt) == rev["prompt"] for rev in known.values()):
        raise Blocked("存在自定义全局提示，需单独审阅后再替换")
    expected = {r["id"]: r for r in target["agentProfiles"]}
    for role in source.get("agentProfiles", []):
        key = role["id"]
        if key not in expected or (role != expected[key] and not any(
                fingerprint(role) == rev["profiles"].get(key) for rev in known.values())):
            raise Blocked("存在私有角色或角色定制，未覆盖原文件")
    complete = environment(obj)
    daemon = complete["daemon"]
    for key in ("agentProfiles", "appendSystemPrompt"):
        daemon[key] = target[key]
    if fingerprint(environment(complete)) != fingerprint(environment(obj)):
        raise Blocked("运行环境字段校验失败")
    if fingerprint(complete) == fingerprint(obj):
        return None
    payload = encoded(validate(complete))
    if len(payload) > 16 * 1024 * 1024 or fingerprint(parse(payload)) != fingerprint(complete):
        raise Blocked("目标过大或序列化验证失败")
    return payload


def build(plan, args, info, root):
    path = plan.targets["paseo"]
    data = read(path)
    spec = policy(root)
    detected_plugins = info.get("plugins") or {}
    recommended = ("better-paseo", "beautiful-chat", "sidechat", "bots", "genui")
    plugin_audit = {key: detected_plugins.get(key, "未核实或缺失") for key in recommended}
    for key, val in detected_plugins.items():
        plugin_audit.setdefault(key, val)
    audit = plan.audit["paseo"] = {
        "strategy": "replace_preserving_environment", "config": "存在" if data is not None else "不存在",
        "roles": [], "plugins": plugin_audit}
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
    actions = [f"先备份再整份替换，角色 {len(current)} → {len(targets)}",
               "更新全局协作规则，模型及档位按任务选择",
               "沿用六个 full-access、两个 build，高风险操作仍须确认",
               "保留本机插件、连接、工具、Provider 及其他非受管设置"]
    after = candidate(obj, spec, root) if data is not None else encoded(spec)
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
    blocked = False
    for role in targets:
        issue = supports(role, info)
        if issue:
            plan.skip(role["name"], issue)
            blocked = True
        status = {k: role[k] for k in ("name", "provider", "modeId")}
        status.update(model="手动选择" if role["id"] == "paseo-easy-coordinator" else "派工确认",
                      thinkingOptionId="按任务", state="未就绪" if issue else "已核实目录")
        audit["roles"].append(status)
    if blocked:
        plan.skip("Paseo", "入口能力未就绪，跳过整份替换")
        return
    if after is not None:
        plan.change("paseo", data, after, actions)
