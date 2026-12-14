"""Versioned P4.1 service. Earlier application files are loaded read-only."""
from contextlib import closing
import argparse
from pathlib import Path
from threading import Thread

from formation import HERE, FormationMemory, JOURNEY, trace
from memory import now
from engine import ACTIONS
from server import App, Handler, compare, create_server


class FormationApp(App):
    def __init__(self, database=None, live=False):
        super().__init__(live=live)
        self.memory.close()
        self.memory = FormationMemory(database)
        self.counterfactual = {}
        self.contrast_attempted = False

    def start(self, week):
        with self.memory.lock:
            if self.running:
                raise ValueError("請等待本週推論完成。")
            memories = self.memory.advance(week)
            case = JOURNEY[week - 1]
            mode = "LIVE" if self.worker else "fixture"
            record = self.records[week] = dict(status="running", arm=None, week=week, mode=mode,
                                               started_at=now(), event=case["event"], facts=case["facts"])
            self.running = True

            def progress(arm):
                with self.memory.lock:
                    record["arm"] = arm

            def run():
                try:
                    if self.worker:
                        results = self.worker.run(week, memories, progress)
                    else:
                        results = compare(week, memories, progress=progress)
                    with self.memory.lock:
                        stamp = now()
                        for arm, result in results.items():
                            result.update(arm=arm, week=week, recorded_at=stamp)
                        record.update(status="complete", results=results, arm=None, recorded_at=stamp)
                        proposed = results["M"]["proposal"]
                        if proposed:
                            action = next(a.label for a in ACTIONS if a.id == proposed["action"])
                            self.memory.reflection(week, action, proposed["principles"], results["M"]["mode"])
                except Exception as exc:
                    with self.memory.lock:
                        detail = str(exc) if isinstance(exc, (RuntimeError, ValueError, OSError)) else type(exc).__name__
                        if "results" in record:
                            record["warning"] = f"提案已保留；反思紀錄失敗：{detail}"
                        else:
                            record.update(status="error", arm=None, recorded_at=now(), error=detail or type(exc).__name__)
                finally:
                    with self.memory.lock:
                        self.running = False

            self.thread = Thread(target=run, daemon=True)
            self.thread.start()

    def mutate(self, data):
        with self.memory.lock:
            op = data.get("operation")
            if op in ("revise", "contrast") and self.running:
                raise ValueError("請等待推論完成。")
            if op == "revise" and set(data) == {"operation", "id"} and type(data["id"]) is int:
                self.memory.revise(data["id"])
            elif op == "contrast" and set(data) == {"operation"}:
                self.contrast()
            else:
                super().mutate(data)
                if op in ("revoke", "clear", "reset"):
                    self.counterfactual.clear()
                if op == "reset":
                    self.contrast_attempted = False

    def contrast_blocker(self):
        if self.memory.week() != 4:
            return "請先到第四週。"
        if self.running:
            return "請等待本次推論完成。"
        if self.contrast_attempted:
            return "本次示範已執行過比較。"
        original = self.records.get(4, {}).get("results", {}).get("M", {})
        if not original.get("proposal"):
            return "需先完成第四週，且 M 組須產生有效提案。"
        memories = self.memory.retrieve(4)
        if [r["id"] for r in memories] != original["memory_ids"]:
            return "核准記憶已變更，無法與原提案配對。"
        if not any(r["kind"] == "correction" for r in memories):
            return "第四週開始前須核准第三週的更正記憶，且 M 組須使用該記憶。"
        return None

    def contrast(self):
        if reason := self.contrast_blocker():
            raise ValueError(reason)
        week = 4
        memories = self.memory.retrieve(week)
        excluded = [r["id"] for r in memories if r["kind"] == "correction"]
        retained = [r for r in memories if r["id"] not in excluded]
        self.running = True
        self.contrast_attempted = True
        self.counterfactual = {"status": "running", "excluded": excluded}

        def run():
            try:
                result = (self.worker.run(week, retained, lambda _: None) if self.worker
                          else compare(week, retained))["M"]
                with self.memory.lock:
                    result.update(arm="M-CF", week=week, recorded_at=now())
                    self.counterfactual.update(status="complete", record=result)
            except Exception as exc:
                with self.memory.lock:
                    detail = str(exc) if isinstance(exc, (RuntimeError, ValueError, OSError)) else type(exc).__name__
                    self.counterfactual.update(status="error", error=f"探索性比較失敗：{detail}")
            finally:
                with self.memory.lock:
                    self.running = False

        self.thread = Thread(target=run, daemon=True)
        self.thread.start()

    def state(self):
        with self.memory.lock:
            state = super().state()
            state["traces"] = {week: trace(state, int(week)) for week in state["records"]}
            state["counterfactual"] = dict(self.counterfactual)
            state["contrast_blocker"] = self.contrast_blocker()
            return state


class FormationHandler(Handler):
    def permitted(self, mutation=False):
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        allowed = {f"127.0.0.1:{self.server.server_port}"}
        if self.server.server_port == 8776:
            allowed.add("127.0.0.1:18776")
        if (len(hosts) == 1 and hosts[0] in allowed
                and (origins == [f"http://{hosts[0]}"] or (not mutation and not origins))):
            return True
        self.json(403, {"error": "僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if self.path in ("/", "/formation.js", "/formation.css", "/p40.js", "/p40.css"):
            if not self.permitted():
                return
            assets = {"/": ("index.html", "text/html"), "/formation.js": ("formation.js", "text/javascript"),
                      "/formation.css": ("formation.css", "text/css"), "/p40.js": ("app.js", "text/javascript"),
                      "/p40.css": ("app.css", "text/css")}
            from formation import PRIOR
            name, media = assets[self.path]
            directory = PRIOR if self.path.startswith("/p40.") else HERE
            self.reply(200, (directory / name).read_bytes(), media)
        else:
            super().do_GET()


def serve(app, port=8776):
    service = create_server(app, port)
    service.RequestHandlerClass = FormationHandler
    return service


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--database", type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    with closing(FormationApp(args.database, args.live)) as app, serve(app) as server:
        print("P4.1 http://127.0.0.1:8776/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
