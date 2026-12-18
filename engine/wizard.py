"""Local zero-dependency setup wizard server. Closes cleanly when setup ends."""
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from . import paseo, plan, probe, storage

MAX_BODY = 64 * 1024
IDLE_TIMEOUT_AFTER_CONNECT = 15.0
STARTUP_CONNECT_TIMEOUT = 30.0
PROBE_CACHE_TTL = 60.0
SESSION_COOKIE = "paseo_wizard"


def _ui_html():
    path = plan.resource_root() / "engine" / "ui" / "wizard.html"
    return path.read_text(encoding="utf-8")


def _managed_roles(existing_path=None):
    spec = paseo.policy(plan.resource_root())
    existing_map = {}
    if existing_path is not None:
        try:
            raw = storage.read(existing_path)
            if raw:
                cfg = paseo.validate(storage.parse(raw))
                existing_map = {r["id"]: r for r in cfg.get("daemon", {}).get("agentProfiles", [])}
        except (storage.Blocked, OSError, ValueError):
            existing_map = {}
    roles = []
    for r in spec["daemon"]["agentProfiles"]:
        prev = existing_map.get(r["id"], {})
        item = {
            "id": r["id"],
            "name": r["name"],
            "notes": r.get("notes", ""),
            "provider": prev.get("provider") or r["provider"],
            "default_provider": r["provider"],
            "modeId": prev.get("modeId") or r["modeId"],
            "model": prev.get("model") if prev else (r.get("model") or ""),
            "thinkingOptionId": prev.get("thinkingOptionId") if prev else (r.get("thinkingOptionId") or ""),
            "default_model": r.get("model") or "",
            "default_thinking": r.get("thinkingOptionId") or "",
            "color": r.get("color", "indigo"),
        }
        roles.append(item)
    return roles


def _scope_for(codex_enabled, paseo_enabled):
    if codex_enabled and paseo_enabled:
        return "all"
    if codex_enabled:
        return "codex"
    if paseo_enabled:
        return "paseo"
    return None


def _make_args(payload, *, mode="plan", offline=False):
    codex_enabled = bool(payload.get("codex_enabled", True))
    paseo_enabled = bool(payload.get("paseo_enabled", True))
    scope = _scope_for(codex_enabled, paseo_enabled)
    paseo_home = (payload.get("paseo_home") or "").strip() or None
    project = (payload.get("project") or "").strip() or None
    raw_overrides = payload.get("role_overrides")
    role_overrides = raw_overrides if isinstance(raw_overrides, dict) else None
    raw_providers = payload.get("enabled_providers")
    enabled_providers = raw_providers if isinstance(raw_providers, dict) else None
    raw_plugins = payload.get("plugin_toggles")
    plugin_toggles = raw_plugins if isinstance(raw_plugins, dict) else None
    better_translation = payload.get("better_translation")
    if better_translation is not None:
        better_translation = bool(better_translation)
    voice_enabled = payload.get("voice_enabled")
    if voice_enabled is not None:
        voice_enabled = bool(voice_enabled)
    return SimpleNamespace(
        mode=mode,
        scope=scope or "all",
        paseo_home=paseo_home if scope != "codex" else None,
        project=project if scope != "paseo" else None,
        offline=bool(offline or payload.get("offline")),
        init_paseo=bool(payload.get("init_paseo", False)) if scope != "codex" else False,
        rules=None,
        config_draft=None,
        astra=bool(payload.get("codex_astra", False)) if scope != "paseo" else False,
        apply_rules=bool(payload.get("codex_rules", True)) if scope != "paseo" else False,
        role_overrides=role_overrides if scope != "codex" else None,
        enabled_providers=enabled_providers if scope != "codex" else None,
        plugin_toggles=plugin_toggles if scope != "codex" else None,
        better_translation=better_translation if scope != "codex" else None,
        voice_enabled=voice_enabled if scope != "codex" else None,
        as_json=True,
        run_id=(payload.get("run_id") or "").strip() or None,
        approve=(payload.get("approve") or "").strip() or None,
    ), scope


def _save_report(report):
    try:
        return str(plan.save_report(report))
    except (OSError, storage.Blocked):
        return None


def handle_inspect(payload, default_offline=False, cache_sink=None):
    ns, _ = _make_args(
        {
            "codex_enabled": True,
            "paseo_enabled": True,
            "codex_rules": True,
            "codex_astra": False,
            "paseo_home": payload.get("paseo_home"),
            "project": payload.get("project"),
            "offline": default_offline or payload.get("offline", False),
        },
        mode="check",
        offline=default_offline,
    )
    draft, info, cli = plan.make(ns)
    if cache_sink is not None:
        cache_sink((ns.paseo_home, ns.offline), (info, cli))
    environment = {k: v for k, v in info.items() if k not in ("providers", "plugins")}
    providers_summary = {
        name: {
            "available": bool(data.get("available")),
            "status": data.get("status") or ("available" if data.get("available") else "unavailable"),
            "enabled": bool(data.get("enabled", data.get("available"))),
            "models_count": len(data.get("models") or {}),
            "models": data.get("models") or {},
            "modes": data.get("modes") or [],
        }
        for name, data in (info.get("providers") or {}).items()
    }
    return {
        "ok": True,
        "environment": environment,
        "providers": providers_summary,
        "audit": draft.audit,
        "targets": {k: str(v) for k, v in draft.targets.items()},
        "skipped": draft.skipped,
        "manual": draft.manual,
        "roles": _managed_roles(draft.targets.get("paseo")),
        "recommended_plugins": list(paseo.RECOMMENDED_PLUGINS),
        "backups": plan.list_backups(),
    }


def handle_preview(payload, default_offline=False, cached_probe=None):
    ns, scope = _make_args(payload, mode="plan", offline=default_offline)
    if scope is None:
        return {
            "ok": True,
            "decision": "noop",
            "proposed": {},
            "targets": {},
            "skipped": [],
            "manual": ["未选择 Codex 或 Paseo，将不会修改任何文件。"],
            "token": None,
            "audit": {},
        }
    draft, info, _ = plan.make(ns, cached_probe=cached_probe)
    return {
        "ok": True,
        "decision": "preview" if draft.changes else "unchanged",
        "scope": scope,
        "proposed": draft.descriptions,
        "targets": {k: str(draft.targets[k]) for k in draft.changes},
        "all_targets": {k: str(v) for k, v in draft.targets.items()},
        "skipped": draft.skipped,
        "manual": draft.manual,
        "token": draft.token() if draft.changes else None,
        "audit": draft.audit,
        "environment": {k: v for k, v in info.items() if k not in ("providers", "plugins")},
    }


def handle_apply(payload, default_offline=False, cached_probe=None):
    if default_offline or payload.get("offline"):
        raise storage.Blocked("离线模式仅支持环境检测与预览，不执行写入")
    ns, scope = _make_args(payload, mode="guided", offline=False)
    if scope is None:
        return {
            "ok": True,
            "decision": "unchanged",
            "written": [],
            "backup_ids": [],
            "skipped": [],
            "manual": ["未选择任何模块，未执行写入。"],
            "backups": plan.list_backups(),
        }
    draft, info, cli = plan.make(ns, cached_probe=cached_probe)
    environment = {k: v for k, v in info.items() if k not in ("providers", "plugins")}
    report = {
        "mode": "wizard",
        "scope": scope,
        "environment": environment,
        "audit": draft.audit,
        "proposed": draft.descriptions,
        "skipped": draft.skipped,
        "manual": draft.manual,
        "token": draft.token() if draft.changes else None,
        "decision": "preview",
        "backup_ids": [],
        "written": [],
        "inference_verified": False,
        "memory_cleared": False,
    }
    if not draft.changes:
        report["decision"] = "unchanged"
        report["report_path"] = None if sys.platform == "darwin" else _save_report(report)
        report["backups"] = plan.list_backups()
        report["ok"] = True
        return report
    if not ns.approve or ns.approve != report["token"]:
        raise storage.Blocked("预览已变化，请返回重新预览后再执行写入")

    plan.apply_plan(draft, cli, scope, report)
    report["report_path"] = _save_report(report)
    report["backups"] = plan.list_backups()
    report["ok"] = True
    return report


def handle_rollback(payload, default_offline=False):
    if default_offline or payload.get("offline"):
        raise storage.Blocked("离线模式不支持回滚")
    run_id = (payload.get("run_id") or "").strip()
    if not run_id:
        raise storage.Blocked("请选择要恢复的备份编号")
    ns = SimpleNamespace(
        mode="rollback",
        scope="all",
        paseo_home=(payload.get("paseo_home") or "").strip() or None,
        run_id=run_id,
    )
    restored = plan.rollback_run(ns)
    return {
        "ok": True,
        "decision": "rolled_back" if restored else "unchanged",
        "backup_id": restored,
        "note": "回滚已核对备份差异。若回滚了 Paseo 配置，请在 Paseo 桌面版中确认重载状态。",
        "backups": plan.list_backups(),
    }


def _find_edge():
    if os.name != "nt":
        return None
    candidates = []
    for env_key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if base:
            candidates.append(Path(base) / "Microsoft/Edge/Application/msedge.exe")
    found = shutil.which("msedge")
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _centered_rect(width=900, height=580):
    if os.name == "nt":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            sw = int(user32.GetSystemMetrics(0))
            sh = int(user32.GetSystemMetrics(1))
            if sw >= width and sh >= height:
                return width, height, (sw - width) // 2, (sh - height) // 2
        except Exception:
            pass
    return width, height, None, None


def _has_pywebview():
    try:
        import webview  # noqa: F401
        return True
    except ImportError:
        return False


def open_window(url):
    edge = _find_edge()
    if edge:
        w, h, x, y = _centered_rect(900, 580)
        cmd = [edge, f"--app={url}", f"--window-size={w},{h}"]
        if x is not None and y is not None:
            cmd.append(f"--window-position={x},{y}")
        try:
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return "edge_app"
        except OSError:
            pass
    webbrowser.open(url)
    return "browser"


class WizardServer:
    """Thread-safe local HTTP server with one-time token and auto-exit."""

    def __init__(self, *, offline=False, paseo_home=None, project=None,
                 idle_timeout=IDLE_TIMEOUT_AFTER_CONNECT,
                 startup_timeout=STARTUP_CONNECT_TIMEOUT,
                 cache_ttl=PROBE_CACHE_TTL):
        self.token = secrets.token_urlsafe(24)
        self.offline = offline
        self.default_paseo_home = paseo_home
        self.default_project = project
        self.idle_timeout = idle_timeout
        self.startup_timeout = startup_timeout
        self.cache_ttl = cache_ttl
        self.stop_event = threading.Event()
        self.connected = False
        now = time.monotonic()
        self.started_at = now
        self.last_seen = now
        self._lock = threading.Lock()
        self._probe_cache = None
        self.frameless = False
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._make_handler())
        self.httpd.daemon_threads = True

    def _set_cache(self, key, value):
        with self._lock:
            self._probe_cache = (key, value, time.monotonic())

    def _clear_cache(self):
        with self._lock:
            self._probe_cache = None

    def _get_cache(self, payload):
        paseo_home = (payload.get("paseo_home") or "").strip() or None
        offline = bool(self.offline or payload.get("offline"))
        with self._lock:
            if not self._probe_cache:
                return None
            key, value, ts = self._probe_cache
            if self.cache_ttl and (time.monotonic() - ts) > self.cache_ttl:
                self._probe_cache = None
                return None
            if key == (paseo_home, offline):
                return value
        return None

    @property
    def port(self):
        return self.httpd.server_address[1]

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/?token={urllib.parse.quote(self.token)}"

    def touch(self):
        with self._lock:
            self.connected = True
            self.last_seen = time.monotonic()

    def request_shutdown(self):
        if not self.stop_event.is_set():
            self.stop_event.set()
            threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    def _valid_token(self, candidate):
        return isinstance(candidate, str) and hmac.compare_digest(candidate, self.token)

    def _make_handler(self):
        wizard = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _send(self, status, body, content_type, extra_headers=None):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:",
                )
                for k, v in (extra_headers or ()):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _cookie_token(self):
                raw = self.headers.get("Cookie")
                if not raw:
                    return ""
                jar = SimpleCookie()
                try:
                    jar.load(raw)
                except Exception:
                    return ""
                morsel = jar.get(SESSION_COOKIE)
                return morsel.value if morsel else ""

            def _send_json(self, status, data):
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send(status, raw, "application/json; charset=utf-8")

            def _read_json(self):
                length = int(self.headers.get("Content-Length") or "0")
                if length < 0 or length > MAX_BODY:
                    raise storage.Blocked("请求体过大")
                if length == 0:
                    return {}
                raw = self.rfile.read(length)
                obj = json.loads(raw.decode("utf-8"))
                if not isinstance(obj, dict):
                    raise storage.Blocked("请求格式无效")
                return obj

            def do_GET(self):
                parsed = urllib.parse.urlsplit(self.path)
                if parsed.path != "/":
                    self._send(404, b"Not Found", "text/plain; charset=utf-8")
                    return
                query = urllib.parse.parse_qs(parsed.query)
                candidate = (query.get("token") or [""])[0] or self._cookie_token()
                if not wizard._valid_token(candidate):
                    self._send(403, b"Forbidden", "text/plain; charset=utf-8")
                    return
                wizard.touch()
                boot = json.dumps(
                    {
                        "token": wizard.token,
                        "offline": wizard.offline,
                        "frameless": wizard.frameless,
                        "paseo_home": wizard.default_paseo_home or "",
                        "project": wizard.default_project or "",
                    },
                    ensure_ascii=False,
                ).replace("<", "\\u003c")
                html = _ui_html().replace("__WIZARD_BOOT__", boot)
                cookie = f"{SESSION_COOKIE}={wizard.token}; HttpOnly; SameSite=Strict; Path=/"
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                           extra_headers=[("Set-Cookie", cookie)])

            def do_POST(self):
                parsed = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parsed.query)
                header_token = (
                    self.headers.get("X-Wizard-Token")
                    or (query.get("token") or [""])[0]
                    or self._cookie_token()
                )
                if not wizard._valid_token(header_token):
                    self._send_json(403, {"ok": False, "error": "会话令牌无效"})
                    return
                wizard.touch()
                if parsed.path == "/api/shutdown":
                    self._send_json(200, {"ok": True, "decision": "closing"})
                    wizard.request_shutdown()
                    return
                if parsed.path == "/api/heartbeat":
                    self._send_json(200, {"ok": True})
                    return
                try:
                    payload = self._read_json()
                    if wizard.default_paseo_home and "paseo_home" not in payload:
                        payload["paseo_home"] = wizard.default_paseo_home
                    if wizard.default_project and "project" not in payload:
                        payload["project"] = wizard.default_project
                    if parsed.path == "/api/inspect":
                        result = handle_inspect(
                            payload,
                            default_offline=wizard.offline,
                            cache_sink=wizard._set_cache,
                        )
                    elif parsed.path == "/api/preview":
                        result = handle_preview(
                            payload,
                            default_offline=wizard.offline,
                            cached_probe=wizard._get_cache(payload),
                        )
                    elif parsed.path == "/api/apply":
                        try:
                            result = handle_apply(
                                payload,
                                default_offline=wizard.offline,
                                cached_probe=wizard._get_cache(payload),
                            )
                        except Exception:
                            wizard._clear_cache()
                            raise
                    elif parsed.path == "/api/rollback":
                        wizard._clear_cache()
                        result = handle_rollback(payload, default_offline=wizard.offline)
                    elif parsed.path == "/api/backups":
                        result = {"ok": True, "backups": plan.list_backups()}
                    else:
                        self._send_json(404, {"ok": False, "error": "未知接口"})
                        return
                    self._send_json(200, result)
                except (storage.Blocked, OSError, ValueError, KeyError, TypeError) as error:
                    self._send_json(400, {"ok": False, "error": plan.reason(error)})

        return Handler

    def _watchdog(self):
        interval = min(2.0, max(0.05, min(
            self.idle_timeout or 2.0,
            self.startup_timeout or 2.0,
        ) / 2.0))
        while not self.stop_event.wait(interval):
            now = time.monotonic()
            with self._lock:
                if self.connected and self.idle_timeout and (now - self.last_seen) > self.idle_timeout:
                    self.request_shutdown()
                    return
                if not self.connected and self.startup_timeout and (now - self.started_at) > self.startup_timeout:
                    self.request_shutdown()
                    return

    def _run_pywebview(self):
        import webview

        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PaseoEasy.SetupWizard")
            except Exception:
                pass

        self.frameless = True
        w, h, x, y = _centered_rect(900, 580)
        server_thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            daemon=True,
        )
        server_thread.start()

        window_ref = {"win": None}

        class NativeBridge:
            def minimize(self_inner):
                win = window_ref["win"]
                if win is not None:
                    win.minimize()

            def close(self_inner):
                win = window_ref["win"]
                if win is not None:
                    win.destroy()

        kwargs = dict(
            title="Paseo Easy",
            url=self.url,
            width=w,
            height=h,
            resizable=False,
            frameless=True,
            easy_drag=False,
            background_color="#1C1C1E",
            js_api=NativeBridge(),
        )
        if x is not None and y is not None:
            kwargs["x"] = x
            kwargs["y"] = y
        win = webview.create_window(**kwargs)
        window_ref["win"] = win
        win.events.closed += self.request_shutdown

        def apply_taskbar_icon():
            if os.name != "nt":
                return
            ico_path = plan.resource_root() / "assets" / "icon.ico"
            if not ico_path.is_file():
                return
            try:
                import System.Drawing as Drawing  # type: ignore
                from webview.platforms.winforms import BrowserView  # type: ignore
                for form in list(BrowserView.instances.values()):
                    form.ShowInTaskbar = True
                    form.Icon = Drawing.Icon(str(ico_path))
            except Exception:
                pass

        if sys.stdout:
            print(f"Paseo Easy 引导向导已启动（pywebview_frameless）：{self.url}")
        try:
            webview.start(
                func=apply_taskbar_icon,
                gui="edgechromium" if os.name == "nt" else None,
            )
        finally:
            self.request_shutdown()
            server_thread.join(timeout=2)
            self.httpd.server_close()
        return 0

    def run(self, *, open_browser=True):
        if open_browser and sys.platform != "darwin" and _has_pywebview():
            try:
                return self._run_pywebview()
            except Exception:
                self.frameless = False
        if (self.idle_timeout and self.idle_timeout > 0) or (self.startup_timeout and self.startup_timeout > 0):
            threading.Thread(target=self._watchdog, daemon=True).start()
        if open_browser:
            mode = open_window(self.url)
            if sys.stdout:
                print(f"Paseo Easy 引导向导已启动（{mode}）：{self.url}")
                print("完成设置或关闭窗口后程序将自动退出。")
        try:
            self.httpd.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop_event.set()
            self.httpd.server_close()
        return 0


def launch(args):
    server = WizardServer(
        offline=bool(getattr(args, "offline", False)),
        paseo_home=getattr(args, "paseo_home", None),
        project=getattr(args, "project", None),
    )
    return server.run(open_browser=not getattr(args, "no_browser", False))
