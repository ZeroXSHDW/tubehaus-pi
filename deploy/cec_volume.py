#!/usr/bin/env python3
# TubeHaus CEC Volume Bridge
# Listens to TV remote keys over HDMI-CEC and exposes software volume at
# http://127.0.0.1:PORT/volume for the autoplay extension.
#
# Features:
# - CEC key mapping with auto-discovery
# - Volume/mute control via HTTP API
# - Track next/prev, play/pause, navigation actions
# - Power off TV via CEC standby
# - Health endpoint for watchdog
# - Now-playing info from extension
# - Auto-standby after idle timeout
# - Persistent state and user keymap

import json, os, re, signal, socket, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

# ============================================================
# Configuration
# ============================================================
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
CEC_ADAPTER = os.environ.get("CEC_ADAPTER", "/dev/cec0")

# Key mapping: CEC operand (hex) -> action
_KEY_MAP_ENV = os.environ.get("CEC_KEY_MAP", "")
DEFAULT_KEY_MAP = {
    0x41: "volume_up", 0x42: "volume_down", 0x43: "mute_toggle",
    0x46: "track_next", 0x47: "track_prev", 0x44: "play_pause",
    0x36: "power_off",
    # Navigation (vendor-specific - map via CEC_KEY_MAP if different)
    0x00: "select", 0x01: "up", 0x02: "down", 0x03: "left",
    0x04: "right", 0x05: "back", 0x06: "home", 0x07: "info",
}
try:
    KEY_MAP = {int(k, 0): v for k, v in json.loads(_KEY_MAP_ENV).items()} if _KEY_MAP_ENV else {}
except (ValueError, TypeError):
    KEY_MAP = {}
# Merge defaults for keys not overridden
for k, v in DEFAULT_KEY_MAP.items():
    if k not in KEY_MAP:
        KEY_MAP[k] = v

# ============================================================
# State
# ============================================================
settings = {
    "channel_ids": ["UCLsooMJoIpl_7ux2jvdPB-Q"],
    "auto_standby_minutes": 0,
    "channel_rotate_videos": 0,
    "channel_rotate_minutes": 0,
    "history_size": 50,
    "max_height": 720,
    "pending_channel": None,
}

vol = DEFAULT_VOL
mute = False
action = None         # returned once by /volume then cleared
power_on = True
now_playing = None
lock = threading.Lock()
cec_lock = threading.Lock()
stop = threading.Event()
cec_traffic = []        # last 100 CEC traffic lines
user_keymap = {}        # user-discovered CEC key mappings
last_remote_activity = time.time()

# ============================================================
# Logging
# ============================================================
def now_ts():
    return time.strftime("%Y-%m-%d %H:%M:%S")

def log(msg):
    line = f"[cec_volume {now_ts()}] {msg}"
    print(line, flush=True)
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a") as f:
                f.write(line + "\n")
        except Exception:
            pass

def debug(msg):
    if CEC_DEBUG:
        log(msg)

# ============================================================
# State Persistence
# ============================================================
def load():
    global vol, mute, settings, user_keymap, last_remote_activity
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
            last_remote_activity = d.get("last_remote_activity", time.time())
    except Exception:
        pass

def save():
    try:
        with open(STATE_FILE, "w") as f:
            json.dump({
                "vol": vol, "mute": mute, "settings": settings,
                "user_keymap": {hex(k): v for k, v in user_keymap.items()},
                "last_remote_activity": last_remote_activity
            }, f)
    except Exception:
        pass

# ============================================================
# Preferences Loading
# ============================================================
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
                        AUTO_STANDBY_MIN = int(v)
                    elif k == "CEC_NAME" and "CEC_NAME" not in os.environ:
                        CEC_NAME = v
                    elif k == "CHANNEL_IDS":
                        settings["channel_ids"] = [c.strip() for c in v.split(",") if c.strip()]
                    elif k == "MAX_HEIGHT":
                        try:
                            settings["max_height"] = int(v)
                        except ValueError:
                            pass
                    elif k == "CHANNEL_ROTATE_VIDEOS":
                        try:
                            settings["channel_rotate_videos"] = int(v)
                        except ValueError:
                            pass
                    elif k == "CHANNEL_ROTATE_MINUTES":
                        try:
                            settings["channel_rotate_minutes"] = int(v)
                        except ValueError:
                            pass
                    elif k == "HISTORY_SIZE":
                        try:
                            settings["history_size"] = int(v)
                        except ValueError:
                            pass
    except FileNotFoundError:
        pass
    except Exception as e:
        log(f"Failed to load preferences: {e}")

# ============================================================
# CEC Device Discovery
# ============================================================
def list_devices():
    try:
        lenv = dict(os.environ)
        lenv["CEC_ADAPTER"] = CEC_ADAPTER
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
            m = re.match(r'\s*[\d.]+\s+([^:]+):\s*(.*)', line)
            if m:
                devs.append({"type": m.group(1).strip(), "name": m.group(2).strip()})
        if not devs:
            devs.append({"type": "unknown", "name": "No CEC devices found"})
        return devs
    except Exception:
        return [{"type": "error", "name": "cec-client not available"}]

# ============================================================
# CEC Commands
# ============================================================
def cec_send(cmd):
    """Send a command to cec-client, return output."""
    with cec_lock:
        try:
            lenv = dict(os.environ)
            lenv["CEC_ADAPTER"] = CEC_ADAPTER
            p = subprocess.Popen(["cec-client", "-s", "-d", "1", "-o", CEC_NAME],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, env=lenv)
            try:
                out, _ = p.communicate(cmd + "\n", timeout=5)
            except Exception:
                p.kill()
                out = ""
            return out
        except Exception as e:
            debug(f"cec_send error: {e}")
            return ""

def cec_volume_up():
    cec_send("tx 15:44:41")  # User Control Pressed: Volume Up
    time.sleep(0.1)
    cec_send("tx 15:45:41")  # User Control Released: Volume Up

def cec_volume_down():
    cec_send("tx 15:44:42")
    time.sleep(0.1)
    cec_send("tx 15:45:42")

def cec_mute_toggle():
    cec_send("tx 15:44:43")
    time.sleep(0.1)
    cec_send("tx 15:45:43")

def cec_standby():
    """Send standby to TV (power off)."""
    cec_send("tx 10:36")  # Standby
    global power_on
    power_on = False

def cec_wakeup():
    """Wake up TV (power on)."""
    cec_send("tx 10:04:00")  # Image View On
    global power_on
    power_on = True

def set_volume_level(target_vol):
    """Set volume by sending relative volume up/down."""
    global vol
    with lock:
        diff = target_vol - vol
        if diff > 0:
            for _ in range(diff // STEP + (1 if diff % STEP else 0)):
                cec_volume_up()
        elif diff < 0:
            for _ in range((-diff) // STEP + (1 if (-diff) % STEP else 0)):
                cec_volume_down()
        vol = target_vol

# ============================================================
# CEC Traffic Listener
# ============================================================
def cec_listener():
    """Listen to CEC traffic and parse key presses."""
    global vol, mute, action, power_on, last_remote_activity
    debug("Starting CEC listener")
    lenv = dict(os.environ)
    lenv["CEC_ADAPTER"] = CEC_ADAPTER
    proc = subprocess.Popen(
        ["cec-client", "-d", "8", "-o", CEC_NAME],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, bufsize=1, env=lenv
    )
    # Configure as Audio System (addr 5), enable passthrough
    try:
        proc.stdin.write("p\n")  # scan devices
        proc.stdin.flush()
        time.sleep(1)
        proc.stdin.write("as\n")  # set as active source
        proc.stdin.flush()
    except Exception:
        pass

    for line in proc.stdout:
        if stop.is_set():
            break
        line = line.strip()
        if not line:
            continue
        if CEC_DEBUG or "TRAFFIC" in line:
            cec_traffic.append(line)
            if len(cec_traffic) > 100:
                cec_traffic.pop(0)
        debug(line)

        # Parse TRAFFIC lines for key presses
        if "TRAFFIC" in line and "44" in line:  # User Control Pressed
            # Format: TRAFFIC: [  1000]   >> 15:44:41
            m = re.search(r'>>\s*[\da-fA-F]+:44:([\da-fA-F]{2})', line)
            if m:
                operand = int(m.group(1), 16)
                action_name = KEY_MAP.get(operand) or user_keymap.get(operand)
                if action_name:
                    with lock:
                        last_remote_activity = time.time()
                        if action_name == "volume_up":
                            vol = min(100, vol + STEP)
                            action = None
                        elif action_name == "volume_down":
                            vol = max(0, vol - STEP)
                            action = None
                        elif action_name == "mute_toggle":
                            mute = not mute
                            action = None
                        else:
                            # These are returned once by /volume
                            action = action_name
                        save()
                        debug(f"CEC action: {action_name} (operand 0x{operand:02x})")

        # Parse power status
        if "power status" in line.lower():
            if "on" in line.lower():
                power_on = True
            elif "standby" in line.lower() or "off" in line.lower():
                power_on = False

        # Handle standby request from TV
        if "TRAFFIC" in line and "36" in line and ">>" in line:
            # TV sent standby - we should acknowledge
            debug("TV requested standby")

    proc.wait()

# ============================================================
# Auto-standby
# ============================================================
def auto_standby_check():
    global AUTO_STANDBY_MIN
    if AUTO_STANDBY_MIN <= 0:
        return
    idle = time.time() - last_remote_activity
    if idle >= AUTO_STANDBY_MIN * 60:
        log(f"Auto-standby after {AUTO_STANDBY_MIN} min idle")
        cec_standby()

# ============================================================
# HTTP Server
# ============================================================
class Handler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text, status=200):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            self._send_json({"ok": True, "cec_name": CEC_NAME, "power_on": power_on,
                            "vol": vol, "mute": mute, "adapter": CEC_ADAPTER})
            return

        if path == "/volume":
            with lock:
                a = action
                action = None  # clear after read
            self._send_json({"vol": vol, "mute": mute, "action": a})
            return

        if path == "/status":
            with lock:
                np = now_playing
            self._send_json({"now_playing": np, "vol": vol, "mute": mute,
                            "power_on": power_on, "settings": settings})
            return

        if path == "/devices":
            self._send_json({"devices": list_devices()})
            return

        if path == "/cec/traffic":
            self._send_json({"traffic": cec_traffic[-50:]})
            return

        if path == "/cec/keymap":
            all_keys = {**DEFAULT_KEY_MAP, **KEY_MAP, **user_keymap}
            self._send_json({"keymap": {hex(k): v for k, v in all_keys.items()}})
            return

        if path == "/settings":
            self._send_json(settings)
            return

        self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/volume/set":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            try:
                d = json.loads(body)
                target_vol = max(0, min(100, d.get("vol", vol)))
                target_mute = bool(d.get("mute", mute))
                with lock:
                    vol = target_vol
                    mute = target_mute
                set_volume_level(vol)
                save()
                self._send_json({"ok": True, "vol": vol, "mute": mute})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/track/next":
            with lock:
                action = "track_next"
            self._send_json({"ok": True})
            return

        if path == "/track/prev":
            with lock:
                action = "track_prev"
            self._send_json({"ok": True})
            return

        if path == "/play/pause":
            with lock:
                action = "play_pause"
            self._send_json({"ok": True})
            return

        if path == "/power/off":
            cec_standby()
            self._send_json({"ok": True})
            return

        if path == "/power/on":
            cec_wakeup()
            self._send_json({"ok": True})
            return

        if path == "/input/switch":
            # Switch TV input to this device (Active Source)
            cec_send("as")
            self._send_json({"ok": True})
            return

        if path == "/action/quality":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            try:
                d = json.loads(body)
                q = d.get("quality")
                if q:
                    settings["max_height"] = int(q)
                    save()
                    self._send_json({"ok": True, "quality": q})
                else:
                    self._send_json({"error": "quality required"}, 400)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/now-playing":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            try:
                d = json.loads(body)
                with lock:
                    global now_playing
                    now_playing = d
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/cec/keymap/add":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            try:
                d = json.loads(body)
                operand = int(d.get("operand", 0), 0)
                action_name = d.get("action")
                if action_name:
                    user_keymap[operand] = action_name
                    save()
                    self._send_json({"ok": True})
                else:
                    self._send_json({"error": "action required"}, 400)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/cec/keymap/remove":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            try:
                d = json.loads(body)
                operand = int(d.get("operand", 0), 0)
                if operand in user_keymap:
                    del user_keymap[operand]
                    save()
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        self._send_json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass

class ReuseTCPServer(HTTPServer):
    allow_reuse_address = True

# ============================================================
# Main
# ============================================================
def main():
    global vol, mute, power_on
    load()
    load_preferences_env()

    log(f"Starting CEC volume bridge on port {PORT} (CEC_NAME={CEC_NAME}, ADAPTER={CEC_ADAPTER})")

    # Start CEC listener thread
    listener_thread = threading.Thread(target=cec_listener, daemon=True)
    listener_thread.start()

    # Start HTTP server
    server = ReuseTCPServer((CEC_BIND_ADDR, PORT), Handler)
    log(f"HTTP server listening on {CEC_BIND_ADDR}:{PORT}")

    # Auto-standby timer
    def standby_timer():
        while not stop.is_set():
            time.sleep(30)
            auto_standby_check()

    standby_thread = threading.Thread(target=standby_timer, daemon=True)
    standby_thread.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        save()
        server.shutdown()
        log("CEC volume bridge stopped")

if __name__ == "__main__":
    main()