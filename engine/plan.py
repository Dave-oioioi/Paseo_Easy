"""Prepare independent modules in deployment order. Commit only the previewed bytes."""
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import codex, paseo, probe, storage
from .storage import Blocked, apply, local, parse, read, rollback, sha, encoded


def resource_root():
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        root = Path(frozen)
        # PyInstaller cross-links data from Frameworks to Resources in a macOS app.
        if sys.platform == "darwin" and root.parts[-2:] == ("Contents", "Frameworks"):
            return root.parent / "Resources"
        return root
    return Path(__file__).resolve().parents[1]


ROOT = resource_root()


@dataclass
class Plan:
    targets: dict
    audit: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)
    descriptions: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)
    manual: list = field(default_factory=list)

    def change(self, key, before, after, actions):
        if before != after:
            self.changes[key] = (before, after)
            self.descriptions[key] = dict(actions=actions, old=sha(before), new=sha(after))

    def skip(self, area, reason):
        self.skipped.append(dict(area=area, reason=reason))

    def token(self):
        return sha(encoded([[k, str(self.targets[k]), desc] for k,desc in self.descriptions.items()]))


def targets(args):
    files = {}
    if args.scope != "paseo":
        home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
        files.update(rules=home / "AGENTS.md", toml=home / "config.toml")
    if args.scope != "codex":
        home = Path(args.paseo_home or os.getenv("PASEO_HOME") or Path.home() / ".paseo")
        files["paseo"] = home / "config.json"
        files["better_translation"] = home / "plugin-settings" / "better-paseo" / "timeline-translation.json"
    return files


def state_dir():
    if sys.platform == "darwin":
        return local(Path.home() / "Library/Application Support/PaseoEasy")
    return local(Path(os.getenv("LOCALAPPDATA") or Path.home()) / "PaseoEasy")


def reason(error):
    if isinstance(error, Blocked):
        return str(error)
    return type(error).__name__ + "，请核对文件格式、权限或本机环境"


def make(args, cached_probe=None):
    files = targets(args)
    selected = files["paseo"].parent if "paseo" in files else None
    plan = Plan(files)
    if selected is not None:
        try:
            local(selected)
        except (OSError, Blocked):
            plan.skip("Paseo", "目标路径无效或包含链接")
            selected = None
    if cached_probe is not None:
        info, cli = cached_probe
    else:
        info, cli = probe.inspect(args.scope if selected else "codex", selected, args.offline)
    for key, build in (("codex", codex.build), ("paseo", paseo.build)):
        if key == "paseo" and not selected or key == "codex" and "toml" not in files:
            continue
        part = Plan(files)
        try:
            build(part, args, info, ROOT)
        except (Blocked, ValueError, TypeError, AttributeError, KeyError, OSError,
                RecursionError, OverflowError) as exc:
            plan.skip(key, reason(exc))
        else:
            plan.changes.update(part.changes)
            plan.descriptions.update(part.descriptions)
        plan.audit.update(part.audit)
        plan.skipped.extend(part.skipped)
        plan.manual.extend(part.manual)
    return plan, info, cli


def commit(plan, cli, keys=None):
    selected = {key:value for key,value in plan.changes.items()
                if keys is None or key in keys}
    if not selected:
        return None

    def verify():
        for key, (_, data) in selected.items():
            actual = read(plan.targets[key])
            if data != actual:
                raise Blocked("回读结果不符")
            if key == "paseo":
                paseo.validate(paseo.parse(actual))
            elif key == "toml":
                codex.toml(actual)
    if "paseo" in selected or "better_translation" in selected:
        home = plan.targets["paseo"].parent
        if not cli or not probe.same_local(probe.cli_json(cli, home, "daemon", "status"), home):
            plan.skip("Paseo", "服务目标已变化，跳过写入")
            for k in ("paseo", "better_translation"):
                selected.pop(k, None)
                plan.changes.pop(k, None)
    if "better_translation" in selected:
        tdir = local(plan.targets["better_translation"].parent)
        tdir.mkdir(parents=True, exist_ok=True)
    return apply(selected, plan.targets, state_dir() / "backups", verify)


def rollback_run(args):
    return rollback(args.run_id, targets(args), state_dir() / "backups")


def apply_plan(draft, cli, scope, report):
    """Shared staged commit + Paseo reload pipeline for both CLI and wizard."""
    stages = []
    if scope != "paseo":
        stages.append(("Codex", ["rules", "toml"]))
    if scope != "codex":
        stages.append(("Paseo", ["paseo", "better_translation"]))
    for name, keys in stages:
        if name == "Paseo":
            to_install = draft.audit.get("paseo", {}).get("plugins_to_install") or []
            if to_install and cli:
                home = draft.targets["paseo"].parent
                for item in to_install:
                    ok = probe.install_plugin(cli, home, item["registry"])
                    if not ok:
                        draft.skip(f"插件 {item['id']}", f"安装未成功，可在 Paseo 插件市场手动安装 {item['registry']}")
        if not any(key in draft.changes for key in keys):
            continue
        # Codex changes complete before Paseo receives the complete replacement.
        try:
            backup = commit(draft, cli, keys)
            if backup:
                report["backup_ids"].append(backup)
                report["written"].extend(key for key in keys if key in draft.changes)
            if ("paseo" in keys or "better_translation" in keys) and backup:
                try:
                    status = probe.reload_local(cli, draft.targets["paseo"].parent)
                    report["reload"] = status
                    if status["restartRequiredPaths"] or status["overrideControlledPaths"]:
                        report["manual"].append("存在待重启或受外部覆盖的 Paseo 设置，未自动重启。")
                        report["decision"] = "applied_with_manual_restart"
                        break
                except (Blocked, OSError, ValueError, TypeError) as error:
                    report["reload_status"] = reason(error)
                    report["decision"] = "saved_reload_unverified"
                    break
        except (Blocked, OSError, ValueError, TypeError) as error:
            draft.skip(name, reason(error))
            # The other module is independent, so its confirmed safe work can proceed.
            continue
    if report["decision"] == "preview":
        report["decision"] = "applied" if report["written"] else "unchanged"
    if report["skipped"] and report["decision"] == "applied":
        report["decision"] = "applied_with_skips"
    return report


def save_report(report):
    location = state_dir() / "reports" / (storage.stamp() + ".json")
    local(location.parent).mkdir(mode=0o700, exist_ok=True, parents=True)
    with location.open("xb") as out:
        out.write(encoded(report))
    return location


def list_backups(limit=20):
    vault = state_dir() / "backups"
    if not vault.is_dir():
        return []
    items = []
    for folder in sorted(vault.iterdir(), key=lambda p: p.name, reverse=True):
        if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{10}", folder.name):
            continue
        try:
            raw = read(folder / "journal.json")
            entries = parse(raw) if raw else []
        except (Blocked, OSError, ValueError):
            continue
        if not isinstance(entries, list) or not entries:
            continue
        items.append({
            "run_id": folder.name,
            "entries": [
                {"key": e.get("key", ""), "path": e.get("path", ""),
                 "before": str(e.get("before", ""))[:12], "after": str(e.get("after", ""))[:12]}
                for e in entries if isinstance(e, dict)
            ]
        })
        if len(items) >= limit:
            break
    return items
