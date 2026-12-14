"""Local-only P4 web service and single persistent inference subprocess."""
import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Empty
import subprocess
import sys
from threading import Thread
import time

from engine import ACTIONS, compare, JOURNEY
from lite_jobs import LiveWorker
from p3_server import Handler as BaseHandler
from memory import Memory

HERE = Path(__file__).resolve().parent


class Worker(LiveWorker):
    def _start(self):
        # Use the existing worker transport with a P4-specific message loop.
        from queue import Queue
        from tempfile import TemporaryFile
        self.errors = TemporaryFile()
        try:
            self.process = subprocess.Popen([sys.executable, "-B", str(HERE / "worker.py")],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=self.errors, text=True, encoding="utf-8")
        except OSError:
            self.errors.close()
            raise
        self.messages = Queue()

        def read():
            for line in self.process.stdout:
                self.messages.put(line)
            self.messages.put(None)

        self.reader = Thread(target=read, daemon=True)
        self.reader.start()
        self.error_offset = 0

    def run(self, week, memories, progress):
        try:
            if self.process is None:
                self._start()
            self.process.stdin.write(json.dumps(dict(week=week, memories=memories), ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            deadline = time.monotonic() + self.timeout
            while True:
                line = self.messages.get(timeout=max(0, deadline-time.monotonic()))
                if line is None:
                    raise RuntimeError(self._diagnostics(lambda _: None) or "本機推論程序終止。")
                result = json.loads(line)
                if "results" in result:
                    return result["results"]
                if "arm" in result:
                    progress(result["arm"])
        except Empty as exc:
            self.close()
            raise RuntimeError("本機推論逾時。") from exc
        except (OSError, ValueError, RuntimeError):
            self.close()
            raise


class App:
    def __init__(self, database=None, live=False):
        self.memory = Memory(database)
        self.worker = Worker() if live else None
        self.records = {}
        self.running = False
        self.thread = None

    def start(self, week):
        with self.memory.lock:
            if self.running:
                raise ValueError("請等待本週推論完成。")
            memories = self.memory.advance(week)
            record = self.records[week] = {"status": "running", "arm": None, "event": JOURNEY[week-1]["event"],
                                           "facts": JOURNEY[week-1]["facts"]}
            self.running = True

            def progress(arm):
                with self.memory.lock:
                    record["arm"] = arm

            def run():
                try:
                    compute = self.worker.run if self.worker else lambda w, m, p: compare(w, m, progress=p)
                    results = compute(week, memories, progress)
                    with self.memory.lock:
                        proposed = results["M"]["proposal"]
                        if proposed:
                            action = next(a.label for a in ACTIONS if a.id == proposed["action"])
                            self.memory.reflection(week, action, proposed["principles"], results["M"]["mode"])
                        record.update(status="complete", results=results, arm=None)
                except Exception:
                    with self.memory.lock:
                        record.update(status="error", error="推論或反思紀錄失敗。", arm=None)
                finally:
                    with self.memory.lock:
                        self.running = False

            self.thread = Thread(target=run, daemon=True)
            self.thread.start()

    def mutate(self, data):
        with self.memory.lock:
            operation = data.get("operation")
            if operation == "start" and set(data) == {"operation", "week"}:
                self.start(data["week"])
            elif self.running:
                raise ValueError("推論期間無法變更記憶。")
            elif operation in ("reset", "clear") and set(data) == {"operation"}:
                self.memory.clear(reset=operation == "reset")
                self.records.clear()  # Raw historical outputs may contain retired content.
            elif operation == "feedback" and set(data) == {"operation", "choice"} and isinstance(data["choice"], str):
                self.memory.feedback(data["choice"])
            elif operation in ("approve", "reject", "revoke") and set(data) == {"operation", "id"} and type(data["id"]) is int:
                self.memory.review(data["id"], operation)
                if operation == "revoke":
                    self.records.clear()
            else:
                raise ValueError("無效的操作。")

    def state(self):
        with self.memory.lock:
            state = self.memory.state()
            state.update(timeline=[c["title"] for c in JOURNEY],
                         event=JOURNEY[state["week"]-1]["event"] if state["week"] else None,
                         facts=JOURNEY[state["week"]-1]["facts"] if state["week"] else None,
                         actions={a.id: a.label for a in ACTIONS},
                         mode="LIVE" if self.worker else "fixture", running=self.running,
                         records=dict(self.records))
            return json.loads(json.dumps(state, ensure_ascii=False))

    def close(self):
        if self.thread:
            self.thread.join()
        if self.worker:
            self.worker.close()
        self.memory.close()


class Handler(BaseHandler):
    def permitted(self, mutation=False):
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        allowed = {f"127.0.0.1:{port}"}
        if port == 8775:
            allowed.add("127.0.0.1:18775")
        if (len(hosts) == 1 and hosts[0] in allowed
                and (origins == [f"http://{hosts[0]}"] or (not mutation and not origins))):
            return True
        self.json(403, {"error": "僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if not self.permitted():
            return
        if self.path == "/api/state":
            self.json(200, self.server.app.state())
            return
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/app.css": ("app.css", "text/css")}
        if self.path in assets:
            name, media = assets[self.path]
            self.reply(200, (HERE / name).read_bytes(), media)
        else:
            self.json(404, {"error": "找不到頁面。"})

    def do_POST(self):
        if not self.permitted(mutation=True):
            return
        if self.path != "/api/change":
            self.json(404, {"error": "找不到操作。"})
            return
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or self.headers.get("Transfer-Encoding")
                    or self.headers.get_content_type() != "application/json"
                    or not 1 <= int(lengths[0]) <= 256):
                raise ValueError("無效的要求。")
            data = json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(data, dict):
                raise ValueError("無效的要求。")
            self.server.app.mutate(data)
        except ValueError as exc:
            self.json(400, {"error": str(exc)})
        else:
            self.json(200, {"ok": True})


def create_server(app, port=8775):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.app = app
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    with closing(App(args.database, args.live)) as app, create_server(app) as server:
        print("P4.0 http://127.0.0.1:8775/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
