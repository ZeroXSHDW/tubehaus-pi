"""Unit tests for cec_volume.py (no network/hardware needed).

    python3 -m unittest tests/test_cec_volume.py
"""
import importlib.util
import json
import os
import pathlib
import tempfile
import unittest

STATE = tempfile.mkdtemp(prefix="tubehaus-cec-test-")
os.environ["CEC_STATE_FILE"] = os.path.join(STATE, "volume.json")
os.environ["CEC_LOG_FILE"] = os.path.join(STATE, "cec.log")
os.environ["CEC_KEY_MAP"] = ""

spec = importlib.util.spec_from_file_location(
    "cec_volume", pathlib.Path(__file__).resolve().parent.parent / "cec_volume.py")
cv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cv)


class KeyMap(unittest.TestCase):
    def test_do_get_serves_cec_discover(self):
        src = pathlib.Path(__file__).resolve().parent.parent / "cec_volume.py"
        text = src.read_text(encoding="utf-8")
        get_section = text.split("def do_GET", 1)[1].split("def do_POST", 1)[0]
        self.assertIn('path == "/cec/discover"', get_section)
        self.assertIn('"/volume"', get_section)

    def test_default_key_map_has_expected_entries(self):
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x41"], "volume_up")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x42"], "volume_down")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x43"], "mute_toggle")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x46"], "track_next")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x47"], "track_prev")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x44"], "play_pause")
        self.assertEqual(cv.DEFAULT_KEY_MAP["0x36"], "power_off")

    def test_keymap_includes_defaults(self):
        for k, v in cv.DEFAULT_KEY_MAP.items():
            self.assertEqual(cv.KEY_MAP[int(k, 0)], v)

    def test_keymap_keys_are_ints(self):
        for k in cv.KEY_MAP:
            self.assertIsInstance(k, int)


class SettingsLoadSave(unittest.TestCase):
    def setUp(self):
        self.state_file = cv.STATE_FILE
        if os.path.exists(self.state_file):
            os.remove(self.state_file)
        cv.vol = cv.DEFAULT_VOL
        cv.mute = False
        cv.settings = dict(cv.settings)

    def tearDown(self):
        if os.path.exists(self.state_file):
            os.remove(self.state_file)

    def test_load_missing_file_uses_defaults(self):
        cv.load()
        self.assertEqual(cv.vol, cv.DEFAULT_VOL)
        self.assertFalse(cv.mute)

    def test_load_valid_state(self):
        with open(self.state_file, "w") as f:
            json.dump({"vol": 42, "mute": True,
                       "settings": {"channel_rotate_videos": 10},
                       "user_keymap": {"0x41": "volume_up"}}, f)
        cv.load()
        self.assertEqual(cv.vol, 42)
        self.assertTrue(cv.mute)
        self.assertEqual(cv.settings["channel_rotate_videos"], 10)

    def test_load_corrupt_json_uses_defaults(self):
        with open(self.state_file, "w") as f:
            f.write("{not json")
        cv.load()
        self.assertEqual(cv.vol, cv.DEFAULT_VOL)

    def test_save_writes_state(self):
        cv.vol = 70
        cv.mute = True
        cv.save()
        with open(self.state_file) as f:
            d = json.load(f)
        self.assertEqual(d["vol"], 70)
        self.assertTrue(d["mute"])


if __name__ == "__main__":
    unittest.main()
