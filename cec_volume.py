#!/usr/bin/env python3
# CEC volume bridge for the TubeHaus kiosk.
# Listens to the TV remote's keys over HDMI-CEC (the Pi advertises as an Audio
# System, logical address 5) and exposes software volume at
# http://127.0.0.1:PORT/volume for the autoplay extension to apply to the <video>.
#
# Universal remote support:
#  - CEC_KEY_MAP (JSON) maps a CEC operand (hex) to an action:
#      volume_up, volume_down, mute_toggle, track_next, track_prev, play_pause, power_off
#  - Defaults cover the most common User Control Pressed codes (0x41/0x42/0x43
#    volume, 0x46/0x47 next/prev track, 0x44 play/pause, 0x36 power off).
#  - CEC_DEBUG=1 logs every received TRAFFIC line so a user can read their
#    remote's codes off the journal/log and add them to CEC_KEY_MAP.
#  - track_next/track_prev are returned by /volume until the extension reads
#    them (cleared after each read), letting any remote skip between videos.
# POST endpoints (external control):
#   POST /volume/set  {"vol": 0-100, "mute": true|false}
#   POST /track/next                            -> skip to next video
#   POST /track/prev                            -> skip to previous video
#   POST /power/off                             -> send CEC standby to TV
import json, os, random, re, signal, socket, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer

STATE_FILE = os.environ.get("CEC_STATE_FILE", "/home/user/.kiosk_volume")
PORT = int(os.environ.get("CEC_PORT", "8765"))
DEFAULT_VOL = int(os.environ.get("CEC_DEFAULT_VOL", "80"))
STEP = int(os.environ.get("CEC_STEP", "5"))
CEC_NAME = os.environ.get("CEC_NAME", "TubeHaus")
LOG_FILE = os.environ.get("CEC_LOG_FILE", "/home/user/cec_volume.log")
HANDLE_POWER = os.environ.get("CEC_HANDLE_POWER", "0") == "1"
CEC_DEBUG = os.environ.get("CEC_DEBUG", "0") == "1"
CEC_BIND_ADDR = os.environ.get("CEC_BIND_ADDR", "0.0.0.0")
AUTO_STANDBY_MIN = int(os.environ.get("CEC_AUTO_STANDBY_MIN", "0"))
AUTO_STANDBY_IDLE_SINCE = None

# Force CEC adapter to /dev/cec0
os.environ.setdefault("CEC_ADAPTER", "/dev/cec0")

_KEY_MAP_ENV = os.environ.get("CEC_KEY_MAP", "")
DEFAULT_KEY_MAP = {
    "0x41": "volume_up",
    "0x42": "volume_down",
    "0x43": "mute_toggle",
    "0x46": "track_next",
    "0x47": "track_prev",
    "0x44": "play_pause",
    "0x36": "power_off",
    # Navigation (vendor-specific codes — map via CEC_KEY_MAP if your remote differs)
    "0x00": "select",
    "0x01": "up",
    "0x02": "down",
    "0x03": "left",
    "0x04": "right",
    "0x05": "back",
    "0x06": "home",
    "0x07": "info",
}
try:
    KEY_MAP = {int(k, 0): v for k, v in json.loads(_KEY_MAP_ENV).items()} if _KEY_MAP_ENV else {}
except (ValueError, TypeError) as e:
    log("CEC_KEY_MAP invalid JSON, ignoring: %s" % e)
    KEY_MAP = {}
KEY_MAP.update({int(k, 0): v for k, v in DEFAULT_KEY_MAP.items() if int(k, 0) not in KEY_MAP})

# Read personal preferences from preferences.env as fallback for settings not
# already provided via environment variables. This lets users set defaults in
# user-config/preferences.env without editing systemd overrides.
def load_preferences_env():
    global AUTO_STANDBY_MIN, CEC_NAME, settings
    pref = os.environ.get("CEC_PREFS_FILE", "/home/user/tubehaus-cec-tweaks/user-config/preferences.env")
    try:
        with open(pref) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'").strip('"')
                    if k == "CEC_AUTO_STANDBY_MIN" and "CEC_AUTO_STANDBY_MIN" not in os.environ:
                        try:
                            AUTO_STANDBY_MIN = int(v)
                        except ValueError as e:
                            log("preferences.env: CEC_AUTO_STANDBY_MIN=%r invalid, ignoring: %s" % (v, e))
                    elif k == "CEC_NAME" and "CEC_NAME" not in os.environ:
                        CEC_NAME = v
                    elif k == "CHANNEL_IDS":
                        settings["channel_ids"] = [c.strip() for c in v.split(",") if c.strip()]
                    elif k == "MAX_HEIGHT":
                        try:
                            settings["max_height"] = int(v)
                        except ValueError as e:
                            log("preferences.env: MAX_HEIGHT=%r invalid, ignoring: %s" % (v, e))
    except FileNotFoundError:
        pass
    except Exception as e:
        log("preferences.env load failed: %s" % e)


settings = {          # user-configurable kiosk settings
    "channel_ids": [
      "UCEdvpU2pFRCVqU6yIPyTpMQ",
      "UCIjYyZxkFucP_W-tmXg_9Ow",
      "UC5H_KXkPbEsGs0tFt8R35mA",
      "UC1l7wYrva1qCH-wgqcHaaRg",
      "UCPNokRZ9hacjIQ3IQL6HNUQ",
      "UCpDJl2EmP7Oh90Vylx0dZtA",
      "UCnr1-8gbgQ7YFd8twlBDhhg",
      "UCVvv7hEv2StiEdNarVoWelQ",
      "UCv0tIDoaBZCTXQvVO4zosng",
      "UC5HEq5U--O5nn134mizyCcw",
      "UCYEK6xds6eo-3tr4xRdflmQ",
      "UCuCFbUOszL3QkYVUWZzKH8Q",
      "UCsN8M73DMWa8SPp5o_0IAQQ",
      "UCX9fOfRkHANZM8iFWhMSpNg",
      "UCPKT_csvP72boVX0XrMtagQ",
      "UCGBpxWJr9FNOcFYA5GkKrMg",
      "UCr45VhwCBYwMfdN-gz7W_OA",
      "UCV6qd2kF9ShJj_vaej6AJ9Q",
      "UCr8oc-LOaApCXWLjL7vdsgw",
      "UCfLFTP1uTuIizynWsZq2nkQ",
      "UCbDgBFAketcO26wz-pR6OKA",
      "UCQdCIrTpkhEH5Z8KPsn7NvQ",
      "UCJ6td3C9QlPO9O_J5dF4ZzA",
      "UC5nc_ZtjKW1htCVZVRxlQAQ",
      "UCGZXYc32ri4D0gSLPf2pZXQ",
      "UCVE-ybBDg3UHSUylEVdPAsw",
      "UCC1qRH2kSGu7AzBwqEPVnjg",
      "UCJEKlziKdxoos1qbptjGgLg",
      "UCw49uOTAJjGUdoAeUcp7tOg",
      "UCnOxaDXBiBXg9Nn9hKWu6aw",
      "UCD7UAd18FFkcJ22wxNNwq7A",
      "UCEpSQWHN-ZBcT6n4_paHO_A",
      "UCtUI3CJsQazs3WAaEE3ce9w",
      "UCXAuu4lli9oBgKZVGapNvBw",
      "UCmqKuYoZCI7D6FQzDv5nKNw",
      "UCDHvlud7Hf86FxFsogrBcMg",
      "UCDxMwHtvoQ2WzfgbpHdN5dQ",
      "UC072CZUvhdCg6Dsdvc18NkQ",
      "UCgE_8JCb1dsweUxuCOW96Pg",
      "UCtqJjb-miZrlCYrQq4iXfgQ",
      "UCalCDSmZAYD73tqVZ4l8yJg",
      "UCpm-eB6U_qtPYYQC7kjlNIA",
      "UC6iin46o7SrAsnl9ig__vlw",
      "UCozj7uHtfr48i6yX6vkJzsA",
      "UC7RZ3YtxzlR61_3kfjdolAA",
      "UCrj3oAIA8BijBvjlT93JSIA",
      "UCLhuQUWhj-COLxc8gFWQl3A",
      "UClJz6TjG4c3_XymRzJTm4aQ",
      "UCB-7IEpKGIdXkgGUObE5D5A",
      "UC8nidfOKkcgpO6tfc9OSdBQ",
      "UCOjTxt7xBAjh1NraToYYlog",
      "UCH3RGiX9bimOPwQmEgrMAtg",
      "UCywgIB7Wd2woy5se8ReOpmw",
      "UCrUT57KGEzrCrmLb4PRgluw",
      "UCnhHe0_bk_1_0So41vsZvWw",
      "UC8y7Xa0E1Lo6PnVsu2KJbOA",
      "UC-EVnno6x6-aAG6g1ZVoN3A",
      "UCmKm7HJdOfkWLyml-fzKlVg",
      "UCCrHGOX6Uoj5PndNIoRkoFw",
      "UCa4HoeRdmCZ1JYy_jqLxFRw",
    ],
    "auto_standby_minutes": 0,
    "channel_rotate_videos": 24,
    "channel_rotate_minutes": 120,
    "history_size": 50,
    "max_height": 720,
    "pending_channel": None,
}

vol = DEFAULT_VOL
mute = False
action = None         # "next"|"prev"|"play_pause"|"up"|"down"|"left"|"right"|"select"|"back"|"home"|"info"|None, returned once by /volume then cleared
power_on = True       # TV power state (optimistic, updated by CEC messages)
now_playing = None    # {"id":..., "title":..., "channel":..., "startedAt":...} set by extension
lock = threading.Lock()
cec_lock = threading.Lock()   # serialize cec-client processes (CEC bus is single-writer)
stop = threading.Event()
cec_traffic = []        # last 100 CEC traffic lines for /cec/discover key mapping
user_keymap = {}        # user-discovered CEC key mappings persisted to state file


def now_ts():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    line = "[cec_volume %s] %s" % (now_ts(), msg)
    print(line, flush=True)
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a") as f:
                f.write(line + "\n")
                f.flush()
        except Exception:
            pass


def set_now_playing(info):
    global now_playing
    with lock:
        now_playing = info if info else None


def list_devices():
    # Scan cec-client for connected CEC devices
    try:
        lenv = dict(os.environ)
        if os.environ.get("CEC_ADAPTER"):
            lenv["CEC_ADAPTER"] = os.environ["CEC_ADAPTER"]
        p = subprocess.Popen(["cec-client", "-s", "-d", "1", "-o", CEC_NAME],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, env=lenv)
        try:
            out, _ = p.communicate("devices\n", timeout=5)
        except Exception:
            p.kill()
            out = ""
        devs = []
        for line in out.splitlines():
            line = line.strip()
            if not line or line.startswith("cec-client") or line.startswith("Copyright"):
                continue
            # Parse lines like: "  4.1.0.0  Playback device:  TubeHaus"
            # or: "  0.0.0.0  TV:  Toshiba"
            m = re.match(r'\s*[\d.]+\s+([^:]+):\s*(.*)', line)
            if m:
                devs.append({"type": m.group(1).strip(), "name": m.group(2).strip()})
        if not devs:
            devs.append({"type": "unknown", "name": "No CEC devices found"})
        return devs
    except Exception:
        return [{"type": "error", "name": "cec-client not available"}]


def debug(msg):
    if CEC_DEBUG:
        log(msg)


def load():
    global vol, mute, settings, user_keymap
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
            vol = int(d.get("vol", DEFAULT_VOL))
            mute = bool(d.get("mute", False))
            if isinstance(d.get("settings"), dict):
                settings.update(d["settings"])
            if isinstance(d.get("user_keymap"), dict):
                user_keymap = {int(k, 0): v for k, v in d["user_keymap"].items()
                               if str(k).startswith("0x") or str(k).isdigit()}
    except FileNotFoundError:
        log("no state file yet; using defaults")
    except Exception as e:
        log("state load failed, using defaults: %s" % e)


def save():
    try:
        with open(STATE_FILE, "w") as f:
            json.dump({"vol": vol, "mute": mute, "settings": settings,
                       "user_keymap": {hex(k): v for k, v in user_keymap.items()}}, f)
    except Exception as e:
        log("state save failed: %s" % e)


def set_vol(v):
    global vol, mute
    with lock:
        old_vol = vol
        old_mute = mute
        vol = max(0, min(100, v))
        if vol > 0:
            mute = False
        else:
            mute = True  # vol=0 means muted
        save()
    # Send actual CEC commands to the TV so physical volume matches
    if old_vol != vol:
        # Unmute first if TV was muted and we're setting a non-zero volume
        if old_mute and vol > 0:
            send_cec_command("tx 50:4B:%02x" % vol)
        else:
            send_cec_volume(old_vol, vol)


def send_cec_command(cmd, retries=3, base_delay=0.2):
    """Send a raw CEC command via cec-client (e.g. 'tx 50:44:41' for Vol Up).
    Retries with exponential backoff on failure so transient CEC bus
    contention does not drop volume/remote commands."""
    lenv = dict(os.environ)
    if os.environ.get("CEC_ADAPTER"):
        lenv["CEC_ADAPTER"] = os.environ["CEC_ADAPTER"]
    last_err = None
    for attempt in range(1, retries + 1):
        with cec_lock:
            try:
                p = subprocess.Popen(["cec-client", "-s", "-d", "5", "-o", CEC_NAME],
                                     stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, text=True, env=lenv)
                try:
                    p.communicate(cmd + "\n", timeout=3)
                    return  # success
                except Exception as e:
                    last_err = e
                    p.kill()
            except Exception as e:
                last_err = e
        if attempt < retries:
            time.sleep(base_delay * (2 ** (attempt - 1)))
    if last_err:
        log("send_cec_command failed after %d retries: %s" % (retries, last_err))


def send_cec_volume(old_vol, new_vol):
    """Send CEC Audio System volume commands to match new_vol from old_vol.
    Uses absolute volume (0x4B Set Audio Volume) for large changes, relative
    up/down steps for small changes."""
    diff = new_vol - old_vol
    if abs(diff) < 5:
        return  # don't spam CEC for tiny changes
    # Large jump: use absolute Set Audio Volume (0x4B) instead of stepping
    if abs(diff) >= 25:
        def _send_abs():
            send_cec_command("tx 50:4B:%02x" % max(0, min(100, new_vol)))
        threading.Thread(target=_send_abs, daemon=True).start()
        return
    steps = abs(diff) // 5
    cmd_op = "44:41" if diff > 0 else "44:42"  # Volume Up / Volume Down
    release = "44:45"  # User Control Released
    def _send():
        for _ in range(steps):
            send_cec_command("tx 50:%s" % cmd_op)
            time.sleep(0.1)
        send_cec_command("tx 50:%s" % release)
    threading.Thread(target=_send, daemon=True).start()


def set_mute(m):
    global mute, vol
    with lock:
        old_mute = mute
        mute = bool(m)
        cur_vol = vol
        save()
    # Reflect mute state on TV via CEC Set Audio Volume (0x4B: 0 = muted, vol = unmuted)
    if old_mute != mute:
        if mute:
            send_cec_command("tx 50:4B:00")  # Set Audio Volume = 0 (mute)
        else:
            # Unmuting: if vol is 0, use a sensible default so TV actually hears sound
            unmute_vol = cur_vol if cur_vol > 0 else DEFAULT_VOL
            send_cec_command("tx 50:4B:%02x" % max(0, min(100, unmute_vol)))  # restore volume


def toggle_mute():
    global mute, vol
    with lock:
        old_mute = mute
        mute = not mute
        cur_vol = vol
        save()
    # Reflect mute state on TV via CEC Set Audio Volume (0x4B: 0 = muted, vol = unmuted)
    if old_mute != mute:
        if mute:
            send_cec_command("tx 50:4B:00")  # Set Audio Volume = 0 (mute)
        else:
            # Unmuting: if vol is 0, use a sensible default so TV actually hears sound
            unmute_vol = cur_vol if cur_vol > 0 else DEFAULT_VOL
            send_cec_command("tx 50:4B:%02x" % max(0, min(100, unmute_vol)))  # restore volume


def set_action(a, quality=None):
    global action
    with lock:
        if quality is not None:
            action = {"action": a, "quality": quality}
        else:
            action = a


def pop_action():
    global action
    with lock:
        a = action
        action = None
        return a


def set_power(on):
    global power_on
    with lock:
        power_on = bool(on)


def reset_idle_timer():
    global AUTO_STANDBY_IDLE_SINCE
    with lock:
        AUTO_STANDBY_IDLE_SINCE = None


def start_idle_timer():
    global AUTO_STANDBY_IDLE_SINCE
    with lock:
        if AUTO_STANDBY_IDLE_SINCE is None:
            AUTO_STANDBY_IDLE_SINCE = time.time()


def get_idle_since():
    global AUTO_STANDBY_IDLE_SINCE
    with lock:
        return AUTO_STANDBY_IDLE_SINCE


def handle_power_off():
    if not HANDLE_POWER:
        return
    try:
        lenv = dict(os.environ)
        if os.environ.get("CEC_ADAPTER"):
            lenv["CEC_ADAPTER"] = os.environ["CEC_ADAPTER"]
        p = subprocess.Popen(["cec-client", "-s", "-o", CEC_NAME],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, text=True, env=lenv)
        try:
            p.communicate("standby 0\n", timeout=3)
        except Exception:
            p.kill()
    except Exception as e:
        log("handle_power_off failed: %s" % e)


def warp_status():
    """Return 'on' if Cloudflare WARP is connected, 'off' otherwise."""
    try:
        p = subprocess.Popen(["warp-cli", "status"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True)
        try:
            out, _ = p.communicate(timeout=3)
        except Exception:
            p.kill()
            out = ""
        for line in out.splitlines():
            if "Status" in line and "Connected" in line:
                return "on"
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return "off"


def switch_input_to_pi():
    # Tell the TV to switch its active source to this Pi (playback device, addr 4).
    # Image View On (0x90) from addr 4 makes most TVs auto-switch to the Pi's HDMI input.
    try:
        lenv = dict(os.environ)
        if os.environ.get("CEC_ADAPTER"):
            lenv["CEC_ADAPTER"] = os.environ["CEC_ADAPTER"]
        p = subprocess.Popen(["cec-client", "-s", "-d", "4", "-o", CEC_NAME],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, text=True, env=lenv)
        try:
            p.communicate("image view on\n", timeout=3)
        except Exception:
            p.kill()
    except Exception as e:
        log("switch_input_to_pi failed: %s" % e)


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > 0:
            return self.rfile.read(length)
        return b""

    def do_GET(self):
        global action
        path = self.path.split("?", 1)[0]
        if path == "/health":
            with lock:
                body = json.dumps({"ok": True, "vol": vol, "mute": mute,
                                   "action": action, "power_on": power_on,
                                   "warp": warp_status()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/now-playing":
            with lock:
                body = json.dumps({"now_playing": now_playing}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/device/list":
            devs = list_devices()
            body = json.dumps({"devices": devs}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/status":
            with lock:
                body = json.dumps({
                    "ok": True,
                    "vol": vol,
                    "mute": mute,
                    "action": action,
                    "power_on": power_on,
                    "now_playing": now_playing,
                    "settings": settings,
                }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/settings":
            with lock:
                body = json.dumps({"ok": True, "settings": settings}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/kiosk/health":
            import subprocess
            health = {"ok": True, "checks": {}}
            # Chromium running?
            try:
                r = subprocess.run(["pgrep", "-f", "chromium.*kiosk"], capture_output=True, text=True, timeout=3)
                health["checks"]["chromium"] = r.returncode == 0
            except Exception:
                health["checks"]["chromium"] = False
            # Audio PCM running?
            try:
                pcm_state = "closed"
                for card in sorted(__import__("glob").glob("/proc/asound/card*/pcm0p/sub0/status")):
                    try:
                        with open(card) as f:
                            for line in f:
                                if line.startswith("state:"):
                                    pcm_state = line.split(":")[1].strip()
                                    break
                    except Exception:
                        pass
                    if pcm_state == "RUNNING":
                        break
                health["checks"]["audio_pcm"] = pcm_state in ("RUNNING", "XRUN")
                health["checks"]["audio_pcm_state"] = pcm_state
            except Exception:
                health["checks"]["audio_pcm"] = False
            # Disk space
            try:
                st = subprocess.run(["df", "-h", "/home/user"], capture_output=True, text=True, timeout=3)
                lines = st.stdout.strip().split("\n")
                if len(lines) >= 2:
                    parts = lines[1].split()
                    health["checks"]["disk_avail"] = parts[3] if len(parts) > 3 else "unknown"
                    health["checks"]["disk_use_pct"] = parts[4] if len(parts) > 4 else "unknown"
            except Exception:
                health["checks"]["disk_avail"] = "unknown"
            # Temperature
            try:
                with open("/sys/class/thermal/thermal_zone0/temp") as f:
                    temp_mc = int(f.read().strip())
                    health["checks"]["temp_c"] = temp_mc / 1000
                    health["checks"]["temp_warn"] = temp_mc / 1000 > 70
                    health["checks"]["temp_throttle"] = temp_mc / 1000 > 75
            except Exception:
                health["checks"]["temp_c"] = None
            # Overall: chromium and audio must be healthy
            health["ok"] = health["checks"].get("chromium", False) and health["checks"].get("audio_pcm", False)
            body = json.dumps(health).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/logs":
            try:
                with open(LOG_FILE) as f:
                    lines = f.readlines()[-50:]  # last 50 lines
            except FileNotFoundError:
                lines = ["(no log file yet)"]
            except Exception as e:
                lines = ["(error reading log: %s)" % e]
            body = json.dumps({"logs": [l.rstrip("\n") for l in lines]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/system":
            import subprocess
            sys_info = {}
            # Pi model
            try:
                with open("/proc/device-tree/model") as f:
                    sys_info["pi_model"] = f.read().strip("\x00")
            except Exception:
                sys_info["pi_model"] = "Unknown"
            # OS
            try:
                with open("/etc/os-release") as f:
                    for line in f:
                        if line.startswith("PRETTY_NAME="):
                            sys_info["os"] = line.split("=", 1)[1].strip().strip('"')
                            break
            except Exception:
                sys_info["os"] = "Unknown"
            # Kernel
            try:
                sys_info["kernel"] = subprocess.run(["uname", "-r"], capture_output=True, text=True, timeout=2).stdout.strip()
            except Exception:
                sys_info["kernel"] = "Unknown"
            # Uptime
            try:
                with open("/proc/uptime") as f:
                    uptime_s = float(f.read().split()[0])
                    days = int(uptime_s // 86400)
                    hours = int((uptime_s % 86400) // 3600)
                    mins = int((uptime_s % 3600) // 60)
                    sys_info["uptime"] = f"{days}d {hours}h {mins}m"
            except Exception:
                sys_info["uptime"] = "Unknown"
            # Memory
            try:
                with open("/proc/meminfo") as f:
                    mem = {}
                    for line in f:
                        if line.startswith(("MemTotal:", "MemAvailable:", "MemFree:")):
                            k, v = line.split(":")
                            mem[k.lower()] = int(v.split()[0]) * 1024
                    sys_info["memory"] = mem
            except Exception:
                sys_info["memory"] = {}
            # Disk
            try:
                st = subprocess.run(["df", "-h", "/home/user"], capture_output=True, text=True, timeout=3)
                lines = st.stdout.strip().split("\n")
                if len(lines) >= 2:
                    parts = lines[1].split()
                    sys_info["disk"] = {
                        "size": parts[1] if len(parts) > 1 else "?",
                        "used": parts[2] if len(parts) > 2 else "?",
                        "avail": parts[3] if len(parts) > 3 else "?",
                        "use_pct": parts[4] if len(parts) > 4 else "?"
                    }
            except Exception:
                sys_info["disk"] = {}
            # Docker containers
            try:
                st = subprocess.run(["docker", "ps", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}"], capture_output=True, text=True, timeout=5)
                containers = []
                for line in st.stdout.strip().split("\n"):
                    if line:
                        parts = line.split("\t")
                        if len(parts) >= 3:
                            containers.append({"name": parts[0], "status": parts[1], "image": parts[2]})
                sys_info["docker_containers"] = containers
            except Exception:
                sys_info["docker_containers"] = []
            # Systemd services
            try:
                services = ["tubehaus-cec-volume", "tubehaus-control-dashboard", "tubehaus-kiosk-watchdog", "docker"]
                svc_status = {}
                for svc in services:
                    st = subprocess.run(["systemctl", "is-active", svc], capture_output=True, text=True, timeout=3)
                    svc_status[svc] = st.stdout.strip() or "inactive"
                sys_info["systemd_services"] = svc_status
            except Exception:
                sys_info["systemd_services"] = {}
            # Temperature
            try:
                with open("/sys/class/thermal/thermal_zone0/temp") as f:
                    temp_mc = int(f.read().strip())
                    sys_info["temp_c"] = temp_mc / 1000
            except Exception:
                sys_info["temp_c"] = None
            # CEC adapter
            try:
                sys_info["cec_adapter"] = os.environ.get("CEC_ADAPTER", "/dev/cec0")
                sys_info["cec_adapter_exists"] = os.path.exists(sys_info["cec_adapter"])
            except Exception:
                sys_info["cec_adapter"] = "Unknown"
                sys_info["cec_adapter_exists"] = False
            # Version info
            sys_info["cec_bridge_version"] = "1.2.0"
            body = json.dumps({"ok": True, "system": sys_info}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/cec/discover":
            with lock:
                traffic = list(cec_traffic)
            body = json.dumps({"traffic": traffic, "key_map": {hex(k): v for k, v in KEY_MAP.items()}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path != "/volume" and path != "/action/pop":
            self.send_response(404)
            self.end_headers()
            return
        if path == "/action/pop":
            with lock:
                a = action
                action = None
                if isinstance(a, dict):
                    body = json.dumps({"vol": vol, "mute": mute, "action": a.get("action"), "quality": a.get("quality"),
                                       "power_on": power_on}).encode()
                else:
                    body = json.dumps({"vol": vol, "mute": mute, "action": a,
                                       "power_on": power_on}).encode()
        else:
            # /volume: peek at action without clearing (dashboard reads this)
            with lock:
                body = json.dumps({"vol": vol, "mute": mute, "action": action,
                                   "power_on": power_on}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self._cors()
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global vol, mute
        try:
            path = self.path.split("?", 1)[0]
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                data = {}
            if path == "/volume/set":
                if isinstance(data, dict) and "vol" in data:
                    try:
                        int(data["vol"])
                    except (TypeError, ValueError):
                        body_out = json.dumps({"error": "invalid vol"}).encode()
                        self.send_response(400)
                        self.send_header("Content-Type", "application/json")
                        self._cors()
                        self.end_headers()
                        self.wfile.write(body_out)
                        return
                new_vol = vol
                new_mute = mute
                vol_changed = False
                old_vol = vol
                with lock:
                    if "vol" in data:
                        new_vol = max(0, min(100, int(data["vol"])))
                    if "mute" in data:
                        new_mute = bool(data["mute"])
                    vol_changed = new_vol != vol
                    vol = new_vol
                    # vol > 0 forces unmute ONLY when vol itself is being set
                    # (CEC remote volume keys). If only mute is being toggled,
                    # respect the requested mute state.
                    if "vol" in data and vol > 0:
                        mute = False
                    elif "mute" in data:
                        mute = new_mute
                    elif vol == 0:
                        mute = True  # vol=0 with no explicit mute → muted
                    # Unmuting with vol=0: bump to default volume so TV isn't silent
                    if not mute and vol == 0:
                        vol = DEFAULT_VOL
                        vol_changed = True
                    save()
                # Send actual CEC commands to the TV so physical volume matches
                if vol_changed:
                    # Mute/unmute transitions use absolute Set Audio Volume (0x4B)
                    if old_vol > 0 and vol == 0:
                        send_cec_command("tx 50:4B:00")  # mute
                    elif old_vol == 0 and vol > 0:
                        send_cec_command("tx 50:4B:%02x" % vol)  # unmute + restore
                    else:
                        send_cec_volume(old_vol, vol)
                body_out = json.dumps({"vol": vol, "mute": mute}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.end_headers()
                self.wfile.write(body_out)
                return
            if path == "/settings":
                new_settings = {}
                with lock:
                    if isinstance(data, dict):
                        for k in ("channel_ids", "auto_standby_minutes",
                                  "channel_rotate_videos", "channel_rotate_minutes",
                                  "history_size", "max_height",
                                  "refresh_queue", "clear_history",
                                  "pending_channel"):
                            if k in data:
                                settings[k] = data[k]
                                new_settings[k] = settings[k]
                        save()
                    body_out = json.dumps({"ok": True, "settings": settings}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.end_headers()
                self.wfile.write(body_out)
                return
            if path == "/track/next":
                set_action("next")
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/track/prev":
                set_action("prev")
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/next":
                set_action("next")
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/prev":
                set_action("prev")
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/play_pause":
                set_action("play_pause")
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/quality":
                quality = data.get("quality") if isinstance(data, dict) else None
                if quality:
                    set_action("quality", quality)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            if path == "/action/prefer60fps":
                enabled = data.get("enabled") if isinstance(data, dict) else None
                if enabled is not None:
                    set_action("prefer60fps", enabled)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            if path == "/action/sleepTimer":
                mode = data.get("mode") if isinstance(data, dict) else None
                value = data.get("value") if isinstance(data, dict) else None
                if mode:
                    set_action("sleepTimer", {"mode": mode, "value": value})
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            if path == "/action/crossfade":
                duration = data.get("duration") if isinstance(data, dict) else None
                if duration is not None:
                    set_action("crossfade", duration)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            if path == "/action/lufs":
                target = data.get("target") if isinstance(data, dict) else None
                if target is not None:
                    set_action("lufs", target)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            
            if path == "/action/sponsorBlock":
                enabled = data.get("enabled") if isinstance(data, dict) else None
                if enabled is not None:
                    set_action("sponsorBlock", enabled)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            
            if path == "/action/sponsorBlockCategories":
                categories = data.get("categories") if isinstance(data, dict) else None
                if categories is not None:
                    set_action("sponsorBlockCategories", categories)
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            
            if path.startswith("/action/"):
                nav = path[len("/action/"):]
                valid = {"up","down","left","right","select","back","home","info"}
                if nav in valid:
                    set_action(nav)
                    self.send_response(204)
                    self._cors()
                    self.end_headers()
                    return
            if path == "/power/off":
                set_power(False)
                handle_power_off()
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/channel/switch":
                ch = data.get("channel_id") if isinstance(data, dict) else None
                if ch:
                    with lock:
                        settings["pending_channel"] = ch
                        save()
                    self.send_response(204)
                else:
                    self.send_response(400)
                self._cors()
                self.end_headers()
                return
            if path == "/action/refresh_queue":
                with lock:
                    settings["refresh_queue"] = True
                    save()
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/clear_history":
                with lock:
                    settings["clear_history"] = True
                    save()
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/restart_cec_bridge":
                # Signal the main loop to exit cleanly; systemd Restart=always
                # brings the bridge back without a self-pkill gap.
                stop.set()
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/restart_kiosk":
                import subprocess
                try:
                    subprocess.run(["pkill", "-f", "chromium.*kiosk"], capture_output=True, timeout=5)
                    subprocess.run(["pkill", "-f", "X.*:0"], capture_output=True, timeout=5)
                except Exception as e:
                    log("restart_kiosk failed: %s" % e)
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/action/shutdown_pi":
                import subprocess
                try:
                    # Requires sudoers: user ALL=(ALL) NOPASSWD: /sbin/poweroff
                    subprocess.run(["sudo", "/sbin/poweroff"], capture_output=True, timeout=5)
                except Exception as e:
                    log("shutdown_pi failed: %s" % e)
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/input/switch":
                try:
                    switch_input_to_pi()
                except Exception as e:
                    log("switch_input_to_pi failed: %s" % e)
                self.send_response(204)
                self._cors()
                self.end_headers()
                return
            if path == "/device/list":
                devs = list_devices()
                body = json.dumps({"devices": devs}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/now-playing":
                info = data if isinstance(data, dict) else {}
                set_now_playing(info if info else None)
                body_out = json.dumps({"now_playing": now_playing}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body_out)
                return
            if path == "/cec/discover":
                with lock:
                    traffic = list(cec_traffic)
                body_out = json.dumps({"traffic": traffic, "key_map": {hex(k): v for k, v in KEY_MAP.items()}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body_out)
                return
            if path == "/cec/keymap/set":
                with lock:
                    if isinstance(data, dict):
                        for k, v in data.items():
                            try:
                                op = int(k, 0) if str(k).startswith("0x") else int(k)
                                if isinstance(v, str) and v in ("volume_up","volume_down","mute_toggle",
                                                                "track_next","track_prev","play_pause","power_off",
                                                                "up","down","left","right","select","back","home","info"):
                                    user_keymap[op] = v
                                elif v is None or v == "":
                                    user_keymap.pop(op, None)
                            except (ValueError, TypeError) as e:
                                log("cec/keymap/set: ignoring entry %r=%r: %s" % (k, v, e))
                        save()
                body_out = json.dumps({"ok": True, "keymap": {hex(k): v for k, v in user_keymap.items()}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.end_headers()
                self.wfile.write(body_out)
                return
            if path == "/cec/keymap/get":
                with lock:
                    full = {}
                    full.update({hex(int(k, 0)): v for k, v in DEFAULT_KEY_MAP.items()})
                    full.update({hex(k): v for k, v in KEY_MAP.items()})
                    full.update({hex(k): v for k, v in user_keymap.items()})
                body_out = json.dumps({"ok": True, "keymap": full}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.end_headers()
                self.wfile.write(body_out)
                return
            self.send_response(404)
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            log("do_POST client disconnected")
        except Exception as e:
            import traceback
            log("do_POST error: %s" % e)
            traceback.print_exc()
            try:
                self.send_response(500)
                self.end_headers()
            except Exception:
                pass

    def log_message(self, *a):
        pass


def serve():
    for attempt in range(10):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((CEC_BIND_ADDR, PORT))
            sock.listen(5)
            server = HTTPServer((CEC_BIND_ADDR, PORT), Handler, bind_and_activate=False)
            server.socket = sock
            server.server_activate()
            log("cec volume bridge on :%d vol=%d mute=%s power_on=%s" % (PORT, vol, mute, power_on))
            while not stop.is_set():
                try:
                    server.handle_request()
                except (BrokenPipeError, ConnectionResetError):
                    log("cec bridge client disconnected")
                except Exception as e:
                    import traceback
                    log("cec bridge request error: %s" % e)
                    traceback.print_exc()
            server.server_close()
            return
        except OSError as e:
            if e.errno == 98 and attempt < 9:
                time.sleep(0.5)
                continue
            raise


def parse_traffic(line):
    # Received frame: "TRAFFIC: [..] >> 05:44:41"  (addr:opcode:operand...)
    debug("traffic: " + line.strip())
    # Keep last 100 lines for /cec/discover key mapping discovery
    with lock:
        cec_traffic.append(line.strip())
        if len(cec_traffic) > 100:
            cec_traffic.pop(0)
    if ">>" not in line:
        return
    payload = line.split(">>", 1)[1].strip()
    parts = payload.split(":")
    if len(parts) < 2:
        return
    try:
        addr = int(parts[0], 16)
        opcode = int(parts[1], 16)
        operand = int(parts[2], 16) if len(parts) > 2 and parts[2] else None
    except ValueError:
        return
    dest = addr & 0x0F
    if dest not in (0x05, 0x0F):  # audio system or broadcast
        return
    # Any CEC traffic = user activity, reset auto-standby timer
    reset_idle_timer()
    # Image View On (0x90) / Text View On (0x9d) = TV woke up
    if opcode in (0x90, 0x9d):
        set_power(True)
        switch_input_to_pi()
        debug("power on (opcode 0x%x) - switched input to Pi" % opcode)
        return
    # Standby (0x36) = TV went to sleep
    if opcode == 0x36:
        set_power(False)
        debug("power off (opcode 0x36)")
        return
    if opcode != 0x44:  # User Control Pressed
        debug("ignored opcode 0x%x operand 0x%s" % (opcode, hex(operand) if operand is not None else None))
        return
    if operand is None:
        return
    mapped = user_keymap.get(operand)
    if mapped is None:
        mapped = KEY_MAP.get(operand)
    if mapped is None:
        debug("unmapped user-control operand 0x%x" % operand)
        return
    if mapped == "volume_up":
        set_vol(vol + STEP)
    elif mapped == "volume_down":
        set_vol(vol - STEP)
    elif mapped == "mute_toggle":
        toggle_mute()
    elif mapped == "track_next":
        set_action("next")
    elif mapped == "track_prev":
        set_action("prev")
    elif mapped == "play_pause":
        set_action("play_pause")
    elif mapped in ("up","down","left","right","select","back","home","info"):
        set_action(mapped)
    elif HANDLE_POWER and mapped == "power_off":
        set_power(False)
        handle_power_off()


def cec_client_cmd():
    return ["cec-client", "-t", "p", "-o", CEC_NAME]


def auto_standby_watchdog():
    """Background thread: send CEC standby after auto_standby_minutes of no CEC activity.
    Reads settings['auto_standby_minutes'] each loop so the /settings API can override
    the CEC_AUTO_STANDBY_MIN env var at runtime."""
    global AUTO_STANDBY_IDLE_SINCE
    while not stop.is_set():
        if stop.wait(30):
            return
        with lock:
            mins = settings.get("auto_standby_minutes", 0) or AUTO_STANDBY_MIN
        if mins <= 0:
            continue
        idle_since = get_idle_since()
        if idle_since is not None and (time.time() - idle_since) >= mins * 60:
            log("AUTO-STANDBY: %d min idle, sending CEC standby" % mins)
            set_power(False)
            handle_power_off()
            with lock:
                AUTO_STANDBY_IDLE_SINCE = None


def listen():
    backoff = 1.0
    max_backoff = 30.0
    max_consecutive_failures = 10
    consecutive_failures = 0
    hardware_unavailable = False
    # Check for CEC adapter at startup
    adapter = os.environ.get("CEC_ADAPTER", "/dev/cec0")
    adapter_found = False
    for cand in [adapter, "/dev/cec", "/dev/cec0", "/dev/ttyACM0", "/dev/ttyUSB0"]:
        if os.path.exists(cand):
            adapter_found = True
            os.environ["CEC_ADAPTER"] = cand
            log("CEC adapter found at %s" % cand)
            break
    
    if not adapter_found:
        log("WARNING: No CEC adapter found, running in HTTP-only mode (no CEC hardware control)")
        hardware_unavailable = True
    
    while not stop.is_set():
        if hardware_unavailable:
            # Slow retry when no CEC hardware is present
            if stop.wait(30.0):
                return
            # Re-check for adapter
            for cand in [adapter, "/dev/cec", "/dev/cec0", "/dev/ttyACM0", "/dev/ttyUSB0"]:
                if os.path.exists(cand):
                    os.environ["CEC_ADAPTER"] = cand
                    log("CEC adapter appeared at %s; resuming CEC control" % cand)
                    hardware_unavailable = False
                    consecutive_failures = 0
                    backoff = 1.0
                    break
            continue
        log("starting cec-client (%s)" % " ".join(cec_client_cmd()))
        try:
            lenv = dict(os.environ)
            if os.environ.get("CEC_ADAPTER"):
                lenv["CEC_ADAPTER"] = os.environ["CEC_ADAPTER"]
            p = subprocess.Popen(cec_client_cmd(), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, bufsize=1, env=lenv)
        except FileNotFoundError:
            consecutive_failures += 1
            log("cec-client not installed; retrying in %ds" % backoff)
            if stop.wait(backoff):
                return
            backoff = min(backoff * 2 + random.uniform(0, 1), max_backoff)
            if consecutive_failures >= max_consecutive_failures:
                hardware_unavailable = True
                log("CEC hardware unavailable after %d consecutive failures; retrying every 30s" % max_consecutive_failures)
            continue
        except Exception as e:
            consecutive_failures += 1
            log("cec-client start failed: %s; retrying in %ds" % (e, backoff))
            if stop.wait(backoff):
                return
            backoff = min(backoff * 2 + random.uniform(0, 1), max_backoff)
            if consecutive_failures >= max_consecutive_failures:
                hardware_unavailable = True
                log("CEC hardware unavailable after %d consecutive failures; retrying every 30s" % max_consecutive_failures)
            continue
        # Track how long cec-client stays alive; only reset backoff if it
        # runs long enough to be considered healthy (>10s). A quick crash
        # means CEC bus issues - back off more aggressively.
        start = time.time()
        line_count = 0
        for line in p.stdout:
            if stop.is_set():
                break
            if "TRAFFIC" in line:
                parse_traffic(line)
                line_count += 1
        p.stdout.close()
        try:
            p.terminate()
            p.wait(timeout=3)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
        if stop.is_set():
            break
        uptime = time.time() - start
        if uptime > 10 and line_count > 0:
            # cec-client was healthy: reset backoff and failure counter
            backoff = 1.0
            consecutive_failures = 0
            log("cec-client exited cleanly after %.1fs (%d traffic lines); reconnecting in 1s" % (uptime, line_count))
        else:
            # cec-client crashed quickly or produced no traffic: back off
            consecutive_failures += 1
            log("cec-client exited after %.1fs (%d traffic lines); reconnecting in %ds" % (uptime, line_count, backoff))
            if stop.wait(backoff):
                return
            backoff = min(backoff * 2 + random.uniform(0, 1), max_backoff)
            if consecutive_failures >= max_consecutive_failures:
                hardware_unavailable = True
                log("CEC hardware unavailable after %d consecutive failures; retrying every 30s" % max_consecutive_failures)


def doctor():
    """Startup validation: checks CEC adapter, audio card, and reports issues.
    Exit code 0 = all OK, 1 = issues found."""
    import glob as _glob
    issues = 0
    print("=== TubeHaus CEC Bridge Doctor ===")
    print()

    # CEC adapter
    adapter = os.environ.get("CEC_ADAPTER", "/dev/cec")
    print("CEC adapter: %s" % adapter)
    if not os.path.exists(adapter):
        # try common alternatives
        found = None
        for cand in ["/dev/cec", "/dev/cec0", "/dev/ttyACM0", "/dev/ttyUSB0"]:
            if os.path.exists(cand):
                found = cand
                break
        if found:
            print("  WARNING: %s not found, but %s exists" % (adapter, found))
            adapter = found
            issues += 1
        else:
            print("  ERROR: no CEC adapter found at %s or common paths" % adapter)
            issues += 1
    else:
        print("  OK: adapter exists")
    if not os.access(adapter, os.R_OK | os.W_OK):
        print("  WARNING: adapter not readable/writable (needs video group)")
        issues += 1

    # cec-client
    print()
    print("cec-client:")
    try:
        subprocess.run(["which", "cec-client"], capture_output=True, check=True)
        print("  OK: cec-client installed")
    except Exception:
        print("  ERROR: cec-client not installed (apt-get install cec-utils)")
        issues += 1

    # ALSA audio
    print()
    print("ALSA audio:")
    cards = _glob.glob("/proc/asound/card*")
    if not cards:
        print("  ERROR: no ALSA cards found")
        issues += 1
    else:
        for card in sorted(cards):
            try:
                with open(card + "/id") as fh:
                    name = fh.read().strip()
            except Exception:
                name = card.split("/")[-1]
            pcm = card + "/pcm0p/sub0/status"
            state = "unknown"
            try:
                with open(pcm) as fh:
                    for line in fh:
                        if line.startswith("state:"):
                            state = line.split(":")[1].strip()
                            break
            except Exception:
                pass
            print("  %s: %s (PCM: %s)" % (name, card, state))

    # Settings
    print()
    print("Settings:")
    print("  channel_ids: %s" % settings.get("channel_ids"))
    print("  auto_standby_minutes: %s (env: %s)" % (
        settings.get("auto_standby_minutes"), os.environ.get("CEC_AUTO_STANDBY_MIN", "<not set>")))
    print("  channel_rotate_videos: %s" % settings.get("channel_rotate_videos"))
    print("  channel_rotate_minutes: %s" % settings.get("channel_rotate_minutes"))
    print("  history_size: %s" % settings.get("history_size"))
    print("  max_height: %s" % settings.get("max_height"))

    # State file
    print()
    print("State file: %s" % STATE_FILE)
    try:
        with open(STATE_FILE) as f:
            import json as _json
            d = _json.load(f)
        print("  OK: vol=%s mute=%s" % (d.get("vol"), d.get("mute")))
    except FileNotFoundError:
        print("  not present (will be created on first save)")
    except Exception as e:
        print("  ERROR: %s" % e)
        issues += 1

    # Temperature
    print()
    print("Temperature:")
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            temp_c = int(f.read().strip()) / 1000
        print("  %.1f C" % temp_c)
        if temp_c > 75:
            print("  WARNING: above throttle threshold (75 C)")
            issues += 1
        elif temp_c > 70:
            print("  WARNING: above warn threshold (70 C)")
            issues += 1
    except Exception:
        print("  could not read")

    print()
    if issues:
        print("DOCTOR: %d issue(s) found" % issues)
        return 1
    print("DOCTOR: all checks passed")
    return 0


def _signal(signum, frame):
    stop.set()


if __name__ == "__main__":
    import sys
    if "--doctor" in sys.argv:
        sys.exit(doctor())
    signal.signal(signal.SIGTERM, _signal)
    signal.signal(signal.SIGINT, _signal)
    load()
    load_preferences_env()
    save()
    
    # Check for CEC adapter
    adapter = os.environ.get("CEC_ADAPTER", "/dev/cec0")
    adapter_found = False
    for cand in [adapter, "/dev/cec", "/dev/cec0", "/dev/ttyACM0", "/dev/ttyUSB0"]:
        if os.path.exists(cand):
            adapter_found = True
            os.environ["CEC_ADAPTER"] = cand
            break
    
    # Always start the listener: it rescans for the adapter every 30s, so a
    # device that appears after boot (driver load, HDMI hotplug) is picked up
    # without a bridge restart. Auto-standby only fires after real CEC
    # activity, so it is safe to run even without hardware.
    threading.Thread(target=listen, daemon=True).start()
    threading.Thread(target=auto_standby_watchdog, daemon=True).start()
    if adapter_found:
        if AUTO_STANDBY_MIN > 0:
            log("auto-standby enabled: %d min idle (env; overridable via /settings)" % AUTO_STANDBY_MIN)
    else:
        log("No CEC adapter found yet; HTTP API running, CEC listener rescanning every 30s")
    
    serve()
    stop.set()
