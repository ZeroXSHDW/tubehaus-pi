#!/usr/bin/env python3
# TubeHaus kiosk control dashboard server.
# Serves control-dashboard.html on :8766.
# Run: python3 control-server.py  (then open http://<pi-ip>:8766)
import http.server, os, socketserver

PORT = int(os.environ.get("CONTROL_PORT", "8766"))
HERE = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(HERE, "control-dashboard.html")

try:
    with open(HTML_PATH, "r") as _f:
        HTML_CONTENT = _f.read()
except Exception:
    HTML_CONTENT = "<html><body>Dashboard not found</body></html>"

HTML_BYTES = HTML_CONTENT.encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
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
