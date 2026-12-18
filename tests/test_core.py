"""All integration calls use temporary homes or mocked CLIs."""
import copy
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from engine import codex, paseo, probe, storage, plan
from engine.__main__ import parser, execute

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT/"paseo/managed.json").read_bytes())


def info(home):
    result = dict(os="Windows",arch="AMD64",python="3.12.8",offline=False,
                  tools={"codex":"0.178.0","agy":"1.6.0","opencode":"2.4.3","paseo":"0.21.6"},
                  auth={"codex":"已配置，未验证推理","antigravity":"模型目录可见","opencode":"发现 DeepSeek 记录"},
                  daemon="local",daemon_version="0.21.6",plugins={},providers={})
    for provider in probe.PROVIDERS:
        result["providers"][provider]=dict(available=True,modes=["auto","default","plan","build","full access"],
                                          models={})
    for r in SPEC["daemon"]["agentProfiles"]:
        models = result["providers"][r["provider"]]["models"]
        models["fixture-model"]=["default","medium","high"]
        if r.get("model"):
            opts = set(models.get(r["model"], [])) | {"default", "medium", "high", "max"}
            if r.get("thinkingOptionId"):
                opts.add(r["thinkingOptionId"])
            models[r["model"]] = sorted(opts)
    result["providers"]["codex"]["models"][codex.ASTRA]=["medium","high"]
    return result


class Isolated(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve()
        self.ch=self.base/"codex"; self.ch.mkdir()
        self.ph=self.base/"paseo"; self.ph.mkdir()
        self.user=self.base/"user"; self.user.mkdir()
        self.env=patch.dict(os.environ,{"CODEX_HOME":str(self.ch),"PASEO_HOME":str(self.ph),
                                        "LOCALAPPDATA":str(self.base/"local")})
        self.env.start(); self.addCleanup(self.env.stop)
        os.environ.pop("OPENAI_BASE_URL",None)
        os.environ.pop("PASEO_HOST",None)
        self.home_patch=patch("pathlib.Path.home",return_value=self.user)
        self.home_patch.start(); self.addCleanup(self.home_patch.stop)

    def cli(self, argv):
        args=parser().parse_args(argv)
        fake=info(self.ph)
        with patch("engine.plan.probe.inspect",return_value=(fake,"fake-cli")), \
             patch("engine.plan.probe.cli_json",return_value=dict(
                 localDaemon="running",connectedDaemon="reachable",home=str(self.ph))), \
             patch("engine.probe.reload_local",return_value=dict(
                 appliedPaths=1,restartRequiredPaths=0,overrideControlledPaths=0)), \
             redirect_stdout(io.StringIO()):
            return execute(args)

    def seed(self, data=b'model="gpt-6.2-astra"\n'):
        (self.ch/"config.toml").write_bytes(data)
        (self.ph/"config.json").write_bytes(storage.encoded({"version":1}))

    def test_preview_writes_nothing(self):
        self.seed()
        before={p:p.read_bytes() for p in (self.ch/"config.toml",self.ph/"config.json")}
        report,rc=self.cli(["--mode","plan","--astra"])
        self.assertEqual(rc,0)
        self.assertIn("rules",report["proposed"])
        self.assertIn("toml",report["proposed"])
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertFalse((self.ch/"AGENTS.md").exists())

    def test_auto_first_apply_repeat_and_restore(self):
        self.seed()
        report,rc=self.cli(["--mode","auto"])
        self.assertEqual(rc,0,report)
        self.assertEqual(len(report["backup_ids"]),2)
        profiles=json.loads((self.ph/"config.json").read_bytes())["daemon"]["agentProfiles"]
        self.assertEqual(len(profiles),8)
        self.assertEqual(len({r["id"] for r in profiles}),8)
        self.assertEqual(codex.toml((self.ch/"config.toml").read_bytes())["model"],codex.ASTRA)
        second,rc=self.cli(["--mode","auto"])
        self.assertEqual(second["written"],[])
        self.assertEqual(rc,0)
        for run in reversed(report["backup_ids"]):
            self.cli(["--mode","rollback","--run-id",run])
        self.assertFalse((self.ch/"AGENTS.md").exists())
        self.assertEqual((self.ch/"config.toml").read_bytes(),b'model="gpt-6.2-astra"\n')
        self.assertEqual(json.loads((self.ph/"config.json").read_bytes()),{"version":1})

    def test_private_rules_are_preserved_and_redacted(self):
        self.seed(b'model="private"\nopenai_base_url="https://example.invalid"\n')
        (self.ch/"AGENTS.md").write_text("private rules",encoding="utf8")
        cfg={"version":1,"daemon":{"appendSystemPrompt":"private","agentProfiles":[
            dict(SPEC["daemon"]["agentProfiles"][2],notes="private")]},"private":{"token":"secret"}}
        (self.ph/"config.json").write_bytes(storage.encoded(cfg))
        report,rc=self.cli(["--mode","auto"])
        self.assertEqual(rc,3)
        out=json.loads((self.ph/"config.json").read_bytes())
        self.assertEqual(out,cfg)
        self.assertEqual(report["written"],[])
        self.assertEqual((self.ph/"config.json").read_bytes(),storage.encoded(cfg))
        self.assertNotIn("secret",json.dumps(report))
        self.assertEqual((self.ch/"AGENTS.md").read_text(),"private rules")
        self.assertIn('model="private"',(self.ch/"config.toml").read_text())

    def test_guided_binds_to_same_preview(self):
        self.seed()
        report,_=self.cli(["--mode","plan","--astra"])
        with self.assertRaises(storage.Blocked):
            self.cli(["--mode","guided","--astra","--approve","0"*64])
        applied,rc=self.cli(["--mode","guided","--astra","--approve",report["token"]])
        self.assertEqual(rc,0,applied)
        self.assertEqual(applied["decision"],"applied")

    def test_override_preserves_base(self):
        self.seed()
        (self.ch/"AGENTS.override.md").write_text("temporary")
        report,_=self.cli(["--mode","auto","--scope","codex"])
        self.assertNotIn("rules",report["written"])
        self.assertEqual(report["audit"]["codex"]["instruction_chain"][0]["state"],"selected")

    def test_draft_precedence_and_protected_fields(self):
        self.seed()
        draft=self.base/"candidate.toml"
        draft.write_text('model="gpt-6.2-astra"\ndeveloper_instructions="no"\n')
        with self.assertRaises(storage.Blocked):
            codex.changes_to_config({"model":"gpt-6.2-astra"},codex.toml(draft.read_bytes()))
        draft.write_text('model="gpt-6.2-astra"\n')
        report,_=self.cli(["--mode","plan","--scope","codex","--config-draft",str(draft)])
        self.assertNotIn("toml",report["proposed"])
        self.assertNotIn("paseo",report["audit"])

    def test_unknown_role_capability_keeps_other_work(self):
        self.seed()
        fake=info(self.ph)
        fake["providers"]["codex"]["models"]={}
        draft=plan.Plan({"paseo":self.ph/"config.json"})
        paseo.build(draft,SimpleNamespace(init_paseo=False),fake,ROOT)
        self.assertNotIn("paseo",draft.changes)
        self.assertTrue(any(x["area"]=="编码" for x in draft.skipped))

    def test_guided_replaces_entire_file_preserving_environment(self):
        self.seed()
        path=self.ph/"config.json"
        old=storage.encoded({"version":1,"daemon":{"agentProfiles":[
            SPEC["daemon"]["agentProfiles"][-1]],
            "listen":"private-endpoint"},"pluginsEnabled":True,"plugins":{"custom":{}},
            "agents":{"providers":{"opencode":{"shownModels":["only-one"]}}}})
        path.write_bytes(old)
        preview,_=self.cli(["--mode","plan","--scope","paseo"])
        self.assertEqual(path.read_bytes(),old)
        self.assertEqual(preview["audit"]["paseo"]["removed_profiles"],0)
        report,rc=self.cli(["--mode","guided","--scope","paseo","--approve",preview["token"]])
        self.assertEqual(rc,0)
        updated=json.loads(path.read_bytes())
        self.assertEqual(updated["daemon"]["agentProfiles"],SPEC["daemon"]["agentProfiles"])
        self.assertEqual(paseo.environment(updated),paseo.environment(json.loads(old)))
        self.assertNotIn("private-endpoint",json.dumps(report))
        self.cli(["--mode","rollback","--run-id",report["backup_ids"][0]])
        self.assertEqual(path.read_bytes(),old)

    def test_empty_false_absent_nested_settings_roundtrip(self):
        self.seed()
        before={"version":1,"pluginsEnabled":False,"plugins":{"mock":{"entries":[]}},
                "daemon":{"cors":{"allowedOrigins":[]},"relay":{"enabled":False}},
                "app":{"baseUrl":"test-value"},"extra":{"unknown":[True,0,"中文"]}}
        path=self.ph/"config.json"
        path.write_bytes(storage.encoded(before))
        result,rc=self.cli(["--mode","auto","--scope","paseo"])
        after=json.loads(path.read_bytes())
        self.assertEqual(rc,0,result)
        self.assertEqual(paseo.environment(after),before)
        self.assertNotIn("listen",after["daemon"])
        self.assertNotIn("test-value",json.dumps(result))
        self.assertEqual(self.cli(["--mode","plan","--scope","paseo"])[0]["proposed"],{})

    def test_dynamic_roles_and_single_confirmation(self):
        daemon=paseo.policy(ROOT)["daemon"]
        self.assertEqual(sum(r["modeId"]=="full-access" for r in daemon["agentProfiles"]),5)
        self.assertEqual(sum(r["modeId"]=="build" for r in daemon["agentProfiles"]),3)
        self.assertTrue(all(r.get("model") and r.get("thinkingOptionId")
                            for r in daemon["agentProfiles"]))
        for phrase in ["一次弹窗","调整","推荐项在前","不代表同意","不再派工","自验"]:
            self.assertIn(phrase,daemon["appendSystemPrompt"]+daemon["agentProfiles"][0]["systemPrompt"])

    def test_private_profile_blocks_replacement(self):
        self.seed()
        cfg={"version":1,"daemon":{"agentProfiles":[{"id":"custom","name":"private","provider":"user"}]}}
        path=self.ph/"config.json"
        path.write_bytes(storage.encoded(cfg))
        report,rc=self.cli(["--mode","auto","--scope","paseo"])
        self.assertEqual((rc,report["written"]),(3,[]))
        self.assertEqual(json.loads(path.read_bytes()),cfg)

    def test_init_new_paseo(self):
        report,rc=self.cli(["--mode","auto","--scope","paseo","--init-paseo"])
        self.assertEqual(rc,0,report)
        self.assertEqual(json.loads((self.ph/"config.json").read_bytes()),SPEC)
        self.assertEqual(report["audit"]["paseo"]["profiles_total"],0)

    def test_windows_git_version(self):
        self.assertEqual(probe.version("git version 2.54.0.windows.1"),"2.54.0")

    def test_rollback_rejects_concurrent_user_edit(self):
        self.seed()
        report,_=self.cli(["--mode","auto","--scope","codex"])
        (self.ch/"AGENTS.md").write_text("new user work")
        with self.assertRaises(storage.Blocked):
            self.cli(["--mode","rollback","--scope","codex","--run-id",report["backup_ids"][0]])
        self.assertEqual((self.ch/"AGENTS.md").read_text(),"new user work")

    def test_failed_verification_undoes_changes(self):
        target=self.base/"sample"
        target.write_bytes(b"original")
        vault=self.base/"vault"
        def fail():
            raise storage.Blocked("simulated failure")
        with self.assertRaises(storage.Blocked):
            storage.apply({"x":(b"original",b"after")},{"x":target},vault,fail)
        self.assertEqual(target.read_bytes(),b"original")

    def test_file_json_and_toml_validation(self):
        with self.assertRaises(storage.Blocked):
            storage.parse('{"x":1,"x":2}')
        with self.assertRaises(storage.Blocked):
            storage.parse('{"x":NaN}')
        old=b'model = "gpt-6.2-astra" # keep\n[projects."D:/Project"]\ntrust_level="trusted"\n'
        migrated=codex.managed_edit(old,codex.toml(old))
        self.assertIn(b"# keep",migrated)
        self.assertIn(b"trust_level",migrated)
        with self.assertRaises(storage.Blocked):
            codex.changes_to_config({"approval_policy":"on-request"},{"approval_policy":"never"})

    def test_offline_entry_uses_only_temporary_homes(self):
        self.seed()
        env=dict(os.environ,PYTHONUTF8="1",USERPROFILE=str(self.user),HOME=str(self.user))
        run=subprocess.run([sys.executable,"-B","-m","engine","--offline","--json"],
                           cwd=ROOT,env=env,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr.decode())
        report=json.loads(run.stdout)
        self.assertEqual(report["environment"]["tools"],{})
        self.assertEqual(report["proposed"],{})
        self.assertFalse((self.ch/"AGENTS.md").exists())


    def test_daemon_target_changed(self):
        self.seed()
        draft=plan.Plan({"paseo":self.ph/"config.json"})
        paseo.build(draft,SimpleNamespace(init_paseo=False),info(self.ph),ROOT)
        before=(self.ph/"config.json").read_bytes()
        with patch("engine.probe.cli_json",return_value={"localDaemon":"running",
                   "connectedDaemon":"reachable","home":str(self.user)}):
            self.assertIsNone(plan.commit(draft,"fake",["paseo"]))
        self.assertEqual(before,(self.ph/"config.json").read_bytes())
        self.assertEqual(len(draft.skipped),1)

    def test_bad_toml_allows_paseo(self):
        self.seed(b'model = [\n')
        report,rc=self.cli(["--mode","auto"])
        self.assertEqual(rc,3)
        self.assertEqual(report["written"],["paseo"])
        self.assertEqual((self.ch/"config.toml").read_bytes(),b'model = [\n')

    def test_stale_approval(self):
        self.seed()
        report,_=self.cli(["--mode","plan","--astra"])
        self.seed(b'model="gpt-6.2-astra" # new\n')
        with self.assertRaises(storage.Blocked):
            self.cli(["--mode","guided","--astra","--approve",report["token"]])
        self.assertFalse((self.ch/"AGENTS.md").exists())

    def test_unknown_model_preserved(self):
        self.seed(b'model="custom-model"\n')
        report,rc=self.cli(["--mode","auto","--scope","codex"])
        self.assertEqual(rc,3)
        self.assertEqual(report["written"],["rules"])
        self.assertEqual((self.ch/"config.toml").read_bytes(),b'model="custom-model"\n')

    def test_tampered_backup(self):
        self.seed()
        report,_=self.cli(["--mode","auto","--scope","codex"])
        run=report["backup_ids"][0]
        (plan.state_dir()/"backups"/run/"toml.bak").write_bytes(b"tampered")
        with self.assertRaises(storage.Blocked):
            self.cli(["--mode","rollback","--run-id",run])
        self.assertTrue((self.ch/"AGENTS.md").exists())

    def test_fallback_cli(self):
        with patch("engine.probe.candidates", side_effect=lambda n: ["broken","ok"] if n=="paseo" else []), \
             patch("engine.probe.invoke",side_effect=lambda cmd,*a,**kw:"0.21.6" if cmd=="ok" else None), \
             patch("engine.probe.cli_json",return_value=None):
            report,_=probe.inspect("paseo",self.ph,False)
        self.assertTrue(report["paseo_fallback"])

    @unittest.skipUnless(os.name=="nt","Windows launchers")
    def test_windows_launchers(self):
        self.seed()
        env=dict(os.environ,USERPROFILE=str(self.user))
        for cmd in (["cmd.exe","/d","/c",str(ROOT/"Paseo-Easy.cmd"),"--offline","--json"],
                    ["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
                     "-File",str(ROOT/"Paseo-Easy.ps1"),"-Mode","plan","-Offline","-Json","-Astra"]):
            result=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue(json.loads(result.stdout)["environment"]["offline"])

    @unittest.skipUnless(os.name=="nt","Windows .cmd quoting")
    def test_windows_cli_command_spaces(self):
        script=self.base/"test cli.cmd"
        script.write_bytes(b'@echo off\r\necho %1 %2 %3\r\n')
        self.assertEqual(probe.invoke(str(script),"daemon","status","--json"),"daemon status --json")


    def test_uncertain_effort_preserved(self):
        self.seed(b'model="gpt-6.2-astra"\nmodel_reasoning_effort="pro"\n')
        report,rc=self.cli(["--mode","auto"])
        self.assertEqual(rc,3)
        self.assertNotIn("toml",report["written"])
        self.assertIn("paseo",report["written"])

    @patch.object(sys, "platform", "darwin")
    def test_macos_defaults_and_report(self):
        os.environ.pop("CODEX_HOME")
        os.environ.pop("PASEO_HOME")
        paths = plan.targets(parser().parse_args([]))
        self.assertEqual(paths["toml"], self.user / ".codex/config.toml")
        self.assertEqual(paths["paseo"], self.user / ".paseo/config.json")
        env, cli = probe.inspect("all", None, True)
        self.assertIsNone(cli)
        self.assertEqual(env["os"], "macOS")
        report = plan.save_report(env)
        self.assertEqual(report.parent, self.user / "Library/Application Support/PaseoEasy/reports")
        self.assertEqual(json.loads(report.read_bytes()), env)

    @patch.object(sys, "platform", "darwin")
    def test_macos_skips_git_stub_without_developer_tools(self):
        with patch("engine.probe.search_path", return_value=["/usr/bin"]), \
             patch("engine.probe.shutil.which", return_value="/usr/bin/git"), \
             patch("engine.probe.invoke", return_value=None) as invoke:
            self.assertEqual(list(probe.candidates("git")), [])
            invoke.assert_called_once_with("/usr/bin/xcode-select", "-p")

    @patch.object(sys, "platform", "darwin")
    def test_macos_cli_search_and_child_path(self):
        binary = self.base / "custom bin"
        bundled = self.user / "Applications/Paseo.app/Contents/Resources/bin/paseo"
        bundled.parent.mkdir(parents=True)
        bundled.touch()
        with patch.dict(os.environ, PATH=os.pathsep.join([".", str(Path.cwd()), str(binary)])), \
             patch("engine.probe.shutil.which", return_value=None), \
             patch("engine.probe.os.access", side_effect=lambda p, mode: p == bundled), \
             patch("engine.probe.subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"ok")) as run:
            self.assertEqual(list(probe.candidates("paseo")), [str(bundled)])
            self.assertEqual(probe.invoke(str(bundled), "--version"), "ok")
            paths = run.call_args.kwargs["env"]["PATH"].split(os.pathsep)
            self.assertEqual(paths[0], str(binary))
            self.assertNotIn(str(Path.cwd()), paths)
            self.assertNotIn(".", paths)
            for p in (str(self.user / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"):
                self.assertIn(p, paths)

    @unittest.skipUnless(os.name=="posix","POSIX file modes")
    def test_posix_private_backup_and_restore(self):
        self.seed()
        target = self.ch / "config.toml"
        original = target.read_bytes()
        target.chmod(0o640)
        report, rc = self.cli(["--mode","auto","--scope","codex"])
        self.assertEqual(rc, 0)
        run = report["backup_ids"][0]
        self.assertEqual((plan.state_dir()/"backups"/run).stat().st_mode & 0o777, 0o700)
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)
        self.assertEqual((self.ch/"AGENTS.md").stat().st_mode & 0o777, 0o600)
        self.cli(["--mode","rollback","--run-id",run])
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)

    def test_auto_launcher_with_simulated_cli(self):
        self.seed()
        binary=self.base/"fake cli"
        binary.mkdir()
        for name in ["codex","opencode","agy","paseo","git","node","npm"]:
            if os.name == "nt":
                (binary/(name+".cmd")).write_bytes(('@echo off\r\n"'+sys.executable+
                    '" -B "'+str(binary/"fixture.py")+'" '+name+' %*\r\n').encode())
            else:
                script = binary / name
                cmd = shlex.join([sys.executable, "-B", str(binary/"fixture.py"), name])
                script.write_text('#!/bin/sh\nexec ' + cmd + ' "$@"\n', encoding="utf8")
                script.chmod(0o700)
        cases={" ".join([k,"--version"]):v for k,v in info(self.ph)["tools"].items()}
        cases.update({"codex login status":"Logged in","agy models":"gemini-4-neon",
            "opencode auth list":"deepseek","paseo daemon status --json":dict(
                localDaemon="running",connectedDaemon="reachable",home=str(self.ph),daemonVersion="0.21.6"),
            "paseo provider ls --json":[dict(provider=p,enabled=True,status="available",
                modes="auto,default,plan,build,full access") for p in probe.PROVIDERS],
            "paseo plugin ls --json":[],"paseo reload --json":{"appliedPaths":["daemon"]}})
        for p,data in info(self.ph)["providers"].items():
            cases["paseo provider models "+p+" --json"]=[dict(id=k,thinkingOptionIds=v)
                                                       for k,v in data["models"].items()]
        (binary/"fixture.py").write_text("import sys,json\ncases="+repr(cases)+
            "\nv=cases.get(' '.join(sys.argv[1:]),'1.2.3')\nprint(v if isinstance(v,str) else json.dumps(v))\n",
            encoding="utf8")
        env=dict(os.environ,USERPROFILE=str(self.user),HOME=str(self.user))
        paths = [binary, Path(sys.executable).parent]
        if os.name == "nt":
            system=Path(os.environ["SystemRoot"])
            paths.extend([system/"System32",system])
            env["ProgramFiles(x86)"]=env["ProgramFiles"]=str(self.base)
            launcher=[str(system/"System32/cmd.exe"),"/d","/c",str(ROOT/"Paseo-Easy.cmd")]
        else:
            paths.extend(["/usr/bin","/bin"])
            launcher=["/bin/sh",str(ROOT/"Paseo-Easy.command")]
        env["PATH"]=os.pathsep.join(map(str,paths))
        result=subprocess.run([*launcher,"--mode","auto","--paseo-home",str(self.ph)],
                              cwd=self.base,env=env,capture_output=True,timeout=45)
        self.assertEqual(result.returncode,0,(result.stdout.decode(errors="replace"),result.stderr))
        self.assertEqual(len(json.loads((self.ph/"config.json").read_bytes())["daemon"]["agentProfiles"]),8)
        self.assertEqual(codex.toml((self.ch/"config.toml").read_bytes())["model"],codex.ASTRA)


if __name__=="__main__":
    unittest.main()
