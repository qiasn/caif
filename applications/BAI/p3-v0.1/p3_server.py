"""Loopback-only, simulation-only P3 web service using the standard library."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path

from simulator import FixtureEngine, SCENARIOS, Simulator

HERE = Path(__file__).resolve().parent
ASSETS = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, content, media):
        self.send_response(code)
        self.send_header("Content-Type", f"{media}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def json(self, code, value):
        self.reply(code, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def permitted(self):
        port = self.server.server_port
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 8770:
            # SSH forwards the browser's HTTP Host without rewriting its port.
            allowed_hosts.add("127.0.0.1:18770")
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        if (len(hosts) == 1 and hosts[0] in allowed_hosts
                and (not origins or origins == [f"http://{hosts[0]}"])):
            return True
        self.json(403, {"error": "僅供同源本機存取。"})
        return False

    def do_GET(self):
        if not self.permitted():
            return
        if self.path == "/api/state":
            self.json(200, {
                "source": self.server.simulator.source, "model_inference": False,
                "families": [{"id": key, "title": value.event.title, "detail": value.event.detail}
                             for key, value in SCENARIOS.items()],
                "log": self.server.simulator.log,
            })
        elif self.path in ASSETS:
            name, media = ASSETS[self.path]
            self.reply(200, (HERE / name).read_bytes(), media)
        else:
            self.json(404, {"error": "找不到頁面。"})

    def do_POST(self):
        if not self.permitted():
            return
        sim = self.server.simulator
        if self.path not in ("/api/trigger", "/api/replay"):
            self.json(404, {"error": "找不到頁面。"})
            return
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or self.headers.get("Transfer-Encoding")
                    or self.headers.get_content_type() != "application/json"):
                raise ValueError
            size = int(lengths[0])
            if not 1 <= size <= 256:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
            if self.path == "/api/trigger" and set(data) == {"family"}:
                record = sim.trigger(data["family"])
            elif self.path == "/api/replay" and set(data) == {"record_id"}:
                record = sim.replay(data["record_id"])
            else:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            self.json(400, {"error": "無效的模擬事件或重播識別碼。"})
            return
        self.json(200, record)


def create_server(port):
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.simulator = Simulator(FixtureEngine(), "fixture")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args()
    with create_server(args.port) as server:
        print(f"P3 http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
