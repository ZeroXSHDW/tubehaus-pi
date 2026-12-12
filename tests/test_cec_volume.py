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


class CecStateHelpers(unittest.TestCase):
    def setUp(self):
        self.saved = (cv.vol, cv.mute, cv.action, cv.power_on, cv.now_playing,
                      cv.AUTO_STANDBY_IDLE_SINCE, dict(cv.settings), dict(cv.user_keymap),
                      list(cv.cec_traffic), cv.AUTO_STANDBY_MIN, cv.CEC_NAME, cv.CEC_DEBUG)
        self.addCleanup(self.restore)
        self.env_saved = {k: os.environ.get(k) for k in ("CEC_PREFS_FILE", "CEC_AUTO_STANDBY_MIN", "CEC_NAME")}
        self.addCleanup(self.restore_env)

    def restore_env(self):
        for k, v in self.env_saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def restore(self):
        (cv.vol, cv.mute, cv.action, cv.power_on, cv.now_playing, cv.AUTO_STANDBY_IDLE_SINCE,
         settings, user_keymap, traffic, cv.AUTO_STANDBY_MIN, cv.CEC_NAME, cv.CEC_DEBUG) = self.saved
        cv.settings.clear()
        cv.settings.update(settings)
        cv.user_keymap.clear()
        cv.user_keymap.update(user_keymap)
        cv.cec_traffic[:] = traffic

    def test_now_ts_format_and_debug_gate(self):
        import contextlib
        import io
        import re
        self.assertRegex(cv.now_ts(), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        cv.CEC_DEBUG = False
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cv.debug("hidden")
        self.assertEqual(buf.getvalue(), "")
        cv.CEC_DEBUG = True
        with contextlib.redirect_stdout(buf):
            cv.debug("shown-xyz")
        self.assertIn("shown-xyz", buf.getvalue())

    def test_set_now_playing_set_and_clear(self):
        cv.set_now_playing({"id": "aaaaaaaaaaa", "title": "T"})
        self.assertEqual(cv.now_playing["title"], "T")
        cv.set_now_playing(None)
        self.assertIsNone(cv.now_playing)
        cv.set_now_playing({"id": "x"})
        cv.set_now_playing({})
        self.assertIsNone(cv.now_playing)

    def test_set_action_and_pop_action(self):
        cv.set_action("next")
        self.assertEqual(cv.pop_action(), "next")
        self.assertIsNone(cv.pop_action())          # handed out once, then cleared
        cv.set_action("quality", quality="720")
        self.assertEqual(cv.pop_action(), {"action": "quality", "quality": "720"})

    def test_set_power_coerces_to_bool(self):
        cv.set_power(1)
        self.assertIs(cv.power_on, True)
        cv.set_power("")
        self.assertIs(cv.power_on, False)

    def test_idle_timer_start_reset_get(self):
        cv.reset_idle_timer()
        self.assertIsNone(cv.get_idle_since())
        before = cv.time.time()
        cv.start_idle_timer()
        first = cv.get_idle_since()
        self.assertIsNotNone(first)
        self.assertLessEqual(before, first)
        cv.start_idle_timer()
        self.assertEqual(cv.get_idle_since(), first)   # the first start wins
        cv.reset_idle_timer()
        self.assertIsNone(cv.get_idle_since())

    def write_prefs(self, text):
        fd, path = tempfile.mkstemp(prefix="prefs-", suffix=".env")
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.environ["CEC_PREFS_FILE"] = path
        return path

    def test_load_preferences_env_applies_file_values(self):
        path = self.write_prefs(
            "# a comment\n\nCEC_AUTO_STANDBY_MIN=30\nCEC_NAME='Living Room'\n"
            "CHANNEL_IDS=UCaaa, UCbbb ,, UCccc\nMAX_HEIGHT=\"1080\"\nnoequalsline\nVOL=5\n")
        self.addCleanup(os.remove, path)
        os.environ.pop("CEC_AUTO_STANDBY_MIN", None)
        os.environ.pop("CEC_NAME", None)
        cv.load_preferences_env()
        self.assertEqual(cv.AUTO_STANDBY_MIN, 30)
        self.assertEqual(cv.CEC_NAME, "Living Room")
        self.assertEqual(cv.settings["channel_ids"], ["UCaaa", "UCbbb", "UCccc"])
        self.assertEqual(cv.settings["max_height"], 1080)

    def test_load_preferences_env_environment_wins_for_standby_and_name(self):
        path = self.write_prefs("CEC_AUTO_STANDBY_MIN=30\nCEC_NAME=FromFile\n")
        self.addCleanup(os.remove, path)
        os.environ["CEC_AUTO_STANDBY_MIN"] = "7"
        os.environ["CEC_NAME"] = "FromEnv"
        cv.AUTO_STANDBY_MIN, cv.CEC_NAME = 3, "Preset"
        cv.load_preferences_env()
        self.assertEqual((cv.AUTO_STANDBY_MIN, cv.CEC_NAME), (3, "Preset"))

    def test_load_preferences_env_ignores_bad_numbers_and_missing_file(self):
        path = self.write_prefs("CEC_AUTO_STANDBY_MIN=soon\nMAX_HEIGHT=tall\n")
        self.addCleanup(os.remove, path)
        os.environ.pop("CEC_AUTO_STANDBY_MIN", None)
        cv.AUTO_STANDBY_MIN = 4
        cv.settings["max_height"] = 720
        cv.load_preferences_env()
        self.assertEqual(cv.AUTO_STANDBY_MIN, 4)
        self.assertEqual(cv.settings["max_height"], 720)
        os.environ["CEC_PREFS_FILE"] = "/nonexistent/preferences.env"
        cv.load_preferences_env()                   # missing file: no raise, no change
        self.assertEqual(cv.AUTO_STANDBY_MIN, 4)


class CecVolumeMute(unittest.TestCase):
    def setUp(self):
        self.saved = (cv.vol, cv.mute)
        self.addCleanup(lambda: (setattr(cv, "vol", self.saved[0]), setattr(cv, "mute", self.saved[1]),
                                 setattr(cv, "send_cec_command", self._cmd), setattr(cv, "send_cec_volume", self._volfn),
                                 setattr(cv, "save", self._save)))
        self._cmd, self._volfn, self._save = cv.send_cec_command, cv.send_cec_volume, cv.save
        self.commands, self.volume_calls, self.saves = [], [], []
        cv.send_cec_command = lambda cmd: self.commands.append(cmd)
        cv.send_cec_volume = lambda old, new: self.volume_calls.append((old, new))
        cv.save = lambda: self.saves.append(1)

    def test_set_vol_steps_the_tv_volume(self):
        cv.vol, cv.mute = 40, False
        cv.set_vol(50)
        self.assertEqual((cv.vol, cv.mute), (50, False))
        self.assertEqual(self.volume_calls, [(40, 50)])
        self.assertEqual(self.commands, [])

    def test_set_vol_from_muted_sends_absolute_volume(self):
        cv.vol, cv.mute = 0, True
        cv.set_vol(30)
        self.assertEqual((cv.vol, cv.mute), (30, False))
        self.assertEqual(self.commands, ["tx 50:4B:1e"])
        self.assertEqual(self.volume_calls, [])

    def test_set_vol_clamps_and_zero_means_muted(self):
        cv.vol, cv.mute = 40, False
        cv.set_vol(150)
        self.assertEqual(cv.vol, 100)
        cv.set_vol(-5)
        self.assertEqual((cv.vol, cv.mute), (0, True))
        self.assertEqual(self.volume_calls, [(40, 100), (100, 0)])

    def test_set_vol_unchanged_sends_nothing(self):
        cv.vol, cv.mute = 40, False
        cv.set_vol(40)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.volume_calls, [])
        self.assertEqual(len(self.saves), 1)

    def test_set_mute_and_toggle_send_absolute_zero_and_restore(self):
        cv.vol, cv.mute = 30, False
        cv.set_mute(True)
        self.assertTrue(cv.mute)
        cv.set_mute(True)                            # already muted: no second command
        cv.set_mute(False)
        self.assertFalse(cv.mute)
        cv.toggle_mute()
        self.assertTrue(cv.mute)
        cv.toggle_mute()
        self.assertFalse(cv.mute)
        self.assertEqual(self.commands, ["tx 50:4B:00", "tx 50:4B:1e", "tx 50:4B:00", "tx 50:4B:1e"])

    def test_unmute_at_zero_volume_restores_the_default(self):
        cv.vol, cv.mute = 0, True
        cv.set_mute(False)
        self.assertEqual(self.commands, ["tx 50:4B:%02x" % cv.DEFAULT_VOL])


class CecSendCommands(unittest.TestCase):
    class FakeProc:
        instances = []
        script = []

        def __init__(self, cmd, **kw):
            self.cmd, self.kw = cmd, kw
            self.inputs = []
            self.killed = False
            type(self).instances.append(self)

        def communicate(self, data=None, timeout=None):
            self.inputs.append(data)
            out = type(self).script.pop(0)
            if isinstance(out, Exception):
                raise out
            return (out, "")

        def kill(self):
            self.killed = True

    def setUp(self):
        self.saved = (cv.subprocess.Popen, cv.time.sleep, cv.threading.Thread,
                      cv.send_cec_command, cv.HANDLE_POWER)
        self.addCleanup(self.restore)
        type(self).FakeProc.instances = []
        type(self).FakeProc.script = []
        self.sleeps, self.threads, self.popen_error = [], [], None

        def fake_popen(cmd, **kw):
            if self.popen_error is not None:
                raise self.popen_error
            return type(self).FakeProc(cmd, **kw)
        cv.subprocess.Popen = fake_popen
        cv.time.sleep = lambda s: self.sleeps.append(s)

        class FakeThread:
            def __init__(self, target=None, daemon=None):
                self.target = target
                self.daemon = daemon
                self.started = False

            def start(self):
                self.started = True
        outer = self

        def fake_thread(target=None, daemon=None):
            t = FakeThread(target=target, daemon=daemon)
            outer.threads.append(t)
            return t
        cv.threading.Thread = fake_thread
        self.log_size = os.path.getsize(cv.LOG_FILE) if cv.LOG_FILE and os.path.exists(cv.LOG_FILE) else 0

    def restore(self):
        cv.subprocess.Popen, cv.time.sleep, cv.threading.Thread, cv.send_cec_command, cv.HANDLE_POWER = self.saved

    def log_tail(self):
        if not (cv.LOG_FILE and os.path.exists(cv.LOG_FILE)):
            return ""
        with open(cv.LOG_FILE) as f:
            f.seek(self.log_size)
            return f.read()

    def test_send_cec_command_success_first_try(self):
        type(self).FakeProc.script = [""]
        cv.send_cec_command("tx 50:44:41")
        procs = type(self).FakeProc.instances
        self.assertEqual(len(procs), 1)
        self.assertEqual(procs[0].cmd[0], "cec-client")
        self.assertEqual(procs[0].inputs, ["tx 50:44:41\n"])
        self.assertIn("CEC_ADAPTER", procs[0].kw["env"])
        self.assertEqual(self.sleeps, [])

    def test_send_cec_command_retries_with_backoff_then_succeeds(self):
        type(self).FakeProc.script = [OSError("busy"), OSError("busy"), ""]
        cv.send_cec_command("tx 50:44:41")
        procs = type(self).FakeProc.instances
        self.assertEqual(len(procs), 3)
        self.assertEqual([p.killed for p in procs], [True, True, False])
        self.assertEqual(self.sleeps, [0.2, 0.4])
        self.assertNotIn("failed after", self.log_tail())

    def test_send_cec_command_logs_after_exhausting_retries(self):
        type(self).FakeProc.script = [OSError("timed out")] * 3
        cv.send_cec_command("tx 50:44:41")
        self.assertEqual(len(type(self).FakeProc.instances), 3)
        self.assertEqual(self.sleeps, [0.2, 0.4])
        self.assertIn("send_cec_command failed after 3 retries", self.log_tail())

    def test_send_cec_command_spawn_failure_retries_and_gives_up_quietly(self):
        self.popen_error = OSError("no cec-client")
        cv.send_cec_command("tx 50:44:41")
        self.assertEqual(type(self).FakeProc.instances, [])
        self.assertEqual(self.sleeps, [0.2, 0.4])

    def test_send_cec_volume_ignores_tiny_changes(self):
        cv.send_cec_volume(50, 53)
        self.assertEqual(self.threads, [])

    def test_send_cec_volume_large_jump_sends_absolute(self):
        commands = []
        cv.send_cec_command = lambda cmd: commands.append(cmd)
        cv.send_cec_volume(10, 80)
        self.assertEqual(len(self.threads), 1)
        self.threads[0].target()
        self.assertEqual(commands, ["tx 50:4B:50"])
        cv.send_cec_volume(0, 150)
        self.threads[1].target()
        self.assertEqual(commands[-1], "tx 50:4B:64")      # clamped to 100

    def test_send_cec_volume_small_change_steps_and_releases(self):
        commands = []
        cv.send_cec_command = lambda cmd: commands.append(cmd)
        cv.send_cec_volume(50, 60)
        self.threads[0].target()
        self.assertEqual(commands, ["tx 50:44:41", "tx 50:44:41", "tx 50:44:45"])
        self.assertEqual(self.sleeps, [0.1, 0.1])
        commands.clear()
        self.sleeps.clear()
        cv.send_cec_volume(60, 50)
        self.threads[1].target()
        self.assertEqual(commands, ["tx 50:44:42", "tx 50:44:42", "tx 50:44:45"])

    def test_handle_power_off_gated_and_sends_standby(self):
        cv.HANDLE_POWER = False
        cv.handle_power_off()
        self.assertEqual(type(self).FakeProc.instances, [])
        cv.HANDLE_POWER = True
        type(self).FakeProc.script = [""]
        cv.handle_power_off()
        procs = type(self).FakeProc.instances
        self.assertEqual(procs[0].inputs, ["standby 0\n"])
        self.assertEqual(procs[0].cmd[:3], ["cec-client", "-s", "-o"])
        type(self).FakeProc.script = [OSError("timeout")]
        cv.handle_power_off()
        self.assertTrue(type(self).FakeProc.instances[-1].killed)
        self.popen_error = OSError("no cec-client")
        cv.handle_power_off()                       # swallowed, logged

    def test_switch_input_to_pi_sends_image_view_on_from_the_pi(self):
        type(self).FakeProc.script = [""]
        cv.switch_input_to_pi()
        procs = type(self).FakeProc.instances
        self.assertEqual(procs[0].inputs, ["image view on\n"])
        self.assertIn("4", procs[0].cmd)
        self.popen_error = OSError("no cec-client")
        cv.switch_input_to_pi()                     # swallowed, logged

    def test_warp_status(self):
        type(self).FakeProc.script = ["Status: Connected\n"]
        self.assertEqual(cv.warp_status(), "on")
        type(self).FakeProc.script = ["Status: Disconnected\n"]
        self.assertEqual(cv.warp_status(), "off")
        type(self).FakeProc.script = [""]
        self.assertEqual(cv.warp_status(), "off")
        self.popen_error = FileNotFoundError("warp-cli not installed")
        self.assertEqual(cv.warp_status(), "off")

    def test_list_devices_parses_cec_client_output(self):
        type(self).FakeProc.script = [
            "cec-client version 6.0\nCopyright (C) 2024\n"
            "  0.0.0.0  TV:  Toshiba\n  4.1.0.0  Playback device:  TubeHaus\ngarbage line\n"]
        self.assertEqual(cv.list_devices(), [{"type": "TV", "name": "Toshiba"},
                                             {"type": "Playback device", "name": "TubeHaus"}])
        self.assertEqual(type(self).FakeProc.instances[0].inputs, ["devices\n"])
        type(self).FakeProc.script = [""]
        self.assertEqual(cv.list_devices(), [{"type": "unknown", "name": "No CEC devices found"}])
        type(self).FakeProc.script = [OSError("timeout")]
        self.assertEqual(cv.list_devices()[0]["type"], "unknown")
        self.assertTrue(type(self).FakeProc.instances[-1].killed)
        self.popen_error = OSError("no cec-client")
        self.assertEqual(cv.list_devices(), [{"type": "error", "name": "cec-client not available"}])

    def test_cec_client_cmd(self):
        self.assertEqual(cv.cec_client_cmd(), ["cec-client", "-t", "p", "-o", cv.CEC_NAME])


class CecParseTraffic(unittest.TestCase):
    def setUp(self):
        self.saved = (cv.vol, cv.mute, cv.action, cv.power_on, cv.AUTO_STANDBY_IDLE_SINCE,
                      dict(cv.user_keymap), list(cv.cec_traffic), cv.HANDLE_POWER,
                      cv.set_vol, cv.toggle_mute, cv.set_action, cv.switch_input_to_pi, cv.handle_power_off)
        self.addCleanup(self.restore)
        self.vol_calls, self.toggles, self.actions, self.switches, self.power_offs = [], [], [], [], []
        cv.set_vol = lambda v: self.vol_calls.append(v)
        cv.toggle_mute = lambda: self.toggles.append(1)
        cv.set_action = lambda a, quality=None: self.actions.append(a)
        cv.switch_input_to_pi = lambda: self.switches.append(1)
        cv.handle_power_off = lambda: self.power_offs.append(1)
        cv.cec_traffic = []
        cv.user_keymap = {}
        cv.AUTO_STANDBY_IDLE_SINCE = 12345.0
        cv.power_on = True

    def restore(self):
        (cv.vol, cv.mute, cv.action, cv.power_on, cv.AUTO_STANDBY_IDLE_SINCE, user_keymap, traffic,
         cv.HANDLE_POWER, cv.set_vol, cv.toggle_mute, cv.set_action, cv.switch_input_to_pi, cv.handle_power_off) = self.saved
        cv.user_keymap.clear()
        cv.user_keymap.update(user_keymap)
        cv.cec_traffic[:] = traffic

    def frame(self, payload):
        cv.parse_traffic("TRAFFIC: [ 5 4 ] >> " + payload)

    def test_non_frame_lines_are_only_buffered(self):
        cv.parse_traffic("just chatter")
        self.assertEqual(cv.cec_traffic, ["just chatter"])
        self.assertEqual(cv.AUTO_STANDBY_IDLE_SINCE, 12345.0)   # not activity yet

    def test_wrong_destination_and_bad_hex_are_ignored(self):
        self.frame("01:44:41")                       # addressed to the TV, not the audio system
        self.frame("05:ZZ:41")
        self.assertEqual(self.vol_calls, [])
        self.assertEqual(cv.AUTO_STANDBY_IDLE_SINCE, 12345.0)

    def test_image_view_on_powers_and_switches(self):
        self.frame("05:90")
        self.assertTrue(cv.power_on)
        self.assertEqual(self.switches, [1])
        self.assertIsNone(cv.AUTO_STANDBY_IDLE_SINCE)

    def test_standby_frame_powers_off(self):
        self.frame("05:36")
        self.assertFalse(cv.power_on)

    def test_volume_and_mute_keys(self):
        self.frame("05:44:41")
        self.frame("05:44:42")
        self.frame("05:44:43")
        self.assertEqual(self.vol_calls, [cv.vol + cv.STEP, cv.vol - cv.STEP])
        self.assertEqual(self.toggles, [1])

    def test_track_and_navigation_keys(self):
        self.frame("05:44:46")
        self.frame("05:44:47")
        self.frame("05:44:44")
        self.frame("05:44:00")
        self.assertEqual(self.actions, ["next", "prev", "play_pause", "select"])

    def test_user_keymap_overrides_the_default(self):
        cv.user_keymap = {0x41: "track_next"}
        self.frame("05:44:41")
        self.assertEqual(self.actions, ["next"])
        self.assertEqual(self.vol_calls, [])

    def test_unmapped_and_unknown_opcodes_do_nothing_but_count_as_activity(self):
        self.frame("05:44:7F")
        self.assertEqual(self.actions, [])
        self.assertIsNone(cv.AUTO_STANDBY_IDLE_SINCE)
        cv.AUTO_STANDBY_IDLE_SINCE = 999.0
        self.frame("05:82:00")
        self.assertEqual(self.vol_calls, [])
        self.assertIsNone(cv.AUTO_STANDBY_IDLE_SINCE)

    def test_power_off_key_needs_handle_power(self):
        cv.HANDLE_POWER = False
        self.frame("05:44:36")
        self.assertTrue(cv.power_on)
        self.assertEqual(self.power_offs, [])
        cv.HANDLE_POWER = True
        self.frame("05:44:36")
        self.assertFalse(cv.power_on)
        self.assertEqual(self.power_offs, [1])

    def test_traffic_buffer_is_capped_at_100(self):
        cv.cec_traffic = ["x%d" % i for i in range(100)]
        cv.parse_traffic("newest")
        self.assertEqual(len(cv.cec_traffic), 100)
        self.assertEqual(cv.cec_traffic[0], "x1")
        self.assertEqual(cv.cec_traffic[-1], "newest")


class CecAutoStandby(unittest.TestCase):
    class FakeStop:
        def __init__(self, waits):
            self.waits = list(waits)

        def wait(self, timeout=None):
            return self.waits.pop(0)

        def is_set(self):
            return False

    def setUp(self):
        self.saved = (cv.stop, dict(cv.settings), cv.AUTO_STANDBY_IDLE_SINCE, cv.power_on, cv.AUTO_STANDBY_MIN, cv.handle_power_off)
        self.addCleanup(self.restore)
        self.power_offs = []
        cv.handle_power_off = lambda: self.power_offs.append(1)
        cv.power_on = True

    def restore(self):
        cv.stop, settings, cv.AUTO_STANDBY_IDLE_SINCE, cv.power_on, cv.AUTO_STANDBY_MIN, cv.handle_power_off = self.saved
        cv.settings.clear()
        cv.settings.update(settings)

    def test_standby_after_the_idle_threshold(self):
        cv.settings["auto_standby_minutes"] = 1
        cv.AUTO_STANDBY_IDLE_SINCE = cv.time.time() - 61
        cv.stop = self.FakeStop([False, True])
        cv.auto_standby_watchdog()
        self.assertEqual(self.power_offs, [1])
        self.assertFalse(cv.power_on)
        self.assertIsNone(cv.AUTO_STANDBY_IDLE_SINCE)   # reset, so it fires once

    def test_disabled_and_not_yet_idle_do_not_fire(self):
        cv.settings["auto_standby_minutes"] = 0
        cv.AUTO_STANDBY_MIN = 0
        cv.AUTO_STANDBY_IDLE_SINCE = cv.time.time() - 61
        cv.stop = self.FakeStop([False, False, True])
        cv.auto_standby_watchdog()
        self.assertEqual(self.power_offs, [])
        self.assertTrue(cv.power_on)
        cv.settings["auto_standby_minutes"] = 0
        cv.AUTO_STANDBY_MIN = 2
        cv.AUTO_STANDBY_IDLE_SINCE = cv.time.time() - 30     # env fallback, threshold not reached
        cv.stop = self.FakeStop([False, True])
        cv.auto_standby_watchdog()
        self.assertEqual(self.power_offs, [])

    def test_no_idle_timestamp_means_no_standby(self):
        cv.settings["auto_standby_minutes"] = 1
        cv.AUTO_STANDBY_IDLE_SINCE = None
        cv.stop = self.FakeStop([False, True])
        cv.auto_standby_watchdog()
        self.assertEqual(self.power_offs, [])


class CecHandlerOptions(unittest.TestCase):
    class Fake:
        def __init__(self, headers=None, body=b""):
            import io as _io
            self.headers = headers or {}
            self.rfile = _io.BytesIO(body)
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

        def _cors(self):
            return cv.Handler._cors(self)

    def test_do_options_answers_cors(self):
        f = self.Fake()
        cv.Handler.do_OPTIONS(f)
        self.assertEqual(f.code, 204)
        self.assertEqual(f.hdrs["Access-Control-Allow-Origin"], "*")
        self.assertEqual(f.hdrs["Access-Control-Allow-Methods"], "GET,POST,OPTIONS")
        self.assertEqual(f.hdrs["Access-Control-Allow-Headers"], "*")

    def test_read_body(self):
        self.assertEqual(cv.Handler._read_body(self.Fake({"Content-Length": "5"}, b"hello")), b"hello")
        self.assertEqual(cv.Handler._read_body(self.Fake({"Content-Length": "0"}, b"hello")), b"")
        self.assertEqual(cv.Handler._read_body(self.Fake({}, b"hello")), b"")

    def test_log_message_is_silent(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cv.Handler.log_message(self.Fake(), "GET /volume", 200, 1)
        self.assertEqual(buf.getvalue(), "")


class CecListen(unittest.TestCase):
    class FakeStop:
        def __init__(self, waits):
            self.waits = list(waits)
            self.wait_calls = []

        def wait(self, timeout=None):
            self.wait_calls.append(timeout)
            return self.waits.pop(0) if self.waits else True

        def is_set(self):
            return False

    class FakeStdout:
        def __init__(self, lines):
            self._it = iter(lines)
            self.closed = False

        def __iter__(self):
            return self._it

        def close(self):
            self.closed = True

    class FakeProc:
        def __init__(self, cmd, stdout, **kw):
            self.cmd, self.stdout, self.kw = cmd, stdout, kw
            self.terminated = self.waited = self.killed = False

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            self.waited = True
            return 0

        def kill(self):
            self.killed = True

    def setUp(self):
        self.saved = (cv.stop, cv.subprocess.Popen, cv.parse_traffic, cv.log,
                      cv.time.time, cv.random.uniform, cv.os.path.exists, os.environ.get("CEC_ADAPTER"))
        self.addCleanup(self.restore)
        self.logs, self.parse_calls, self.popen_calls = [], [], []
        self.scripts = []
        cv.log = lambda msg: self.logs.append(msg)
        cv.parse_traffic = lambda line: self.parse_calls.append(line)
        cv.random.uniform = lambda a, b: 0.0

        def fake_popen(cmd, **kw):
            self.popen_calls.append((cmd, kw))
            item = self.scripts.pop(0)
            if isinstance(item, Exception):
                raise item
            kw.pop("stdout", None)
            return type(self).FakeProc(cmd, stdout=item, **kw)
        cv.subprocess.Popen = fake_popen

    def restore(self):
        (cv.stop, cv.subprocess.Popen, cv.parse_traffic, cv.log,
         cv.time.time, cv.random.uniform, cv.os.path.exists, adapter) = self.saved
        if adapter is None:
            os.environ.pop("CEC_ADAPTER", None)
        else:
            os.environ["CEC_ADAPTER"] = adapter

    def test_no_hardware_waits_30s_between_rescans_and_stops(self):
        os.environ["CEC_ADAPTER"] = "/nonexistent/cec0"
        cv.os.path.exists = lambda p: False
        cv.stop = self.FakeStop([True])
        cv.listen()
        self.assertEqual(cv.stop.wait_calls, [30.0])
        self.assertEqual(self.popen_calls, [])
        self.assertTrue(any("HTTP-only mode" in m for m in self.logs))

    def test_adapter_appearing_resumes_and_quick_exit_backs_off(self):
        os.environ["CEC_ADAPTER"] = "/nonexistent/cec0"
        calls = []

        def exists(p):
            calls.append(p)
            return len(calls) > 5          # absent at startup, present on the first rescan
        cv.os.path.exists = exists
        self.scripts = [self.FakeStdout([])]
        cv.stop = self.FakeStop([False, True])
        cv.listen()
        self.assertTrue(any("adapter appeared" in m for m in self.logs))
        self.assertEqual(cv.stop.wait_calls, [30.0, 1.0])     # rescan wait, then crash backoff
        self.assertEqual(len(self.popen_calls), 1)
        self.assertEqual(self.popen_calls[0][0], cv.cec_client_cmd())
        self.assertEqual(self.parse_calls, [])

    def test_healthy_run_resets_the_backoff(self):
        cv.os.path.exists = lambda p: True
        times = iter([1000.0, 1015.0, 2000.0, 2001.0])
        cv.time.time = lambda: next(times, 2001.0)
        self.scripts = [self.FakeStdout(["TRAFFIC: x >> 05:44:41\n", "noise\n"]), self.FakeStdout([])]
        cv.stop = self.FakeStop([True])
        cv.listen()
        self.assertEqual(self.parse_calls, ["TRAFFIC: x >> 05:44:41\n"])   # noise lines are not parsed
        self.assertTrue(any("exited cleanly" in m for m in self.logs))
        self.assertEqual(cv.stop.wait_calls, [1.0])          # backoff was reset to 1s by the healthy run

    def test_missing_binary_backs_off_to_hardware_unavailable(self):
        cv.os.path.exists = lambda p: True
        self.scripts = [FileNotFoundError("no cec-client")] * 10
        cv.stop = self.FakeStop([False] * 10 + [True])
        cv.listen()
        self.assertEqual(len(self.popen_calls), 10)
        self.assertEqual(cv.stop.wait_calls[:4], [1.0, 2.0, 4.0, 8.0])
        self.assertEqual(cv.stop.wait_calls[9], 30.0)        # capped backoff
        self.assertEqual(cv.stop.wait_calls[10], 30.0)       # the hardware-unavailable rescan cadence
        self.assertTrue(any("hardware unavailable after 10" in m for m in self.logs))


class CecServe(unittest.TestCase):
    def setUp(self):
        self.saved = (cv.PORT, cv.CEC_BIND_ADDR, cv.stop, cv.time.sleep)
        self.addCleanup(self.restore)

    def restore(self):
        cv.PORT, cv.CEC_BIND_ADDR, cv.stop, cv.time.sleep = self.saved

    def free_port(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        return port

    def test_busy_port_retries_nine_times_then_raises(self):
        import socket
        holder = socket.socket()
        holder.bind(("127.0.0.1", 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        cv.PORT = holder.getsockname()[1]
        cv.CEC_BIND_ADDR = "127.0.0.1"
        sleeps = []
        cv.time.sleep = lambda s: sleeps.append(s)
        with self.assertRaises(OSError) as cm:
            cv.serve()
        self.assertEqual(cm.exception.errno, 98)
        self.assertEqual(sleeps, [0.5] * 9)

    def test_serve_answers_health_and_stops_on_the_stop_event(self):
        import _thread
        import socket
        import threading
        import urllib.request
        cv.PORT = self.free_port()
        cv.CEC_BIND_ADDR = "127.0.0.1"
        cv.stop = threading.Event()
        done = threading.Event()

        def run():
            try:
                cv.serve()
            finally:
                done.set()
        _thread.start_new_thread(run, ())
        body = None
        for _ in range(100):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/health" % cv.PORT, timeout=2) as r:
                    body = r.read()
                break
            except Exception:
                if done.is_set():
                    break
                cv.time.sleep(0.05)
        self.assertIsNotNone(body, "serve() never answered /health")
        self.assertIn(b'"ok": true', body)
        cv.stop.set()
        try:
            socket.create_connection(("127.0.0.1", cv.PORT), timeout=2).close()   # wake handle_request
        except OSError:
            pass
        self.assertTrue(done.wait(5), "serve() did not stop")


class CecHandlerRoutes(unittest.TestCase):
    class Fake:
        def __init__(self, path, body=b""):
            import io as _io
            self.path = path
            self.headers = {"Content-Length": str(len(body))}
            self.rfile = _io.BytesIO(body)
            self.wfile = _io.BytesIO()
            self.code, self.hdrs = None, {}

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.hdrs[k] = v

        def end_headers(self):
            pass

        def _cors(self):
            return cv.Handler._cors(self)

        def _read_body(self):
            return cv.Handler._read_body(self)

        def json_body(self):
            return json.loads(self.wfile.getvalue())

    class FakeStop:
        def __init__(self):
            self.set_calls = 0

        def set(self):
            self.set_calls += 1

        def is_set(self):
            return False

    def setUp(self):
        self.saved = (cv.vol, cv.mute, cv.action, cv.power_on, cv.now_playing,
                      cv.AUTO_STANDBY_IDLE_SINCE, dict(cv.settings), dict(cv.user_keymap),
                      list(cv.cec_traffic), cv.HANDLE_POWER, cv.send_cec_command,
                      cv.send_cec_volume, cv.save, cv.stop, cv.handle_power_off, cv.warp_status)
        self.addCleanup(self.restore)
        self.commands, self.volume_calls, self.saves, self.power_offs = [], [], [], []
        cv.send_cec_command = lambda cmd: self.commands.append(cmd)
        cv.send_cec_volume = lambda old, new: self.volume_calls.append((old, new))
        cv.save = lambda: self.saves.append(1)
        cv.handle_power_off = lambda: self.power_offs.append(1)
        cv.warp_status = lambda: "off"
        cv.vol, cv.mute, cv.action, cv.power_on = 40, False, None, True
        cv.now_playing = None
        cv.user_keymap = {}

    def restore(self):
        (cv.vol, cv.mute, cv.action, cv.power_on, cv.now_playing, cv.AUTO_STANDBY_IDLE_SINCE,
         settings, user_keymap, traffic, cv.HANDLE_POWER, cv.send_cec_command, cv.send_cec_volume,
         cv.save, cv.stop, cv.handle_power_off, cv.warp_status) = self.saved
        cv.settings.clear()
        cv.settings.update(settings)
        cv.user_keymap.clear()
        cv.user_keymap.update(user_keymap)
        cv.cec_traffic[:] = traffic

    def get(self, path):
        f = self.Fake(path)
        cv.Handler.do_GET(f)
        return f

    def post(self, path, obj=None, raw=None):
        body = raw if raw is not None else json.dumps(obj or {}).encode()
        f = self.Fake(path, body)
        cv.Handler.do_POST(f)
        return f

    def test_volume_peeks_but_action_pop_clears(self):
        cv.action = "next"
        f = self.get("/volume")
        self.assertEqual(f.json_body()["action"], "next")
        self.assertEqual(cv.action, "next")               # /volume does not consume
        f = self.get("/action/pop")
        self.assertEqual(f.json_body()["action"], "next")
        self.assertIsNone(cv.action)                      # /action/pop hands it out once
        cv.set_action("quality", quality="720")
        f = self.get("/action/pop")
        self.assertEqual(f.json_body()["action"], "quality")
        self.assertEqual(f.json_body()["quality"], "720")

    def test_health_status_settings_now_playing_and_discover(self):
        cv.vol = 42
        f = self.get("/health")
        self.assertEqual(f.json_body(), {"ok": True, "vol": 42, "mute": False, "action": None,
                                         "power_on": True, "warp": "off"})
        cv.set_now_playing({"id": "aaaaaaaaaaa"})
        f = self.get("/now-playing")
        self.assertEqual(f.json_body()["now_playing"]["id"], "aaaaaaaaaaa")
        f = self.get("/status")
        self.assertEqual(f.json_body()["settings"]["max_height"], cv.settings["max_height"])
        f = self.get("/settings")
        self.assertTrue(f.json_body()["ok"])
        cv.cec_traffic.append("TRAFFIC: [0] >> 05:44:41")
        f = self.get("/cec/discover")
        body = f.json_body()
        self.assertEqual(body["traffic"], ["TRAFFIC: [0] >> 05:44:41"])
        self.assertEqual(body["key_map"]["0x41"], "volume_up")

    def test_unknown_get_and_post_are_404(self):
        self.assertEqual(self.get("/nope").code, 404)
        self.assertEqual(self.post("/nope", {}).code, 404)

    def test_volume_set_steps_and_clamps(self):
        f = self.post("/volume/set", {"vol": 50})
        self.assertEqual(f.json_body(), {"vol": 50, "mute": False})
        self.assertEqual(self.volume_calls, [(40, 50)])
        f = self.post("/volume/set", {"vol": 150})
        self.assertEqual(f.json_body()["vol"], 100)
        self.assertEqual(self.volume_calls[-1], (50, 100))

    def test_volume_set_zero_mutes_and_unmute_at_zero_restores(self):
        f = self.post("/volume/set", {"vol": 0})
        self.assertEqual(f.json_body(), {"vol": 0, "mute": True})
        self.assertEqual(self.commands, ["tx 50:4B:00"])
        self.commands.clear()
        f = self.post("/volume/set", {"mute": False})
        self.assertEqual(f.json_body(), {"vol": cv.DEFAULT_VOL, "mute": False})
        self.assertEqual(self.commands, ["tx 50:4B:%02x" % cv.DEFAULT_VOL])

    def test_volume_set_mute_only_changes_state(self):
        f = self.post("/volume/set", {"mute": True})
        self.assertEqual(f.json_body(), {"vol": 40, "mute": True})
        f = self.post("/volume/set", {"mute": False})
        self.assertEqual(f.json_body(), {"vol": 40, "mute": False})

    def test_volume_set_invalid_vol_is_a_400_not_a_500(self):
        f = self.post("/volume/set", {"vol": "loud"})
        self.assertEqual(f.code, 400)
        self.assertEqual(f.json_body(), {"error": "invalid vol"})
        self.assertEqual(cv.vol, 40)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.volume_calls, [])

    def test_settings_post_copies_only_known_keys(self):
        f = self.post("/settings", {"max_height": 1080, "bogus_key": 1})
        self.assertEqual(cv.settings["max_height"], 1080)
        self.assertNotIn("bogus_key", cv.settings)
        self.assertEqual(f.json_body()["settings"]["max_height"], 1080)
        self.assertEqual(len(self.saves), 1)

    def test_track_and_action_routes(self):
        self.assertEqual(self.post("/track/next", {}).code, 204)
        self.assertEqual(cv.pop_action(), "next")
        self.assertEqual(self.post("/action/play_pause", {}).code, 204)
        self.assertEqual(cv.pop_action(), "play_pause")
        self.assertEqual(self.post("/action/up", {}).code, 204)
        self.assertEqual(cv.pop_action(), "up")
        self.assertEqual(self.post("/action/bogus", {}).code, 404)
        self.assertIsNone(cv.action)
        self.assertEqual(self.post("/action/quality", {"quality": "720"}).code, 204)
        self.assertEqual(cv.pop_action(), {"action": "quality", "quality": "720"})
        self.assertEqual(self.post("/action/quality", {}).code, 400)
        self.assertEqual(self.post("/action/prefer60fps", {"enabled": False}).code, 204)
        self.assertEqual(cv.pop_action(), {"action": "prefer60fps", "quality": False})
        self.assertEqual(self.post("/action/prefer60fps", {}).code, 400)

    def test_power_off_channel_switch_and_misc_actions(self):
        self.assertEqual(self.post("/power/off", {}).code, 204)
        self.assertFalse(cv.power_on)
        self.assertEqual(self.power_offs, [1])
        self.assertEqual(self.post("/channel/switch", {"channel_id": "UCx"}).code, 204)
        self.assertEqual(cv.settings["pending_channel"], "UCx")
        self.assertEqual(self.post("/channel/switch", {}).code, 400)
        self.assertEqual(self.post("/action/refresh_queue", {}).code, 204)
        self.assertTrue(cv.settings["refresh_queue"])
        stop = self.FakeStop()
        cv.stop = stop
        self.assertEqual(self.post("/action/restart_cec_bridge", {}).code, 204)
        self.assertEqual(stop.set_calls, 1)

    def test_now_playing_post_sets_and_clears(self):
        f = self.post("/now-playing", {"id": "aaaaaaaaaaa", "title": "T"})
        self.assertEqual(f.json_body()["now_playing"]["id"], "aaaaaaaaaaa")
        f = self.post("/now-playing", raw=b"[1, 2]")       # non-dict body clears it
        self.assertIsNone(f.json_body()["now_playing"])
        self.assertIsNone(cv.now_playing)

    def test_keymap_set_get_round_trip(self):
        cv.user_keymap = {0x42: "volume_down"}
        f = self.post("/cec/keymap/set", {"0x41": "track_next", "0x42": "", "bad-key": "volume_up", "0x43": "explode"})
        body = f.json_body()
        self.assertEqual(body["keymap"], {"0x41": "track_next"})   # empty removes, bad keys/actions ignored
        self.assertEqual(cv.user_keymap, {0x41: "track_next"})
        f = self.post("/cec/keymap/get", {})
        keymap = f.json_body()["keymap"]
        self.assertEqual(keymap["0x41"], "track_next")             # user mapping wins
        self.assertEqual(keymap["0x42"], "volume_down")            # defaults still present


class CecDoctor(unittest.TestCase):
    def setUp(self):
        import builtins
        import glob as _glob
        self.builtins = builtins
        self.saved = (cv.os.path.exists, cv.os.access, cv.subprocess.run, _glob.glob,
                      builtins.open, cv.STATE_FILE, os.environ.get("CEC_ADAPTER"))
        self.addCleanup(self.restore)
        self.existing, self.accessible, self.cards = set(), set(), []
        self.temp_text = "50000"
        self.which_ok = True
        os.environ["CEC_ADAPTER"] = "/dev/cec0"
        cv.os.path.exists = lambda p: p in self.existing
        cv.os.access = lambda p, mode: p in self.accessible

        def fake_run(cmd, **kw):
            if not self.which_ok:
                raise FileNotFoundError("which")

            class R:
                returncode = 0
                stdout = "/usr/bin/cec-client\n"
            return R()
        cv.subprocess.run = fake_run
        _glob.glob = lambda pattern: list(self.cards)
        outer = self

        def fake_open(path, *a, **k):
            if path == "/sys/class/thermal/thermal_zone0/temp":
                if outer.temp_text is None:
                    raise FileNotFoundError(path)
                import io as _io
                return _io.StringIO(outer.temp_text)
            if isinstance(path, str) and path.startswith("/proc/asound/"):
                import io as _io
                if path.endswith("/id"):
                    return _io.StringIO("vc4-hdmi")
                if path.endswith("/pcm0p/sub0/status"):
                    return _io.StringIO("state: RUNNING\n")
            return outer.saved[4](path, *a, **k)
        builtins.open = fake_open

    def restore(self):
        import builtins
        import glob as _glob
        (cv.os.path.exists, cv.os.access, cv.subprocess.run, _glob.glob,
         builtins.open, cv.STATE_FILE, adapter) = self.saved
        if adapter is None:
            os.environ.pop("CEC_ADAPTER", None)
        else:
            os.environ["CEC_ADAPTER"] = adapter

    def set_state_file(self, content):
        fd, path = tempfile.mkstemp(prefix="cec-doctor-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            f.write(content)
        cv.STATE_FILE = path
        self.addCleanup(os.remove, path)

    def run_doctor(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cv.doctor()
        return rc, buf.getvalue()

    def test_all_checks_pass(self):
        self.existing = self.accessible = {"/dev/cec0"}
        self.cards = ["/proc/asound/card0"]
        self.set_state_file('{"vol": 33, "mute": false}')
        rc, out = self.run_doctor()
        self.assertEqual(rc, 0, out)
        self.assertIn("cec-client installed", out)
        self.assertIn("vc4-hdmi", out)
        self.assertIn("RUNNING", out)
        self.assertIn("vol=33", out)
        self.assertIn("50.0 C", out)
        self.assertIn("all checks passed", out)

    def test_alternative_adapter_is_the_one_access_checked(self):
        os.environ["CEC_ADAPTER"] = "/dev/cecX"
        self.existing = {"/dev/cec0"}
        self.accessible = {"/dev/cec0"}          # the /dev/cecX path itself is not accessible
        self.cards = ["/proc/asound/card0"]
        self.set_state_file('{"vol": 33, "mute": false}')
        rc, out = self.run_doctor()
        self.assertEqual(rc, 1)
        self.assertIn("but /dev/cec0 exists", out)
        self.assertNotIn("not readable/writable", out)
        self.assertIn("1 issue(s) found", out)

    def test_everything_broken_counts_each_issue(self):
        self.which_ok = False
        self.temp_text = None
        self.set_state_file("{corrupt")
        rc, out = self.run_doctor()
        self.assertEqual(rc, 1)
        self.assertIn("no CEC adapter found", out)
        self.assertIn("cec-client not installed", out)
        self.assertIn("no ALSA cards", out)
        self.assertIn("could not read", out)     # temperature: reported, not counted
        self.assertIn("5 issue(s) found", out)   # adapter, access, cec-client, ALSA, state file

    def test_hot_temperature_is_an_issue(self):
        self.existing = self.accessible = {"/dev/cec0"}
        self.cards = ["/proc/asound/card0"]
        self.temp_text = "76000"
        self.set_state_file('{"vol": 33, "mute": false}')
        rc, out = self.run_doctor()
        self.assertEqual(rc, 1)
        self.assertIn("76.0 C", out)
        self.assertIn("above throttle threshold", out)
        self.assertIn("1 issue(s) found", out)


if __name__ == "__main__":
    unittest.main()
