"""Local CLI adapters. Neither raw stdout nor stderr is exposed in reports."""
from concurrent.futures import ThreadPoolExecutor
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .storage import Blocked, parse

PROVIDERS = ("antigravity", "codex", "opencode")
CLI = dict(antigravity="agy", codex="codex", opencode="opencode")


def search_path():
    # Finder starts apps without the user's shell PATH. Include Node for env shebangs.
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)]
    if sys.platform == "darwin":
        paths.extend([str(Path.home() / ".local/bin"), "/opt/homebrew/bin",
                      "/usr/local/bin", str(Path.home() / ".opencode/bin")])
    cwd = Path.cwd()
    return [p for p in dict.fromkeys(paths) if Path(p) != cwd]


def candidates(name):
    # Skip the current directory even when Windows prepends it to PATH.
    paths = []
    for folder in search_path():
        found = shutil.which(str(Path(folder) / name))
        # Apple's Git stub may prompt a clean Mac to install developer tools.
        if sys.platform == "darwin" and found == "/usr/bin/git" and not invoke("/usr/bin/xcode-select", "-p"):
            continue
        if found:
            paths.append(found)
            break
    if name == "paseo" and sys.platform == "darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            bundled = base / "Paseo.app/Contents/Resources/bin/paseo"
            if os.access(bundled, os.X_OK) and str(bundled) not in paths:
                paths.append(str(bundled))
    elif name == "paseo" and os.name == "nt":
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(base):
                root = Path(os.environ[base])
                if base == "LOCALAPPDATA":
                    root /= "Programs"
                paths.append(root / "Paseo/resources/bin/paseo.cmd")
    for path in paths:
        if path and Path(path).is_file():
            yield str(path)


def invoke(cmd, *args, home=None, timeout=12):
    # All arguments are internal constants or bundled plugin IDs. Home travels via env.
    env = dict(os.environ, NO_COLOR="1", CI="1")
    if sys.platform == "darwin":
        env["PATH"] = os.pathsep.join(search_path())
    if home is not None:
        env["PASEO_HOME"] = str(home)
        env.pop("PASEO_HOST", None)
    try:
        invocation = [cmd, *args]
        if os.name == "nt" and str(cmd).lower().endswith((".cmd", ".bat")):
            if any(c in str(cmd) for c in ('"', '%', '!', '^', '&', '|', '<', '>', '\r', '\n')):
                return
            command_line = 'call "' + str(cmd) + '" ' + ' '.join(args)
            invocation = '"' + str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe") + '" /d /s /c ' + command_line
        p = subprocess.run(invocation, stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=timeout, env=env, cwd=os.environ.get("SystemRoot"),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return
    if p.returncode == 0:
        return (p.stdout or p.stderr).decode("utf-8", errors="replace").strip()


def cli_json(cmd, home, *args, timeout=18):
    raw = invoke(cmd, *args, "--json", home=home, timeout=timeout)
    if raw is not None:
        try:
            return parse(raw)
        except (ValueError, Blocked):
            pass
    return None


def version(text):
    m = re.search(r"(?<![.\d])(\d{1,4}\.\d{1,4}\.\d{1,5})(?:\.windows\.\d+)?(?![.\d])", str(text))
    return m[1] if m else None


def triple(v):
    return tuple(int(n) for n in (v or "0.0.0").split("."))


def rows(data, key):
    if isinstance(data, dict):
        data = data.get(key, [])
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def same_local(status, home):
    return (isinstance(status, dict) and status.get("localDaemon") == "running"
            and status.get("connectedDaemon") == "reachable"
            and isinstance(status.get("home"), str) and Path(status["home"]) == home)


def inspect(only, home, offline):
    result = {"os": "macOS" if sys.platform == "darwin" else platform.system(), "arch": platform.machine(),
              "python": platform.python_version(), "offline": offline,
              "tools": {}, "auth": {}, "providers": {}, "plugins": {}}
    if offline:
        return result, None
    binaries = {}
    names = ["codex"] if only == "codex" else ["paseo", "agy", "codex", "opencode"]
    def discover(name):
        fallback = False
        for path in candidates(name):
            v = version(invoke(path, "--version", home=home if name == "paseo" else None))
            if v:
                return name, path, v, fallback
            fallback = True
        return name, None, "入口不可用" if fallback else "未找到", fallback

    with ThreadPoolExecutor(max_workers=7) as pool:
        for name, path, status, fallback in pool.map(discover, names + ["git", "node", "npm"]):
            result["tools"][name] = status
            if path:
                binaries[name] = path
                if fallback and name == "paseo":
                    result["paseo_fallback"] = True
    auth = result["auth"]
    if "codex" in binaries:
        out = invoke(binaries["codex"], "login", "status")
        auth["codex"] = ("已配置，未验证推理" if re.search(
            "logged in|api key configured|authenticated", out or "", re.I)
            and not re.search(r"not (?:logged in|authenticated)", out, re.I) else "需核实登录")
    if "opencode" in binaries:
        out = invoke(binaries["opencode"], "auth", "list")
        text = (out or "").strip()
        if "deepseek" in text.lower():
            auth["opencode"] = "发现 DeepSeek 记录"
        elif text and not re.search(r"no (?:credentials|auth|providers|accounts)|not logged in|empty|none", text, re.I):
            auth["opencode"] = "已配置，未验证推理"
        else:
            auth["opencode"] = "需核实登录"
    if "agy" in binaries:
        out = invoke(binaries["agy"], "models")
        auth["antigravity"] = "模型目录可见" if "gemini-" in (out or "") else "需核实登录"
    cli = binaries.get("paseo")
    if not cli or only == "codex":
        return result, None
    if os.environ.get("PASEO_HOST"):
        result["daemon"] = "存在 PASEO_HOST，跳过远端目标"
        return result, None
    status = cli_json(cli, home, "daemon", "status")
    if not same_local(status, home):
        result["daemon"] = "本机服务未就绪或 home 不匹配"
        return result, None
    result.update(daemon="desktop" if status.get("desktopManaged") else "local",
                  daemon_version=version(status.get("daemonVersion")))
    providers = rows(cli_json(cli, home, "provider", "ls"), "providers")
    discovered = list(PROVIDERS)
    for item in providers:
        pname = item.get("provider")
        if isinstance(pname, str) and pname.strip() and pname not in discovered:
            discovered.append(pname)

    def catalog_for(provider):
        item = next((p for p in providers if p.get("provider") == provider), {})
        status = item.get("status") or "unavailable"
        enabled = item.get("enabled") in ("Enabled", True)
        ready = status == "available" and enabled
        modes = item.get("modes", "")
        if isinstance(modes, str):
            modes = [m.strip().lower() for m in modes.split(",") if m.strip()]
        elif isinstance(modes, list):
            modes = [str(m.get("id", "") if isinstance(m, dict) else m).lower() for m in modes if m]
        else:
            modes = []
        catalog = {}
        if status == "available":
            raw = cli_json(cli, home, "provider", "models", provider)
            for row in rows(raw, "models"):
                options = row.get("thinkingOptionIds", [])
                if isinstance(row.get("id"), str) and isinstance(options, list):
                    catalog[row["id"]] = options
        return provider, dict(available=ready, status=status, enabled=enabled,
                              modes=modes, models=catalog)

    with ThreadPoolExecutor(max_workers=max(4, len(discovered) + 1)) as pool:
        plugins = pool.submit(plugin_states, cli, home)
        result["providers"] = dict(pool.map(catalog_for, discovered))
        result["plugins"] = plugins.result()
    return result, cli


def plugin_states(cli, home):
    raw = cli_json(cli, home, "plugin", "ls")
    if not isinstance(raw, list) and not (isinstance(raw, dict) and isinstance(raw.get("plugins"), list)):
        return None
    return {p["id"]: ("disabled" if p.get("enabled") is False else
            "running" if p.get("enabled") and p.get("status") == "running" else "unknown")
            for p in rows(raw, "plugins") if isinstance(p.get("id"), str)}


def supports(profile, info, *, enabling=()):
    provider = profile["provider"]
    data = info["providers"].get(provider, {})
    is_ready = bool(data.get("available")) or (
        provider in enabling and data.get("status") == "available"
    )
    if not is_ready:
        return "Provider 不可用或未接入"
    if provider in CLI:
        if info["auth"].get(provider, "需核实登录") == "需核实登录":
            return "需核实登录"
        ver_text = info["tools"].get(CLI[provider])
        ver = triple(version(ver_text))
        if not version(ver_text) or (provider == "antigravity" and ver < (1, 5, 1)) or (
                provider == "opencode" and (2, 0, 0) <= ver < (2, 0, 10)):
            return "CLI 缺失或版本不兼容"
    mode = profile["modeId"]
    labels = {mode, "default permissions"} if provider == "codex" and mode == "auto" else {mode}
    if mode == "full-access":
        labels.add("full access")
    if data.get("modes") and not labels.intersection(data["modes"]):
        return "权限模式未核实"
    if not profile.get("model"):
        return None if data.get("models") else "模型目录未核实"
    options = data.get("models", {}).get(profile["model"])
    if options is None:
        return "模型未列出"
    thinking = profile.get("thinkingOptionId")
    if thinking and thinking not in options:
        return "思考档位未列出"
    return None


def reload_local(cli, home):
    if not cli or not same_local(cli_json(cli, home, "daemon", "status"), home):
        raise Blocked("无法确认本机服务，未重载")
    result = cli_json(cli, home, "reload")
    if not isinstance(result, dict) or not any(k in result for k in (
            "appliedPaths", "restartRequiredPaths", "overrideControlledPaths")):
        raise Blocked("重载未获确认，请检查 Paseo 状态")
    return {k: len(result.get(k) or []) for k in
            ("appliedPaths", "restartRequiredPaths", "overrideControlledPaths")}


def install_plugin(cli, home, registry_id, timeout=45):
    if not cli or not isinstance(registry_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", registry_id):
        return False
    out = invoke(cli, "plugin", "install", registry_id, home=home, timeout=timeout)
    return out is not None
