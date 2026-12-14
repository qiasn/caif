"""Loopback-only Week 8 workflow with dedicated P4.3 save and resume."""
import argparse
from contextlib import closing
from dataclasses import asdict
from http.server import ThreadingHTTPServer
import json
import sqlite3
from pathlib import Path
import subprocess
import sys
from threading import RLock, Thread
from tempfile import TemporaryFile

from governance import HERE, digest, event, package, run
from checkpoints import encode
from governance_session import Session, import_memory
from companion_server import CompanionHandler
from companionship import ACTION_LABELS

FINGERPRINT = digest(encode({name:digest((HERE/name).read_bytes()) for name in
                            ("governance.py","governance_session.py","governed_worker.py")}))

LEGACY_FINGERPRINT = "5ac7274d82202ace900e6316c163a176c1d81b26fedbac3043291b95f4e4546b"


class App:
    def __init__(self, live=False, source=None, checkpoint=None):
        if source and checkpoint and source.resolve() == checkpoint.resolve():
            raise ValueError("P4.3 必須使用另一個進度檔。")
        self.mode = "LIVE" if live else "fixture"
        self.memory, self.memory_audit = import_memory(source, with_audit=True) if source else ([], [])
        self.store = Session(checkpoint) if checkpoint else None
        inputs = [event(8), [asdict(r) for r in self.memory]]
        self.hash = digest(encode([FINGERPRINT,*inputs]))
        self.legacy_hash = digest(encode([LEGACY_FINGERPRINT,*inputs]))
        current = package(self.memory)
        self.retrieval_audit = {"registry":current["registry"], "edges":current["edges"], "memory":self.memory_audit}
        self.record = None
        self.error = None
        self.stage = None
        self.thread = None
        self.lock = RLock()
        self.worker = None
        if self.store:
            try:
                self.record = self.store.load_local(self.mode,self.hash,self.legacy_hash)
            except BaseException:
                self.store.close()
                raise

    def state(self):
        with self.lock:
            return dict(mode=self.mode,event=event(8),record=self.record,error=self.error,stage=self.stage,
                        checkpoint=bool(self.store),memory_count=len(self.memory),labels=ACTION_LABELS,
                        retrieval_audit=self.retrieval_audit)

    def compare_live(self):
        with TemporaryFile() as stderr:
            self.worker = subprocess.Popen([sys.executable,"-B",str(HERE/"governed_worker.py")],
                                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,
                                           text=True,encoding="utf-8")
            proc = self.worker
            try:
                # One pair only. The loader and adapter are reused by S and M.
                out,_ = proc.communicate(json.dumps([asdict(r) for r in self.memory],ensure_ascii=False)+"\n",
                                         timeout=180)
                if proc.returncode:
                    stderr.seek(0)
                    lines = stderr.read().decode(errors="replace").splitlines()
                    raise RuntimeError(next((s for s in reversed(lines) if s.startswith(("RuntimeError:","ValueError:"))),
                                            "本機推論失敗。"))
                return next(json.loads(s)["record"] for s in out.splitlines() if '"record"' in s)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                self.worker = None

    def mutate(self, payload):
        with self.lock:
            if set(payload) != {"operation"} or self.stage:
                raise ValueError("請等待本次操作完成。")
            operation = payload["operation"]
            if operation == "save" and self.store and self.record:
                self.store.save_local(self.mode,self.hash,self.record)
            elif operation == "resume" and self.store:
                self.record = self.store.load_local(self.mode,self.hash,self.legacy_hash)
            elif operation == "run" and self.record is None:
                self.error = None
                self.stage = "正在準備與產生 S/M 建議，請稍候。"
                def perform():
                    try:
                        record = self.compare_live() if self.mode == "LIVE" else run(self.memory)
                        with self.lock:
                            self.record = record
                            if self.store:
                                self.store.save_local(self.mode,self.hash,record)
                    except Exception as exc:
                        with self.lock:
                            self.error = str(exc) or "推論或儲存未完成。"
                    finally:
                        with self.lock:
                            self.stage = None
                self.thread = Thread(target=perform,daemon=True)
                self.thread.start()
            else:
                raise ValueError("沒有可執行的操作；已完成的紀錄可直接查看。")

    def close(self):
        if self.thread:
            self.thread.join()
        if self.store:
            self.store.close()


class Handler(CompanionHandler):
    def permitted(self, mutation=False):
        port = self.server.server_port
        hosts = self.headers.get_all("Host",[])
        origins = self.headers.get_all("Origin",[])
        allowed = {f"127.0.0.1:{port}"}
        if port == 8778:
            allowed.add("127.0.0.1:18778")
        if len(hosts) == 1 and hosts[0] in allowed and (origins == [f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if not self.permitted():
            return
        if self.path == "/api/state":
            self.json(200,self.server.app.state())
        elif self.path in ("/","/app.js","/app.css"):
            filename,mime = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                             "/app.css":("app.css","text/css")}[self.path]
            self.reply(200,(HERE/filename).read_bytes(),mime)
        else:
            self.json(404,{"error":"找不到頁面。"})


def serve(app, port=8778):
    server = ThreadingHTTPServer(("127.0.0.1",port), Handler)
    server.app = app
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--source-checkpoint",type=Path)
    parser.add_argument("--checkpoint",type=Path)
    options = parser.parse_args()
    try:
        with closing(App(options.live,options.source_checkpoint,options.checkpoint)) as app, serve(app) as server:
            print("P4.3 http://127.0.0.1:8778/",flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except (ValueError,OSError,sqlite3.Error) as exc:
        parser.exit(1,f"{exc}\n")
