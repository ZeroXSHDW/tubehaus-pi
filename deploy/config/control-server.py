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
import http.server, json, os, socketserver, urllib.error, urllib.request

PORT = int(os.environ.get("CONTROL_PORT", "8766"))
TH_ORIGIN = os.environ.get("TUBEHAUS_ORIGIN", "http://127.0.0.1:8080").rstrip("/")
HERE = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(HERE, "control-dashboard.html")

try:
    with open(HTML_PATH, "r") as _f:
        HTML_CONTENT = _f.read()
except Exception:
    HTML_CONTENT = "<html><body>Dashboard not found</body></html>"

HTML_BYTES = HTML_CONTENT.encode("utf-8")


def _th(path, method="GET", body=None):
    """One server-side call to TubeHaus. Returns (status, bytes)."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(TH_ORIGIN + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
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
            except Exception:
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


if __name__ == "__main__":
    with ReuseTCPServer(("0.0.0.0", PORT), Handler) as httpd:
        print("control dashboard on http://0.0.0.0:%d" % PORT)
        httpd.serve_forever()
