"""P3.1 usability revision, loopback-only."""
import argparse
from http.server import ThreadingHTTPServer
import json
import math
import time

from p321_jobs import Jobs, LiveWorker, fixture
from p3_server import ASSETS as OLD_ASSETS, Handler as BaseHandler

ASSETS = {path: asset for path, asset in OLD_ASSETS.items() if path != "/app.js"}
ASSETS["/experiment.js"] = ("experiment.js", "text/javascript")
from p321_comparison import HERE
from p321_bank import SCENARIOS


class Handler(BaseHandler):
    def permitted(self):
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 8773:
            allowed.add("127.0.0.1:18773")
        if len(hosts) == 1 and hosts[0] in allowed and (not origins or origins == [f"http://{hosts[0]}"]):
            return True
        self.json(403, {"error": "僅供同源本機存取。"})
        return False

    def do_GET(self):
        started = time.monotonic()
        if not self.permitted():
            return
        jobs = self.server.jobs
        if self.path == "/api/state":
            with jobs.lock:
                ids = list(jobs.entries)
            self.json(200, {"mode": jobs.mode, "families": [
                {"id": key, "title": s.event.title, "description": s.event.detail}
                for key, s in SCENARIOS.items()], "log": [jobs.get(n) for n in ids]})
        elif self.path.startswith("/api/job/"):
            try:
                identifier = int(self.path.removeprefix("/api/job/"))
                record = jobs.get(identifier)
            except (ValueError, KeyError):
                self.json(404, {"error": "找不到事件紀錄。"})
                return
            self.json(200, record)
            jobs.metric(identifier, "poll_http_seconds", time.monotonic() - started)
        elif self.path in ASSETS:
            name, media = ASSETS[self.path]
            self.reply(200, (HERE / name).read_bytes(), media)
        else:
            self.json(404, {"error": "找不到頁面。"})

    def do_POST(self):
        started = time.monotonic()
        if not self.permitted():
            return
        jobs = self.server.jobs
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
            if self.path == "/api/start":
                identifier = jobs.start(data)
                self.json(202, {"id": identifier})
                jobs.metric(identifier, "started_http_seconds", time.monotonic() - started)
                return
            identifier = data.get("id")
            if type(identifier) is not int:
                raise ValueError
            if self.path == "/api/cancel" and set(data) == {"id"}:
                jobs.cancel(identifier)
            elif self.path == "/api/rendered" and set(data) == {"id", "seconds"}:
                value = data["seconds"]
                if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 3600:
                    raise ValueError
                jobs.metric(identifier, "gui_seconds", value)
            else:
                raise ValueError
        except RuntimeError as exc:
            self.json(409, {"error": str(exc)})
        except (ValueError, KeyError, TypeError):
            self.json(400, {"error": "無效的模擬要求。"})
        else:
            self.json(200, {"id": identifier})


class Server(ThreadingHTTPServer):
    def server_close(self):
        if hasattr(self, "jobs"):
            self.jobs.close()
        super().server_close()


def create_server(port=8773, use_live=False, runner=None):
    server = Server(("127.0.0.1", port), Handler)
    server.jobs = Jobs(runner or (LiveWorker() if use_live else fixture), "live" if use_live else "fixture")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8773)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    with create_server(args.port, args.live) as server:
        print(f"P3.2.1 development http://127.0.0.1:{server.server_port}/ · {server.jobs.mode}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
