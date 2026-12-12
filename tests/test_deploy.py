import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class WatchdogNotify(unittest.TestCase):
    def test_watchdogsec_requires_sd_notify_pings(self):
        unit = _read("deploy/kiosk-watchdog.service")
        script = _read("deploy/config/kiosk_watchdog.sh")
        if "WatchdogSec=" in unit:
            self.assertIn("WATCHDOG=1", script)
            self.assertIn("systemd-notify", script)
            # definition + call sites (init waits and main loop)
            self.assertGreaterEqual(script.count("notify_watchdog"), 4)
            self.assertIn("NotifyAccess=", unit)


class InstallServices(unittest.TestCase):
    def test_referenced_repo_paths_exist(self):
        script = _read("deploy/install-services.sh")
        for rel in sorted(set(re.findall(r"\$REPO_DIR/([A-Za-z0-9_./-]+)", script))):
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)

    def test_installed_unit_names_match_enabled_names(self):
        script = _read("deploy/install-services.sh")
        installed = set(re.findall(r'install_unit "[^"]+" (\S+)', script))
        for name in ("tubehaus-cec-volume.service",
                     "tubehaus-control-dashboard.service",
                     "tubehaus-kiosk-watchdog.service"):
            self.assertIn(name, installed)
            self.assertIn(name, script)  # enabled/started by the loops below


class InstallKiosk(unittest.TestCase):
    def test_referenced_repo_paths_exist(self):
        script = _read("deploy/config/install-kiosk.sh")
        for rel in sorted(set(re.findall(r"(?:^|[\s|])((?:deploy|tubehaus_ext)/[A-Za-z0-9_./-]+)", script, re.M))):
            self.assertTrue(os.path.exists(os.path.join(ROOT, os.path.normpath(rel))), rel)

    def test_enabled_units_are_installed(self):
        script = _read("deploy/config/install-kiosk.sh")
        installed = set()
        for line in script.splitlines():
            if "sudo cp" in line and "/etc/systemd/system/" in line:
                installed.add(line.rsplit("/", 1)[-1].strip().strip('"'))
        enabled = set(re.findall(r"systemctl enable --now (\S+)", script))
        self.assertTrue(enabled)
        self.assertLessEqual(enabled, installed)


class KioskSessionFiles(unittest.TestCase):
    def test_compose_vars_documented_in_env_example(self):
        compose = _read("docker-compose.yml")
        example = _read(".env.example")
        example_keys = set(re.findall(r"^#?\s*([A-Z_][A-Z0-9_]*)=", example, re.M))
        for var in sorted(set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)", compose))):
            self.assertIn(var, example_keys)
    def test_xinitrc_uses_home_not_hardcoded_user(self):
        self.assertNotIn("/home/user/", _read("deploy/config/xinitrc"))

    def test_logrotate_covers_watchdog_jsonl_without_reload(self):
        conf = _read("deploy/config/logrotate.conf")
        self.assertIn("/home/user/kiosk_watchdog.log.jsonl", conf)
        self.assertNotIn("systemctl reload", conf)
        self.assertNotIn("kiosk_watchdog.log.old", conf)

    def test_setup_hdmi_audio_detects_card_dynamically(self):
        script = _read("deploy/config/setup-hdmi-audio.sh")
        self.assertIn("/proc/asound/cards", script)
        self.assertIsNone(re.search(r"^    card 1$", script, re.M))

    def test_backup_kiosk_uses_real_paths_and_volume(self):
        script = _read("deploy/config/backup-kiosk.sh")
        self.assertIn('tubehaus/.env', script)
        self.assertIn('tubehaus_tubehaus-data', script)
        self.assertNotIn('tubehaus_data:', script)
        self.assertIn('tubehaus-cec-tweaks/user-config/preferences.env', script)

    def test_cec_discover_keeps_loop_in_current_shell(self):
        script = _read("deploy/config/cec-discover-keymap.sh")
        # a pipeline `| while ...` runs the loop in a subshell, silently
        # losing SEEN/UNMAPPED updates before the summary prints
        self.assertIn("< <(timeout", script)
        self.assertNotIn("| while IFS= read", script)


class WebFrontendGuards(unittest.TestCase):
    def test_party_poll_ignores_stale_room_responses(self):
        src = _read("web/y/party.js")
        # leaving/rejoining bumps the generation; a long-poll that was in
        # flight for the old room must not apply its response to the new one
        self.assertIn("P.gen++", src)
        self.assertIn("gen !== P.gen", src)
        self.assertIn("if (P.code && gen !== P.gen) poll();", src)

    def test_titletr_memo_is_bounded(self):
        src = _read("web/y/titletr.js")
        self.assertIn("memo.size > 5000", src)
        self.assertIn("memo.delete(k)", src)

    def test_locallib_merge_guards_pos_entries(self):
        src = _read("web/y/locallib.js")
        self.assertIn("Array.isArray(v) && (!d.pos[k]", src)

    def test_tv_imports_everything_it_calls(self):
        src = _read("web/y/tv.js")
        # navigate() is called for the TV-mode auto-channel but was never
        # imported: a ReferenceError in the timer, channel never opened
        self.assertIn("navigate(`/channel/${CHANNEL_ID}`)", src)
        self.assertIn("closePopup, navigate } from \"./core.js\"", src)

    def test_tv_down_in_bar_leaves_the_bar(self):
        src = _read("web/y/tv.js")
        self.assertIn("function leaveBarDown()", src)
        self.assertIn('k === "ArrowDown") { e.preventDefault(); e.stopImmediatePropagation(); leaveBarDown();', src)


class ControlServerModule(unittest.TestCase):
    """deploy/config/control-server.py loaded for real: proxy retries and handler."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "control_server_under_test", os.path.join(ROOT, "deploy/config/control-server.py"))
        cls.cs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.cs)

    class Fake:
        def __init__(self, path="/", headers=None, body=b""):
            import io as _io
            self.path, self.headers = path, headers or {}
            self.rfile = _io.BytesIO(body)
            self.wfile = _io.BytesIO()
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

        def _send_json(self, status, body):
            return ControlServerModule.cs.Handler._send_json(self, status, body)

    def setUp(self):
        self.cs = type(self).cs
        self.saved = (self.cs.TH_ORIGIN, self.cs._th, self.cs.urllib.request.urlopen, self.cs.time.sleep)
        self.addCleanup(lambda: (setattr(self.cs, "TH_ORIGIN", self.saved[0]),
                                 setattr(self.cs, "_th", self.saved[1]),
                                 setattr(self.cs.urllib.request, "urlopen", self.saved[2]),
                                 setattr(self.cs.time, "sleep", self.saved[3])))
        self.cs.TH_ORIGIN = "http://th.example"
        self.sleeps, self.th_calls = [], []
        self.cs.time.sleep = lambda s: self.sleeps.append(s)
        self.cs._th = lambda *a, **k: (self.th_calls.append((a, k)), (200, b'{"profile":"x"}'))[1]

    class Resp:
        def __init__(self, status=200, body=b"ok"):
            self.status, self._body = status, body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def install_urlopen(self, outcomes):
        calls = []
        queue = list(outcomes)

        def fake_urlopen(req, timeout=None):
            calls.append((req, timeout))
            out = queue.pop(0)
            if isinstance(out, Exception):
                raise out
            return type(self).Resp(200, out)
        self.cs.urllib.request.urlopen = fake_urlopen
        return calls

    def http_error(self, code, body=b"err"):
        import io as _io
        import urllib.error as _ue
        return _ue.HTTPError("http://th.example/x", code, "err", {}, _io.BytesIO(body))

    def test_reuse_tcp_server_allows_address_reuse(self):
        self.assertTrue(self.cs.ReuseTCPServer.allow_reuse_address)
        self.assertFalse(self.cs.ReuseTCPServer.shutdown_requested)

    def test_log_message_is_silent(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.cs.Handler.log_message(self.Fake(), "GET /", 200, 1)
        self.assertEqual(buf.getvalue(), "")

    def test_log_formats_the_timestamp_and_message(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.cs.log("hello-dashboard")
        self.assertRegex(buf.getvalue(), r"^\[control-server \d\d:\d\d:\d\d\] hello-dashboard\n$")

    def test_main_serves_health_and_exits_cleanly_on_sigterm(self):
        import signal
        import socket
        import subprocess
        import sys
        import time
        import urllib.request
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        env = dict(os.environ, CONTROL_PORT=str(port))
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "deploy/config/control-server.py")],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            ok = False
            deadline = time.time() + 10
            while time.time() < deadline and proc.poll() is None:
                try:
                    with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=2) as r:
                        ok = r.status == 200 and r.read() == b'{"ok": true}'
                    break
                except Exception:
                    time.sleep(0.1)
            self.assertTrue(ok, "control-server main did not come up on :%d" % port)
            proc.send_signal(signal.SIGTERM)
            out, _ = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0)
            self.assertIn("received signal 15", out)
            self.assertIn("control dashboard stopped", out)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_th_success_first_try(self):
        calls = self.install_urlopen([b'{"ok":1}'])
        self.assertEqual(self.saved[1]("/api/p/yt/hub/profile"), (200, b'{"ok":1}'))
        self.assertEqual(calls[0][0].full_url, "http://th.example/api/p/yt/hub/profile")
        self.assertEqual(calls[0][1], 10)
        self.assertEqual(self.sleeps, [])

    def test_th_retries_a_5xx_once_then_succeeds(self):
        self.install_urlopen([self.http_error(503, b"busy"), b'{"ok":2}'])
        self.assertEqual(self.saved[1]("/x"), (200, b'{"ok":2}'))
        self.assertEqual(len(self.sleeps), 1)
        self.assertGreaterEqual(self.sleeps[0], 0.5)

    def test_th_4xx_is_not_retried(self):
        calls = self.install_urlopen([self.http_error(404, b"nope")])
        self.assertEqual(self.saved[1]("/x"), (404, b"nope"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.sleeps, [])

    def test_th_network_failure_exhausts_retries_into_a_502(self):
        calls = self.install_urlopen([OSError("down"), OSError("down")])
        self.assertEqual(self.saved[1]("/x", retries=2), (502, b'{"error": "TubeHaus unreachable"}'))
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(self.sleeps), 1)

    def test_th_post_sends_json_body(self):
        calls = self.install_urlopen([b"done"])
        self.saved[1]("/api/p/yt/hub/profile", "POST", {"profile": "news"})
        self.assertEqual(calls[0][0].get_method(), "POST")
        self.assertEqual(json.loads(calls[0][0].data), {"profile": "news"})

    def test_get_health_and_unknown(self):
        f = self.Fake("/health")
        self.cs.Handler.do_GET(f)
        self.assertEqual((f.code, f.wfile.getvalue()), (200, b'{"ok": true}'))
        f = self.Fake("/nope")
        self.cs.Handler.do_GET(f)
        self.assertEqual(f.code, 404)

    def test_get_hub_profile_proxies(self):
        f = self.Fake("/hub-profile")
        self.cs.Handler.do_GET(f)
        self.assertEqual((f.code, f.wfile.getvalue()), (200, b'{"profile":"x"}'))
        self.assertEqual(self.th_calls[0][0], ("/api/p/yt/hub/profile",))

    def test_post_hub_profile_validates_and_proxies(self):
        self.cs._th = lambda *a, **k: (self.th_calls.append((a, k)), (201, b"saved"))[1]
        body = json.dumps({"profile": "news"}).encode()
        f = self.Fake("/hub-profile", {"Content-Length": str(len(body))}, body)
        self.cs.Handler.do_POST(f)
        self.assertEqual((f.code, f.wfile.getvalue()), (201, b"saved"))
        self.assertEqual(self.th_calls[0][0], ("/api/p/yt/hub/profile", "POST", {"profile": "news"}))

    def test_post_hub_profile_rejects_missing_or_bad_profile(self):
        for body in (b"not json", b'{"profile": 12}', b"{}"):
            self.th_calls.clear()
            f = self.Fake("/hub-profile", {"Content-Length": str(len(body))}, body)
            self.cs.Handler.do_POST(f)
            self.assertEqual(f.code, 400, body)
            self.assertEqual(self.th_calls, [])
        f = self.Fake("/elsewhere", {"Content-Length": "0"}, b"")
        self.cs.Handler.do_POST(f)
        self.assertEqual(f.code, 404)


if __name__ == "__main__":
    unittest.main()
