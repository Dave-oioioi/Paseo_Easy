"""Prepare independent modules in deployment order. Commit only the previewed bytes."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import codex, paseo, probe
from .storage import Blocked, apply, local, read, rollback, sha, encoded

ROOT = Path(__file__).resolve().parents[1]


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
    return files


def state_dir():
    return local(Path(os.getenv("LOCALAPPDATA") or Path.home()) / "PaseoEasy")


def reason(error):
    if isinstance(error, Blocked):
        return str(error)
    return type(error).__name__ + "，请核对文件格式、权限或本机环境"


def make(args):
    files = targets(args)
    selected = files["paseo"].parent if "paseo" in files else None
    plan = Plan(files)
    if selected is not None:
        try:
            local(selected)
        except (OSError, Blocked):
            plan.skip("Paseo", "目标路径无效或包含链接")
            selected = None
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
    if "paseo" in selected:
        home = plan.targets["paseo"].parent
        if not cli or not probe.same_local(probe.cli_json(cli, home, "daemon", "status"), home):
            plan.skip("Paseo", "服务目标已变化，跳过写入")
            selected.pop("paseo")
            plan.changes.pop("paseo")
    return apply(selected, plan.targets, state_dir() / "backups", verify)


def rollback_run(args):
    return rollback(args.run_id, targets(args), state_dir() / "backups")
