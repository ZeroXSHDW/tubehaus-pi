#!/usr/bin/env python3
# TubeHaus kiosk control dashboard server.
# Canonical copy: deploy/config/control-server.py in the repo — the installer
# deploys it (and control-dashboard.html) to ~/; edit here, then copy both over.
# Serves control-dashboard.html on :8766.
# Run: python3 control-server.py  (then open http://<pi-ip>:8766)
# Also proxies the kiosk hub profile (GET/POST /hub-profile) to the TubeHaus
# server server-side, so the dashboard page (another origin) can set it
# without tripping TubeHaus's cross-site POST guard. Point it at your
# TubeHaus origin with TUBEHAUS_ORIGIN (default http://127.0.0.1:8080).
import http.server, json, os, signal, socketserver, time, urllib.error, urllib.request

PORT = int(os.environ.get("CONTROL_PORT", "8766"))
TH_ORIGIN = os.environ.get("TUBEHAUS_ORIGIN", "http://127.0.0.1:8080").rstrip("/")
HERE = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(HERE, "control-dashboard.html")

try:
    with open(HTML_PATH, "r") as _f:
        HTML_CONTENT = _f.read()
except Exception as e:
    print("control-server: failed to read dashboard HTML: %s" % e, flush=True)
    HTML_CONTENT = "<html><body>Dashboard not found</body></html>"

HTML_BYTES = HTML_CONTENT.encode("utf-8")


def log(msg):
    print("[control-server %s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def _th(path, method="GET", body=None, retries=3, base_delay=500):
    """One server-side call to TubeHaus. Returns (status, bytes).

    Retries on 5xx and network errors with exponential backoff + jitter so a
    briefly-unavailable TubeHaus does not break the dashboard."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(TH_ORIGIN + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < retries:
                delay = base_delay * (2 ** (attempt - 1)) / 1000.0 + __import__("random").uniform(0, 0.3)
                log("TubeHaus HTTP %d on %s %s, retrying in %.2fs (attempt %d/%d)" % (e.code, method, path, delay, attempt, retries))
                time.sleep(delay)
                continue
            return e.code, e.read()
        except Exception as e:
            if attempt < retries:
                delay = base_delay * (2 ** (attempt - 1)) / 1000.0 + __import__("random").uniform(0, 0.3)
                log("TubeHaus %s %s failed: %s, retrying in %.2fs (attempt %d/%d)" % (method, path, repr(e)[:80], delay, attempt, retries))
                time.sleep(delay)
                continue
            return 502, b'{"error": "TubeHaus unreachable"}'
    return 502, b'{"error": "TubeHaus unreachable"}'


class Handler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/hub-profile":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}")
            except Exception as e:
                log("POST /hub-profile: bad JSON: %s" % repr(e)[:80])
                data = {}
            prof = data.get("profile") if isinstance(data, dict) else None
            if not isinstance(prof, str):
                self._send_json(400, b'{"error": "profile missing"}')
                return
            status, body = _th("/api/p/yt/hub/profile", "POST", {"profile": prof})
            self._send_json(status, body)
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        if self.path == "/hub-profile":
            status, body = _th("/api/p/yt/hub/profile")
            self._send_json(status, body)
            return
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')
            return
        if self.path in ("/", "/index.html", "/control"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(HTML_BYTES)))
            self.end_headers()
            self.wfile.write(HTML_BYTES)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *a):
        pass


class ReuseTCPServer(socketserver.TCPServer):
    allow_reuse_address = True
    shutdown_requested = False


if __name__ == "__main__":
    httpd = ReuseTCPServer(("0.0.0.0", PORT), Handler)
    httpd.socket.settimeout(1.0)  # accept() returns periodically so signals are handled

    def handle_signal(signum, frame):
        log("received signal %d, shutting down" % signum)
        httpd.shutdown_requested = True

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    log("control dashboard on http://0.0.0.0:%d" % PORT)
    while not httpd.shutdown_requested:
        httpd.handle_request()
    log("control dashboard stopped")
