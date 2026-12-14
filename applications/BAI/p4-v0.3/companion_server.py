"""Owner-triggered guided demonstration, with in-memory session state."""
import argparse
import base64
from contextlib import closing
import json
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Thread
import time

from companionship import ACTION_LABELS, EPISODES, NEW_ACTIONS, TRIGGERS, authorization, evaluate, permission
from formation import trace
from continuous_memory import ContinuousMemory, end_of_story, event
from checkpoints import CONFIG, Checkpoint, result_key
from memory import now
from p41_server import FormationApp
from server import Handler, Worker, create_server

from pathlib import Path
HERE = Path(__file__).resolve().parent


class CompanionWorker(Worker):
    def _start(self):
        self.errors = TemporaryFile()
        try:
            process = subprocess.Popen([sys.executable, "-B", str(HERE / "companion_worker.py")],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
                                       text=True, encoding="utf-8")
        except OSError:
            self.errors.close()
            raise
        self.process = process
        self.messages = Queue()

        def read():
            try:
                for line in process.stdout:
                    self.messages.put(line)
            finally:
                self.messages.put(None)

        self.reader = Thread(target=read, daemon=True)
        self.reader.start()
        self.error_offset = 0

    def run(self, week, memories, progress, permissions=()):
        timings = {}
        try:
            if self.process is None:
                self._start()
            self.process.stdin.write(json.dumps(dict(week=week, memories=memories, permissions=permissions),
                                                ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                line = self.messages.get(timeout=max(0, deadline - time.monotonic()))
                if line is None:
                    raise RuntimeError(self._diagnostics(lambda _: None) or "本機推論程序終止。")
                data = json.loads(line)
                if "results" in data:
                    results = data["results"]
                    for result in results.values():
                        result["runtime_timings"] = timings
                    return results
                if "timings" in data:
                    timings.update(data["timings"])
                if data.get("stage") == "checking":
                    progress("checking")
                if "arm" in data:
                    progress(data["arm"])
            raise Empty
        except Empty as exc:
            self.close()
            raise RuntimeError("本機推論逾時。") from exc
        except (OSError, ValueError, RuntimeError):
            self.close()
            raise


class CompanionApp(FormationApp):
    def __init__(self, live=False, checkpoint=None):
        super().__init__()
        self.memory.close()
        self.memory = ContinuousMemory()
        self.worker = CompanionWorker() if live else None
        self.week = 0
        self.permissions = []
        self.storage_decisions = {}
        self.contact_choice = None
        self.checkpoint = Checkpoint(checkpoint) if checkpoint else None
        self.checkpoint_message = "尚未啟用本機進度檔。"
        self.checkpoint_blocked = False
        if self.checkpoint:
            try:
                self.resume()
            except (ValueError, OSError) as exc:
                self.checkpoint_message = str(exc)
                self.checkpoint_blocked = True

    def mode(self):
        return "LIVE" if self.worker else "fixture"

    def save(self):
        if not self.checkpoint or self.checkpoint_blocked:
            raise ValueError(self.checkpoint_message)
        if self.running:
            raise ValueError("請等待本週計算完成再儲存。")
        state = {key: getattr(self, key) for key in (
            "week", "records", "permissions", "storage_decisions", "contact_choice",
            "counterfactual", "contrast_attempted")}
        self.checkpoint.save(dict(state, config=CONFIG, mode=self.mode(),
                                  memory=base64.b64encode(self.memory.db.serialize()).decode("ascii")))
        self.checkpoint_message = "目前進度已儲存在此電腦。"

    def resume(self):
        if not self.checkpoint or self.checkpoint_blocked:
            raise ValueError(self.checkpoint_message)
        if self.running:
            raise ValueError("請等待本週計算完成。")
        loaded = self.checkpoint.load(self.mode())
        if loaded is None:
            self.checkpoint_message = "尚無已儲存的進度。"
            return
        self.memory.db.deserialize(loaded["memory"])
        self.memory.db.execute("PRAGMA secure_delete=ON")
        self.memory.selected.clear()
        for key in ("week", "permissions", "contact_choice", "counterfactual", "contrast_attempted"):
            setattr(self, key, loaded[key])
        self.records = {int(k): v for k,v in loaded["records"].items()}
        self.storage_decisions = {int(k):v for k,v in loaded["storage_decisions"].items()}
        self.memory.sync_clock(max(self.records, default=0))
        self.checkpoint_message = "已繼續上次進度，保留原有建議。"

    def autosave(self):
        if self.checkpoint and not self.checkpoint_blocked:
            try:
                self.save()
            except Exception as exc:
                self.checkpoint_message = f"無法儲存進度：{exc}。先前的進度檔未更換。"

    def watch_result(self, week, memories, permissions, contrast=False):
        finished = self.thread
        def complete():
            finished.join()
            with self.memory.lock:
                if self.thread is not finished or self.week != week:
                    return
                saved = self.counterfactual if contrast else self.records.get(week, {})
                results = {"M-CF":saved["record"]} if contrast and "record" in saved else saved.get("results", {})
                for arm, result in results.items():
                    result["inference_key"] = result_key(arm, self.episode(week), result, memories, permissions)
                self.autosave()
        self.checkpoint_thread = Thread(target=complete, daemon=True)
        self.checkpoint_thread.start()

    def close(self):
        if hasattr(self, "checkpoint_thread"):
            self.checkpoint_thread.join()
        super().close()
        if self.checkpoint:
            self.checkpoint.close()

    def episode(self, week):
        item = event(week)
        return {k:item[k] for k in ("id", "title", "date", "event", "facts")}

    def present(self):
        if self.running or self.week >= end_of_story() or (self.week and self.week not in self.records):
            raise ValueError("請先完成本週。")
        if self.week == 4 and self.contact_choice is None:
            raise ValueError("請先選擇是否同意第五週一次簡短關心。")
        self.week += 1
        if self.week <= 4:
            self.permissions.append(permission("respond", "active", self.week, "本人參與本週故事對話", self.week + 1))
        elif TRIGGERS.get(self.week) == "refusal":
            self.permissions.extend((permission("follow_up", "revoked", self.week, "本人明確要求不要主動提醒"),
                                     permission("respond", "active", self.week, "僅簡短確認本人界線", self.week + 1)))
        elif TRIGGERS.get(self.week) == "request":
            self.permissions.append(permission("respond", "active", self.week, "本人主動請求檢視職缺", self.week + 1))

    def recommend(self):
        week = self.week
        if not week or self.running or week in self.records:
            raise ValueError("本週沒有可開始的推論。")
        if week <= 4:
            self.start(week)
            chosen = set(self.memory.selected[week])
            selected = [m for m in self.memory.state()["memories"] if m["id"] in chosen]
            self.watch_result(week, selected, list(self.permissions))
            return
        selected = self.memory.advance(week)
        history = [dict(row) for row in self.permissions]
        current, consent = authorization(week, history)
        memories = selected if consent.permitted_actions else []
        record = self.records[week] = dict(self.episode(week), week=week, status="running", arm=None,
            mode="LIVE" if self.worker else "fixture", started_at=now(), consent=current,
            candidate_actions=[a.id for a in NEW_ACTIONS] + ["none"],
            permitted_simulation_actions=consent.permitted_actions, relevant_memory_ids=[m["id"] for m in memories])
        self.running = True

        def progress(arm):
            with self.memory.lock:
                record["arm"] = arm

        def run():
            try:
                results = (self.worker.run(week, memories, progress, history) if self.worker
                           else evaluate(week, memories, history, progress=progress, stage=progress))
                with self.memory.lock:
                    stamp = now()
                    for arm, result in results.items():
                        result.update(arm=arm, week=week, recorded_at=stamp, external_action=False)
                    record.update(status="complete", results=results, arm=None, recorded_at=stamp)
                    proposed = results["M"]["proposal"]
                    if proposed and results["M"]["gate"]["status"] in ("simulation_allowed", "no_action"):
                        self.memory.reflection(week, ACTION_LABELS[proposed["action"]],
                                               proposed["principles"], results["M"]["mode"])
            except (RuntimeError, ValueError, OSError) as exc:
                with self.memory.lock:
                    record.update(status="error", error=str(exc), arm=None)
            finally:
                with self.memory.lock:
                    self.running = False

        self.thread = Thread(target=run, daemon=True)
        self.thread.start()
        self.watch_result(week, memories, history)

    def mutate(self, data):
        if not self.running and hasattr(self, "checkpoint_thread"):
            self.checkpoint_thread.join()
        with self.memory.lock:
            op = data.get("operation")
            if op in ("save", "resume") and set(data) == {"operation"}:
                (self.save if op == "save" else self.resume)()
                return
            if self.checkpoint_blocked:
                raise ValueError(self.checkpoint_message)
            if op == "recommend" and set(data) == {"operation"}:
                self.recommend()
                return
            if self.running:
                raise ValueError("請等待本週完成。")
            if op == "next" and set(data) == {"operation"}:
                self.present()
            elif op == "contact" and set(data) == {"operation", "allow"} and type(data["allow"]) is bool:
                if self.week != 4 or 4 not in self.records or self.contact_choice is not None:
                    raise ValueError("本週無法設定這項同意。")
                self.contact_choice = data["allow"]
                self.permissions.append(permission("follow_up", "active" if data["allow"] else "revoked",
                                                   5, "本人選擇是否接受第五週一次關心", 6))
            elif op == "storage" and set(data) == {"operation", "id", "allow"} and type(data["id"]) is int and type(data["allow"]) is bool:
                row = next((m for m in self.memory.state()["memories"] if m["id"] == data["id"]), None)
                if not row or row["week"] != self.week or row["kind"] == "reflection":
                    raise ValueError("僅可審核本週的本人資訊。")
                self.memory.review(row["id"], "approve" if data["allow"] else "reject")
                self.storage_decisions[row["id"]] = permission("store", "active" if data["allow"] else "revoked",
                                                                self.week, "本人對此項資訊的選擇")
            elif op in ("revise", "feedback", "approve", "reject", "contrast"):
                if self.memory.week() != self.week:
                    raise ValueError("請在原週次完成記憶審核。")
                if op == "approve" and type(data.get("id")) is int:
                    row = next((m for m in self.memory.state()["memories"] if m["id"] == data["id"]), None)
                    if row and row["kind"] != "reflection":
                        self.mutate({"operation":"storage", "id":row["id"], "allow":True})
                        return
                super().mutate(data)
                if op == "contrast":
                    selected = [m for m in self.memory.retrieve(4) if m["id"] not in self.counterfactual["excluded"]]
                    self.watch_result(4, selected, list(self.permissions), contrast=True)
                    return
            elif op in ("reset", "revoke"):
                if op == "revoke" and set(data) == {"operation", "id"} and type(data["id"]) is int:
                    identifier = data["id"]
                    self.memory.review(identifier, "revoke")
                    for entry in self.records.values():
                        results = entry.get("results", {})
                        if identifier in results.get("M", {}).get("memory_ids", []):
                            results["M"] = {"mode":entry["mode"], "proposal":None, "raw":None,
                                            "memory_ids":[], "error":"記憶已撤回，相關建議不再顯示。",
                                            "gate":{"status":"blocked", "reason":"回放內容已撤下。"}}
                    self.counterfactual.clear()
                else:
                    super().mutate(data)
                if op == "reset":
                    self.week = 0
                    self.permissions.clear()
                    self.storage_decisions.clear()
                    self.contact_choice = None
                elif data.get("id") in self.storage_decisions:
                    self.storage_decisions[data["id"]] = permission("store", "revoked", self.week, "本人撤回")
            else:
                raise ValueError("這個操作目前無法使用。")
            self.autosave()

    def state(self):
        with self.memory.lock:
            data = self.memory.state()
            records = {str(k): v for k,v in self.records.items()}
            data.update(records=records, mode=self.mode(), running=self.running,
                        counterfactual=self.counterfactual, actions=ACTION_LABELS,
                        traces={key: trace({"records":records, "memories":data["memories"]}, int(key))
                                for key in records})
            data["contrast_blocker"] = self.contrast_blocker()
            week = self.week
            status = records.get(str(week), {}).get("status")
            phase = ("not_started" if not week else "event_presented" if status is None else
                     "running" if status == "running" else
                     "permission_required" if week == 4 and self.contact_choice is None else
                     "completed" if week == end_of_story() else "ready")
            permissions = []
            for row in self.permissions:
                entry = dict(row)
                entry["effective_date"] = self.episode(row["effective_week"])["date"]
                end = row["expires_before_week"]
                entry["expires_date"] = self.episode(end)["date"] if end and end <= end_of_story() else None
                permissions.append(entry)
            if week:
                permissions.append(dict(scope="disclose", status="revoked", source="模擬預設：未授權提供資料給第三方",
                                        effective_week=1, effective_date=self.episode(1)["date"], expires_date=None))
            for identifier, row in self.storage_decisions.items():
                permissions.append(dict(row, memory_id=identifier, effective_date=self.episode(row["effective_week"])["date"],
                                        expires_date=None))
            data.update(week=week, phase=phase, total_weeks=end_of_story(), timeline=[self.episode(i) for i in range(1, week + 1)],
                        permissions=permissions, labels=ACTION_LABELS, simulation_only=True,
                        checkpoint={"enabled":self.checkpoint is not None, "blocked":self.checkpoint_blocked,
                                    "message":self.checkpoint_message}, configuration=CONFIG)
            if week != 4:
                data["contrast_blocker"] = "僅第四週可進行這項比較。"
            return json.loads(json.dumps(data, ensure_ascii=False))


class CompanionHandler(Handler):
    def permitted(self, mutation=False):
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}"}
        if port == 8777:
            allowed.add("127.0.0.1:18777")
        if len(hosts) == 1 and hosts[0] in allowed and (origins == [f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403, {"error": "僅接受同源本機存取。"})
        return False

    def do_GET(self):
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/app.css": ("app.css", "text/css")}
        if self.path in assets:
            if self.permitted():
                file, mime = assets[self.path]
                self.reply(200, (HERE / file).read_bytes(), mime)
        else:
            super().do_GET()


def serve(app, port=8777):
    service = create_server(app, port)
    service.RequestHandlerClass = CompanionHandler
    return service


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--checkpoint", type=Path)
    args = parser.parse_args()
    with closing(CompanionApp(args.live, args.checkpoint)) as app, serve(app) as server:
        print("P4.2 http://127.0.0.1:8777/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
