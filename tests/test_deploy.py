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


if __name__ == "__main__":
    unittest.main()
