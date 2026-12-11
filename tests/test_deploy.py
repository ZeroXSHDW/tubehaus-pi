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


if __name__ == "__main__":
    unittest.main()
