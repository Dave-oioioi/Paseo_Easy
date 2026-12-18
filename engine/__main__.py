"""Windows deployment and local previews. Entry point: python -m engine."""
import argparse
import json
import sys

from . import plan, probe, storage


def parser():
    p = argparse.ArgumentParser(prog="Paseo Easy", description="本机检查、Codex 全面重制与 Paseo 协作配置")
    p.add_argument("--mode", choices=["check","plan","guided","auto","rollback"], default="check")
    p.add_argument("--scope", choices=["all","codex","paseo"], default="all")
    p.add_argument("--paseo-home", help="本机 Paseo home 绝对路径")
    p.add_argument("--project", help="可选，仅读取项目规则和设置")
    p.add_argument("--offline", action="store_true", help="仅读文件，跳过外部 CLI")
    p.add_argument("--init-paseo", action="store_true", help="允许在已确认的本机服务中新建缺失的配置")
    p.add_argument("--rules", help="已审阅的完整 Codex 全局 AGENTS.md 候选文件")
    model = p.add_mutually_exclusive_group()
    model.add_argument("--config-draft", help="已审阅的 Codex TOML 候选")
    model.add_argument("--astra", action="store_true", help="把无自定义 Provider 的 Codex 默认模型迁移到 GPT-6.3 Astra")
    p.add_argument("--json", action="store_true", dest="as_json")
    p.add_argument("--run-id", help="回滚的备份编号")
    p.add_argument("--approve", help="绑定到当前计划的预览标识，供非交互 guided 使用")
    return p


def summary(report):
    env = report["environment"]
    print("Paseo Easy 2.2  |  " + env["os"] + "  ·  Python " + env["python"])
    for key in ("tools","auth"):
        print("  ".join(f"{name} {value}" for name,value in env[key].items()))
    if env.get("paseo_fallback"):
        print("PATH 中的 Paseo 入口不可用，已使用桌面版自带 CLI。")
    if "daemon" in env:
        print("Paseo 服务",env["daemon"],env.get("daemon_version") or "")
    codex = report["audit"].get("codex",{})
    if codex:
        print("Codex",codex.get("model",""),"· Skills",codex.get("skills",{}).get("found",0),
              "· MCP",codex.get("mcp",{}).get("configured",0))
        print("记忆",codex.get("memory",{}))
    paseo = report["audit"].get("paseo",{})
    if paseo:
        print("Paseo",paseo.get("config",""),"· Profiles",paseo.get("profiles_total",0))
        for role in paseo.get("roles",[]):
            print(" ",role["name"],role["model"],role["modeId"],role["thinkingOptionId"],role["state"])
    for key,item in report["proposed"].items():
        print("预览",key,"/".join(item["actions"]),"sha256",item["new"][:12])
    for item in report["skipped"]:
        print("跳过",item["area"],"·",item["reason"])
    for item in report["manual"]:
        print("人工步骤",item)
    if report.get("token"):
        print("预览标识",report["token"])


def execute(args):
    if args.mode == "rollback":
        if args.offline:
            raise storage.Blocked("离线模式只支持检查和规划")
        if not args.run_id:
            raise storage.Blocked("请提供 --run-id")
        run = plan.rollback_run(args)
        return dict(decision="rolled_back" if run else "unchanged",backup_id=run,
                    note="回滚已核对备份差异。Paseo 已写入配置时，本机服务重载状态需另行核对。"),0
    if args.offline and args.mode not in ("plan","check"):
        raise storage.Blocked("离线模式只支持检查和规划")
    if args.mode == "auto" and args.scope in ("all","codex"):
        args.astra = True
    if args.mode == "auto" and (args.rules or args.config_draft):
        raise storage.Blocked("全自动模式不接受含义需人工决定的自定义候选")
    if args.scope == "paseo" and (args.rules or args.config_draft or args.astra or args.project):
        raise storage.Blocked("单独配置 Paseo 时请移除 Codex 参数")
    if args.scope == "codex" and (args.paseo_home or args.init_paseo):
        raise storage.Blocked("单独重制 Codex 时请移除 Paseo 参数")
    if args.approve and args.mode != "guided":
        raise storage.Blocked("--approve 仅用于 guided")

    draft,info,cli = plan.make(args)
    environment = {key:value for key,value in info.items() if key not in ("providers","plugins")}
    report = dict(mode=args.mode,scope=args.scope,environment=environment,audit=draft.audit,
                  proposed=draft.descriptions,skipped=draft.skipped,manual=draft.manual,
                  token=draft.token() if draft.changes else None,decision="preview",
                  backup_ids=[],written=[],inference_verified=False,memory_cleared=False)
    if not args.as_json:
        summary(report)
        for key in draft.changes:
            print("目标",draft.targets[key])
    if args.mode in ("check","plan"):
        return report,0
    if args.approve and args.approve != report["token"]:
        raise storage.Blocked("预览已变化。重新运行 plan 并复核新差异")
    if not draft.changes:
        report["decision"]="unchanged"
        return report,3 if draft.skipped else 0
    if args.mode == "guided" and not args.approve:
        if args.as_json or not sys.stdin.isatty():
            raise storage.Blocked("非交互 guided 需提供准确的 --approve 预览标识")
        elif input("仅应用以上预览？输入 APPLY 确认，其他输入取消  ").strip() != "APPLY":
            report["decision"]="cancelled"
            return report,0

    stages=[]
    if args.scope != "paseo":
        stages.append(("Codex",["rules","toml"]))
    if args.scope != "codex":
        stages.append(("Paseo",["paseo"]))
    for name,keys in stages:
        if not any(key in draft.changes for key in keys):
            continue
        # Codex changes complete before Paseo receives the complete replacement.
        try:
            backup=plan.commit(draft,cli,keys)
            if backup:
                report["backup_ids"].append(backup)
                report["written"].extend(key for key in keys if key in draft.changes)
            if "paseo" in keys and backup:
                try:
                    status=probe.reload_local(cli,draft.targets["paseo"].parent)
                    report["reload"]=status
                    if status["restartRequiredPaths"] or status["overrideControlledPaths"]:
                        report["manual"].append("存在待重启或受外部覆盖的 Paseo 设置，未自动重启。")
                        report["decision"]="applied_with_manual_restart"
                        break
                except (storage.Blocked,OSError,ValueError,TypeError) as error:
                    report["reload_status"]=plan.reason(error)
                    report["decision"]="saved_reload_unverified"
                    break
        except (storage.Blocked,OSError,ValueError,TypeError) as error:
            draft.skip(name,plan.reason(error))
            # The other module is independent, so its confirmed safe work can proceed.
            continue
    if report["decision"] == "preview":
        report["decision"]="applied" if report["written"] else "unchanged"
    report["token"]=draft.token() if draft.changes else report["token"]
    if report["skipped"] and report["decision"]=="applied":
        report["decision"]="applied_with_skips"
    attention = bool(report["skipped"] or report.get("reload_status")
                     or report["decision"] == "applied_with_manual_restart")
    return report,3 if attention else 0


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        report,code=execute(args)
    except (storage.Blocked,OSError,ValueError,KeyError,TypeError,EOFError,RecursionError) as error:
        report,code=dict(decision="blocked",error=plan.reason(error)),2
    try:
        location=plan.state_dir()/"reports"/(storage.stamp()+".json")
        storage.local(location.parent).mkdir(exist_ok=True,parents=True)
        with location.open("xb") as out:
            out.write(storage.encoded(report))
        if not args.as_json:
            print("本地报告",location)
    except (OSError,storage.Blocked):
        report["report_error"]="脱敏报告无法保存"
        code=code or 3
    if args.as_json:
        print(json.dumps(report,ensure_ascii=False,indent=2))
    else:
        print("状态",report["decision"])
        for key in ("error","note","backup_ids","written","reload","reload_status","report_error"):
            if report.get(key):
                print(key,report[key])
        if code == 3:
            print("存在跳过项或待核实项，请查看本地脱敏报告。")
    return code


if __name__=="__main__":
    raise SystemExit(main())
