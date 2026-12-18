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
        self.base = Path(self.temp.name)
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
        with patch("engine.wizard.open_window", return_value="edge_app"), \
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


if __name__ == "__main__":
    unittest.main()
