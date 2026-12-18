"""Tests for the zero-dependency local setup wizard and core refinements."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from engine import codex, plan, probe, storage, wizard
from tests.test_core import info


class WizardFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.ch = self.base / "codex"
        self.ch.mkdir()
        self.ph = self.base / "paseo"
        self.ph.mkdir()
        self.user = self.base / "user"
        self.user.mkdir()
        self.env = patch.dict(
            os.environ,
            {
                "CODEX_HOME": str(self.ch),
                "PASEO_HOME": str(self.ph),
                "LOCALAPPDATA": str(self.base / "local"),
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("OPENAI_BASE_URL", None)
        os.environ.pop("PASEO_HOST", None)
        self.home_patch = patch("pathlib.Path.home", return_value=self.user)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)
        (self.ch / "config.toml").write_bytes(b'model="gpt-6.2-astra"\n')
        (self.ph / "config.json").write_bytes(storage.encoded({"version": 1}))

    def _start_server(self):
        srv = wizard.WizardServer(offline=False, idle_timeout=0, startup_timeout=0)
        thread = threading.Thread(target=srv.run, kwargs={"open_browser": False}, daemon=True)
        thread.start()
        self.addCleanup(lambda: (srv.request_shutdown(), thread.join(timeout=3)))
        return srv, thread

    def _post(self, srv, path, payload=None, token=None):
        data = json.dumps(payload or {}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-Wizard-Token"] = token
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.port}{path}",
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_token_protection_and_html_boot(self):
        srv, _ = self._start_server()
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/", timeout=5)
        self.assertEqual(ctx.exception.code, 403)

        status, body = self._post(srv, "/api/inspect", {}, token="wrong-token")
        self.assertEqual(status, 403)
        self.assertFalse(body["ok"])

        with urllib.request.urlopen(srv.url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Paseo Easy", html)
            self.assertIn(srv.token, html)

    def test_full_wizard_flow_apply_rollback_and_shutdown(self):
        srv, thread = self._start_server()
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }):
            st, inspected = self._post(srv, "/api/inspect", {}, token=srv.token)
            self.assertEqual(st, 200)
            self.assertEqual(len(inspected["roles"]), 8)

            # Codex rules only (skip model migration) + Paseo enabled
            sel = {
                "codex_enabled": True,
                "codex_rules": True,
                "codex_astra": False,
                "paseo_enabled": True,
                "init_paseo": False,
            }
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200)
            self.assertIn("rules", preview["proposed"])
            self.assertNotIn("toml", preview["proposed"])
            self.assertIn("paseo", preview["proposed"])
            self.assertTrue(preview["token"])

            # Wrong approval token must be rejected
            st, bad = self._post(srv, "/api/apply", dict(sel, approve="0" * 64), token=srv.token)
            self.assertEqual(st, 400)
            self.assertFalse(bad["ok"])

            # Correct approval token applies changes
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            self.assertEqual(applied["decision"], "applied")
            self.assertEqual(len(applied["backup_ids"]), 2)
            self.assertTrue((self.ch / "AGENTS.md").exists())
            self.assertEqual(codex.toml((self.ch / "config.toml").read_bytes())["model"], "gpt-6.2-astra")
            self.assertEqual(len(json.loads((self.ph / "config.json").read_bytes())["daemon"]["agentProfiles"]), 8)

            # Backups endpoint lists both runs
            st, bk = self._post(srv, "/api/backups", {}, token=srv.token)
            self.assertEqual(st, 200)
            self.assertGreaterEqual(len(bk["backups"]), 2)

            # Rollback reverses both stages
            for run_id in reversed(applied["backup_ids"]):
                st, rb = self._post(srv, "/api/rollback", {"run_id": run_id}, token=srv.token)
                self.assertEqual(st, 200, rb)
                self.assertEqual(rb["decision"], "rolled_back")
            self.assertFalse((self.ch / "AGENTS.md").exists())
            self.assertEqual(json.loads((self.ph / "config.json").read_bytes()), {"version": 1})

        # Shutdown closes server cleanly
        st, bye = self._post(srv, "/api/shutdown", {}, token=srv.token)
        self.assertEqual(st, 200)
        self.assertEqual(bye["decision"], "closing")
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_skip_all_modules_is_noop(self):
        srv, _ = self._start_server()
        st, res = self._post(
            srv,
            "/api/preview",
            {"codex_enabled": False, "paseo_enabled": False},
            token=srv.token,
        )
        self.assertEqual(st, 200)
        self.assertEqual(res["decision"], "noop")
        self.assertEqual(res["proposed"], {})

    def test_opencode_supports_non_deepseek_providers(self):
        def fake_invoke(cmd, *args, **kwargs):
            if args == ("--version",):
                return "2.4.3"
            if args == ("auth", "list"):
                return "openrouter  configured"
            return None

        with patch("engine.probe.candidates", side_effect=lambda n: ["opencode"] if n == "opencode" else []), \
             patch("engine.probe.invoke", side_effect=fake_invoke):
            result, _ = probe.inspect("all", self.ph, False)
        self.assertEqual(result["auth"]["opencode"], "已配置，未验证推理")

    def test_resource_root_respects_pyinstaller_meipass(self):
        with patch.object(sys, "_MEIPASS", str(self.base), create=True):
            self.assertEqual(plan.resource_root(), self.base)

    @patch.object(sys, "platform", "darwin")
    def test_macos_noop_leaves_no_state(self):
        with patch("engine.plan.probe.inspect", return_value=(info(self.ph), "fake-cli")):
            wizard.handle_inspect({})
            options = dict(codex_enabled=True, codex_rules=False, codex_astra=False,
                           paseo_enabled=False)
            wizard.handle_preview(options)
            self.assertEqual(wizard.handle_apply(options)["decision"], "unchanged")
        self.assertFalse(plan.state_dir().exists())

    @patch.object(sys, "platform", "darwin")
    def test_macos_bundle_and_browser(self):
        contents = self.base / "Paseo-Easy.app/Contents"
        with patch.object(sys, "_MEIPASS", str(contents / "Frameworks"), create=True):
            self.assertEqual(plan.resource_root(), contents / "Resources")
        srv = wizard.WizardServer(offline=True, idle_timeout=0, startup_timeout=0.1)
        with patch("engine.wizard._has_pywebview") as detect, \
             patch("engine.wizard._find_edge", return_value=None), \
             patch("engine.wizard.webbrowser.open") as browser, patch.object(sys, "stdout", None):
            self.assertEqual(srv.run(), 0)
        detect.assert_not_called()
        browser.assert_called_once_with(srv.url)

    def test_preview_reuses_inspect_probe_cache(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")) as mocked_inspect:
            st, _ = self._post(srv, "/api/inspect", {}, token=srv.token)
            self.assertEqual(st, 200)
            st, preview = self._post(
                srv,
                "/api/preview",
                {"codex_enabled": True, "codex_rules": True, "codex_astra": False, "paseo_enabled": True},
                token=srv.token,
            )
            self.assertEqual(st, 200)
            self.assertIn("paseo", preview["proposed"])
            self.assertEqual(mocked_inspect.call_count, 1)

    def test_shutdown_accepts_non_json_beacon(self):
        srv, thread = self._start_server()
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.port}/api/shutdown?token={srv.token}",
            data=b"not-json-beacon",
            headers={"Content-Type": "text/plain"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(body["decision"], "closing")
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_startup_timeout_auto_exits_without_connection(self):
        srv = wizard.WizardServer(offline=True, idle_timeout=0, startup_timeout=0.15)
        thread = threading.Thread(target=srv.run, kwargs={"open_browser": False}, daemon=True)
        thread.start()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_windowed_mode_handles_none_stdout(self):
        srv = wizard.WizardServer(offline=True, idle_timeout=0, startup_timeout=0.1)
        with patch("engine.wizard._has_pywebview", return_value=False), \
             patch("engine.wizard.open_window", return_value="edge_app"), \
             patch.object(sys, "stdout", None):
            rc = srv.run(open_browser=True)
        self.assertEqual(rc, 0)

    def test_session_cookie_survives_f5_reload_without_query_token(self):
        srv, _ = self._start_server()
        with urllib.request.urlopen(srv.url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            cookie_hdr = resp.headers.get("Set-Cookie", "")
            self.assertIn("HttpOnly", cookie_hdr)
            self.assertIn("SameSite=Strict", cookie_hdr)
            cookie_pair = cookie_hdr.split(";", 1)[0]

        # Simulate pressing F5 after history.replaceState("/") removed ?token=
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.port}/",
            headers={"Cookie": cookie_pair},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("Paseo Easy", resp.read().decode("utf-8"))

    def test_probe_cache_expires_after_ttl(self):
        srv = wizard.WizardServer(offline=False, idle_timeout=0, startup_timeout=0, cache_ttl=0.05)
        thread = threading.Thread(target=srv.run, kwargs={"open_browser": False}, daemon=True)
        thread.start()
        self.addCleanup(lambda: (srv.request_shutdown(), thread.join(timeout=3)))
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")) as mocked:
            self._post(srv, "/api/inspect", {}, token=srv.token)
            import time as _t
            _t.sleep(0.08)
            self._post(srv, "/api/preview", {"codex_enabled": True, "paseo_enabled": True}, token=srv.token)
            self.assertEqual(mocked.call_count, 2)

    def test_wizard_role_override_and_upgrade_preserves_custom_model(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }):
            sel = {
                "codex_enabled": False,
                "paseo_enabled": True,
                "role_overrides": {
                    "paseo-easy-coder": {
                        "provider": "codex",
                        "model": codex.ASTRA,
                        "thinkingOptionId": "medium",
                    }
                },
            }
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200)
            self.assertIn("paseo", preview["proposed"])
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            self.assertEqual(applied["decision"], "applied")

            cfg = json.loads((self.ph / "config.json").read_bytes())
            coder = next(r for r in cfg["daemon"]["agentProfiles"] if r["id"] == "paseo-easy-coder")
            self.assertEqual(coder["model"], codex.ASTRA)
            self.assertEqual(coder["thinkingOptionId"], "medium")

            # Subsequent upgrade without overrides must preserve the user-selected model & thinking
            st, recheck = self._post(srv, "/api/preview", {"codex_enabled": False, "paseo_enabled": True}, token=srv.token)
            self.assertEqual(st, 200)
            self.assertEqual(recheck["proposed"], {})
            self.assertEqual(recheck["skipped"], [])

    def test_wizard_enable_other_ready_agent_and_assign_role(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        fake["providers"]["claude"] = {
            "available": False,
            "status": "available",
            "enabled": False,
            "modes": ["full-access", "default"],
            "models": {"claude-sonnet-4": ["default", "high"]},
        }
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }):
            sel = {
                "codex_enabled": False,
                "paseo_enabled": True,
                "enabled_providers": {"claude": True},
                "role_overrides": {
                    "paseo-easy-advisor": {
                        "provider": "claude",
                        "model": "claude-sonnet-4",
                        "thinkingOptionId": "high",
                    }
                },
            }
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200, preview)
            self.assertIn("paseo", preview["proposed"])
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            cfg = json.loads((self.ph / "config.json").read_bytes())
            self.assertTrue(cfg["agents"]["providers"]["claude"]["enabled"])
            advisor = next(r for r in cfg["daemon"]["agentProfiles"] if r["id"] == "paseo-easy-advisor")
            self.assertEqual((advisor["provider"], advisor["model"], advisor["thinkingOptionId"]),
                             ("claude", "claude-sonnet-4", "high"))

    def test_wizard_rejects_enabling_unavailable_agent(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        fake["providers"]["claude"] = {
            "available": False,
            "status": "unavailable",
            "enabled": False,
            "modes": [],
            "models": {},
        }
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")):
            st, preview = self._post(
                srv,
                "/api/preview",
                {"codex_enabled": False, "paseo_enabled": True, "enabled_providers": {"claude": True}},
                token=srv.token,
            )
            self.assertEqual(st, 200)
            self.assertNotIn("paseo", preview["proposed"])
            self.assertTrue(any("未就绪" in s["reason"] for s in preview["skipped"]))

    def test_probe_discovers_dynamic_providers_beyond_defaults(self):
        def fake_cli_json(cli, home, *args, **kwargs):
            if args == ("daemon", "status"):
                return {"localDaemon": "running", "connectedDaemon": "reachable",
                        "home": str(self.ph), "daemonVersion": "0.21.6"}
            if args == ("provider", "ls"):
                return {"providers": [
                    {"provider": "codex", "status": "available", "enabled": True, "modes": "full-access"},
                    {"provider": "claude", "status": "available", "enabled": False, "modes": "full-access"},
                ]}
            if args == ("provider", "models", "claude"):
                return {"models": [{"id": "claude-sonnet-4", "thinkingOptionIds": ["default", "high"]}]}
            if args == ("provider", "models", "codex"):
                return {"models": [{"id": codex.ASTRA, "thinkingOptionIds": ["medium"]}]}
            if args == ("plugin", "ls"):
                return []
            return None

        with patch("engine.probe.candidates", side_effect=lambda n: ["paseo"] if n == "paseo" else []), \
             patch("engine.probe.invoke", return_value="0.21.6"), \
             patch("engine.probe.cli_json", side_effect=fake_cli_json):
            result, _ = probe.inspect("all", self.ph, False)
        self.assertIn("claude", result["providers"])
        self.assertEqual(result["providers"]["claude"]["status"], "available")
        self.assertFalse(result["providers"]["claude"]["enabled"])
        self.assertIn("claude-sonnet-4", result["providers"]["claude"]["models"])

    def test_default_model_degrades_gracefully_when_missing(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        # Remove default models from target PC catalog, leaving only a generic available model
        for pdata in fake["providers"].values():
            pdata["models"] = {"other-available-model": ["default"]}
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }):
            sel = {"codex_enabled": False, "paseo_enabled": True}
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200, preview)
            self.assertIn("paseo", preview["proposed"])
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            cfg = json.loads((self.ph / "config.json").read_bytes())
            # All default roles should have cleanly degraded to dynamic (no missing model written)
            self.assertTrue(all("model" not in r for r in cfg["daemon"]["agentProfiles"]))

    def test_wizard_enables_4_plugins_and_better_translation_with_rollback(self):
        srv, _ = self._start_server()
        seed_cfg = {
            "version": 1,
            "pluginsEnabled": False,
            "plugins": {
                "better-paseo": {"source": "directory", "enabled": False},
                "genui": {"source": "directory", "enabled": False},
                "paseo-bots": {"source": "directory", "enabled": True},
            },
        }
        (self.ph / "config.json").write_bytes(storage.encoded(seed_cfg))
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }), \
             patch("engine.probe.install_plugin", return_value=True) as mocked_install:
            sel = {
                "codex_enabled": False,
                "paseo_enabled": True,
                "plugin_toggles": {
                    "better-paseo": True,
                    "genui": True,
                    "paseo-bots": True,
                    "paseo-sidechat": True,
                },
                "better_translation": True,
            }
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200, preview)
            self.assertIn("paseo", preview["proposed"])
            self.assertIn("better_translation", preview["proposed"])
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            # Missing plugin (paseo-sidechat) should have been installed via CLI
            mocked_install.assert_called_once_with("fake-cli", self.ph, "moyf/sidechat")
            cfg = json.loads((self.ph / "config.json").read_bytes())
            self.assertTrue(cfg["pluginsEnabled"])
            self.assertTrue(cfg["plugins"]["better-paseo"]["enabled"])
            self.assertTrue(cfg["plugins"]["genui"]["enabled"])

            trans_path = self.ph / "plugin-settings" / "better-paseo" / "timeline-translation.json"
            self.assertTrue(trans_path.is_file())
            trans = json.loads(trans_path.read_bytes())
            self.assertTrue(trans["values"]["enabled"])
            self.assertEqual(trans["values"]["mode"], "free")

            # Rollback removes newly created translation file and restores config.json
            st, rb = self._post(srv, "/api/rollback", {"run_id": applied["backup_ids"][0]}, token=srv.token)
            self.assertEqual(st, 200, rb)
            self.assertFalse(trans_path.exists())
            self.assertEqual(json.loads((self.ph / "config.json").read_bytes()), seed_cfg)

    def test_wizard_applies_local_voice_features_and_rollbacks(self):
        srv, _ = self._start_server()
        fake = info(self.ph)
        with patch("engine.plan.probe.inspect", return_value=(fake, "fake-cli")), \
             patch("engine.plan.probe.cli_json", return_value={
                 "localDaemon": "running", "connectedDaemon": "reachable", "home": str(self.ph)
             }), \
             patch("engine.probe.reload_local", return_value={
                 "appliedPaths": 1, "restartRequiredPaths": 0, "overrideControlledPaths": 0
             }):
            sel = {"codex_enabled": False, "paseo_enabled": True, "voice_enabled": True}
            st, preview = self._post(srv, "/api/preview", sel, token=srv.token)
            self.assertEqual(st, 200, preview)
            st, applied = self._post(srv, "/api/apply", dict(sel, approve=preview["token"]), token=srv.token)
            self.assertEqual(st, 200, applied)
            cfg = json.loads((self.ph / "config.json").read_bytes())
            self.assertEqual(cfg["features"]["dictation"], {
                "enabled": True,
                "stt": {"provider": "local", "model": "sense-voice-int8"},
            })
            self.assertEqual(cfg["features"]["voiceMode"], {
                "enabled": True,
                "stt": {"provider": "local", "model": "sense-voice-int8"},
                "tts": {"provider": "local", "model": "kokoro-int8-multi-lang-v1_1"},
            })
            # Disabling voice turns both dictation.enabled and voiceMode.enabled to False
            sel_off = {"codex_enabled": False, "paseo_enabled": True, "voice_enabled": False}
            st, prev_off = self._post(srv, "/api/preview", sel_off, token=srv.token)
            self.assertEqual(st, 200, prev_off)
            st, app_off = self._post(srv, "/api/apply", dict(sel_off, approve=prev_off["token"]), token=srv.token)
            self.assertEqual(st, 200, app_off)
            cfg_off = json.loads((self.ph / "config.json").read_bytes())
            self.assertFalse(cfg_off["features"]["dictation"]["enabled"])
            self.assertFalse(cfg_off["features"]["voiceMode"]["enabled"])
            # Rollback both runs cleanly
            for run_id in (app_off["backup_ids"][0], applied["backup_ids"][0]):
                st, rb = self._post(srv, "/api/rollback", {"run_id": run_id}, token=srv.token)
                self.assertEqual(st, 200, rb)
            self.assertEqual(json.loads((self.ph / "config.json").read_bytes()), {"version": 1})


if __name__ == "__main__":
    unittest.main()
