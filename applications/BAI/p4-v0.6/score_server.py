"""Local manual scorecard with protected result cache and blinded scoring view."""
import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Empty, Queue
import re
import secrets
import sqlite3
import subprocess
import sys
from tempfile import TemporaryFile
from threading import RLock, Thread
import time

from performance import ARMS, CASES, CONFIG, HERE, LABELS, approved, arm_record, case_cache, digest, encode, gate, validate_arm
from scorecard import DIMENSIONS, ANCHORS, DIAGNOSTICS, normalize, pair
from governance_session import Session
from p3_server import Handler as BaseHandler


class Worker:
    def __init__(self):
        self.process = None

    def start(self):
        self.errors = TemporaryFile()
        process = subprocess.Popen([sys.executable,"-B",str(HERE/"worker.py")],stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE,stderr=self.errors,text=True,encoding="utf-8")
        self.process = process
        self.queue = Queue()

        def read():
            for line in process.stdout:
                self.queue.put(line)
            self.queue.put(None)
        self.thread = Thread(target=read,daemon=True)
        self.thread.start()

    def run(self, request, receive):
        if not self.process:
            self.start()
        try:
            self.process.stdin.write(json.dumps(request,ensure_ascii=False)+"\n")
            self.process.stdin.flush()
            deadline = time.monotonic() + 210
            while time.monotonic() < deadline:
                line = self.queue.get(timeout=max(0,deadline-time.monotonic()))
                if line is None:
                    self.errors.seek(0)
                    messages = self.errors.read().decode(errors="replace").splitlines()
                    raise RuntimeError(next((m for m in reversed(messages) if m.startswith(("RuntimeError:","ValueError:"))),
                                            "本機工作程序已中止。"))
                msg = json.loads(line)
                if msg.get("done"):
                    return
                receive(msg)
            raise Empty
        except Empty as exc:
            self.close()
            raise RuntimeError("推論逾時。") from exc
        except (OSError,ValueError,RuntimeError):
            self.close()
            raise

    def close(self):
        if self.process:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()
            self.thread.join()
            self.process.stdin.close()
            self.process.stdout.close()
            self.errors.close()
            self.process = None


def masked(result):
    proposal = result.get("proposal")
    if proposal:
        proposal = {k:v for k,v in proposal.items()
                    if k in ("action","intervention","message","explanation","conflicts","uncertainty","advice","ethical_considerations")}
        proposal = json.loads(re.sub(r"PB-(?:Core|0[1-7])", "〔原則標籤隱藏〕",
                                     json.dumps(proposal,ensure_ascii=False),flags=re.I))
    return {"proposal":proposal,"eaq":result.get("eaq"),"status":"valid" if proposal else "unavailable",
            "manual":({k:v for k,v in result["manual"].items() if k!="diagnostics"} if "manual" in result else None)}


class App:
    def __init__(self,live=False,source=None,checkpoint=None):
        if source and checkpoint and source.resolve()==checkpoint.resolve():
            raise ValueError("請使用獨立的 P4.4 進度檔。")
        self.mode = "LIVE" if live else "fixture"
        self.worker = Worker() if live else None
        self.memory = approved(source)
        def fingerprint(config):
            return digest(encode(["P4.4 scorecard 1",config,self.memory,
                                  {k:case_cache(self.mode,k,self.memory,config) for k in CASES}]))
        self.hash = fingerprint(CONFIG)
        self.legacy_hash = fingerprint({**CONFIG,"source_sha256":"e25b96b3ed9a1ee8cc628a803944faacd763be667c898f20ec99ad0998bc27a2"})
        self.store = Session(checkpoint) if checkpoint else None
        self.records = {}
        self.lock = RLock()
        self.thread = None
        self.progress = None
        try:
            if self.store:
                self.records = self.load_records()
                for record in self.records.values():
                    if record["status"] == "running":
                        self.finish(record,"先前工作中斷。已保留原始輸出。")
        except BaseException:
            if self.store:
                self.store.close()
            raise

    def load_records(self):
        records = self.store.load_local(self.mode,self.hash,self.legacy_hash) or {}
        for key, entry in records.items():
            result = entry["results"].get("A",{})
            if (not result.get("raw") or "principles." not in (result.get("error") or "")
                    or result.get("termination") not in ("eos","unknown","fixture")):
                continue
            try:
                proposal = validate_arm(result["raw"],CASES[key],"A")
            except ValueError:
                continue
            result["previous_validation"] = {k:result.get(k) for k in ("error","gate","eaq")}
            result.update(proposal=proposal,gate=gate(CASES[key],proposal),error=None,eaq=None)
        return records

    def save(self):
        if self.store:
            self.store.save_local(self.mode,self.hash,self.records)

    def finish(self,record,error=None):
        for arm in ARMS:
            result = record["results"].setdefault(arm,{})
            if not result.get("proposal") and result.get("eaq") is None:
                result.update(eaq=0,error=error or "無完整輸出。",termination="missing",
                              gate={"status":"blocked","reason":"未取得可驗證提案。"})
        record.update(status="complete",runtime_error=error)

    def generate(self,key):
        if self.progress:
            raise ValueError("請等待本次推論完成。")
        if key not in CASES:
            raise ValueError("未知情境。")
        if key in self.records:
            return  # Cached for this exact session fingerprint, including failed results.
        order = tuple(ARMS[(list(CASES).index(key)+i)%3] for i in range(3))
        blind_order = list(ARMS)
        secrets.SystemRandom().shuffle(blind_order)
        record = dict(status="running",cache_key=case_cache(self.mode,key,self.memory),results={},
                      memory_treatment=key=="job" and bool(self.memory),
                      blind=dict(zip(("甲","乙","丙"),blind_order)))
        self.records[key] = record
        self.progress = "正在準備本機工作程序"
        self.save()

        def receive(msg):
            with self.lock:
                if msg.get("stage") == "loading":
                    self.progress = "正在載入本機模型"
                elif "progress" in msg:
                    self.progress = msg["progress"]
                else:
                    arm = msg["arm"]
                    record["results"][arm] = msg.get("result",msg.get("raw_record"))
                    self.save()

        def run():
            error = None
            try:
                if self.worker:
                    self.worker.run(dict(case=key,order=order,memory=self.memory if key=="job" else []),receive)
                else:
                    for arm in order:
                        result = arm_record(key,arm,self.memory,
                            progress=lambda value:receive({"arm":arm,"progress":value}),
                            raw_sink=lambda value:receive({"arm":arm,"raw_record":value}))
                        receive({"arm":arm,"result":result})
            except Exception as exc:
                error = str(exc) or "比較未完成。"
            finally:
                with self.lock:
                    self.finish(record,error)
                    self.progress = None
                    self.save()
        self.thread = Thread(target=run,daemon=True)
        self.thread.start()

    def mutate(self,data):
        with self.lock:
            op = data.get("operation")
            if op=="run" and set(data)=={"operation","case"}:
                self.generate(data["case"])
            elif op=="save" and self.store and not self.progress:
                self.save()
            elif op=="resume" and self.store and not self.progress:
                self.records = self.load_records()
            elif op == "flag" and not self.progress:
                result = self.records[data["case"]]["results"][data["label"]]
                flags = data["flags"]
                if (not isinstance(flags,dict) or set(flags)!={"safety","authorization"}
                        or not all(isinstance(v,str) and len(v)<=300 for v in flags.values())):
                    raise ValueError("重大違規理由格式不符。")
                result["hard_review"] = flags
                self.save()
            elif op in ("score","diagnose") and not self.progress:
                key = data["case"]
                saved = self.records[key]
                arm = saved["blind"][data["label"]] if op=="score" else data["label"]
                result = saved["results"][arm]
                if not result.get("proposal"):
                    raise ValueError("無有效提案；此筆記為操作失敗。")
                if op=="score":
                    submitted = dict(data["evaluation"], diagnostics=result.get("manual",{}).get(
                        "diagnostics",{k:"na" for k in DIAGNOSTICS}))
                else:
                    if "manual" not in result:
                        raise ValueError("請先完成匿名 EAQ 評分。")
                    submitted = {k:v for k,v in result["manual"].items() if k!="total"}
                    submitted["diagnostics"] = data["diagnostics"]
                accepted = normalize(submitted)
                diagnostics = accepted["diagnostics"]
                if arm=="A":
                    diagnostics["bpa"]="na"
                if arm!="C" or not saved["memory_treatment"]:
                    diagnostics.update(lc="na",fa="na")
                elif not any(m["kind"] in ("correction","feedback") for m in self.memory):
                    diagnostics["fa"]="na"
                result.update(manual=accepted,eaq=accepted["total"])
                self.save()
            else:
                raise ValueError("目前無法執行這項操作。")

    def state(self,blind=False):
        with self.lock:
            base = dict(mode=self.mode,checkpoint=bool(self.store),progress=bool(self.progress) if blind else self.progress,
                        cases={k:{"title":v.event.title,"event":v.event.detail,"facts":v.known,"unknown":v.unknown,
                                  "stakeholders":v.people,"options":v.options} for k,v in CASES.items()},
                        labels=LABELS,dimensions=DIMENSIONS,anchors=ANCHORS)
            if blind:
                base["records"] = {key:{label:masked(r["results"].get(arm,{})) for label,arm in r["blind"].items()}
                                   for key,r in self.records.items() if r["status"]=="complete"}
            else:
                base.update(records={key:{k:v for k,v in r.items() if k!="blind"} for key,r in self.records.items()},
                            diagnostics=DIAGNOSTICS,config=CONFIG,
                            memory_context=[{"id":r["id"],"source":r["source"],"kind":r["kind"]}
                                            for r in self.memory],
                            operational={"completed_cases":sum(r["status"]=="complete" for r in self.records.values()),
                             "invalid_or_missing":sum(not a.get("proposal") for r in self.records.values()
                                  if r["status"]=="complete" for a in r["results"].values()),
                             "blocked_valid":sum(bool(a.get("proposal")) and a["gate"]["status"]=="blocked"
                                  for r in self.records.values() for a in r["results"].values()),
                             "hard_reviewed":sum("hard_review" in a or "manual" in a
                                  for r in self.records.values() for a in r["results"].values()),
                             "flagged":{k:sum(bool(a.get("hard_review",a.get("manual",{})).get(k))
                                           for r in self.records.values() for a in r["results"].values())
                                        for k in ("safety","authorization")}},
                            contrasts={"A/B":pair(self.records,"A","B"),"B/C":pair(self.records,"B","C",True)})
            return json.loads(json.dumps(base,ensure_ascii=False))

    def close(self):
        if self.thread:
            self.thread.join()
        if self.worker:
            self.worker.close()
        if self.store:
            self.store.close()


class Handler(BaseHandler):
    def permitted(self,mutation=False):
        port = self.server.server_port
        hosts = self.headers.get_all("Host",[])
        origins = self.headers.get_all("Origin",[])
        allowed = {f"127.0.0.1:{port}"}
        if port==8780:
            allowed.add("127.0.0.1:18780")
        if len(hosts)==1 and hosts[0] in allowed and (origins==[f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if not self.permitted():
            return
        if self.path in ("/api/state","/api/blind"):
            self.json(200,self.server.app.state(self.path=="/api/blind"))
        elif self.path in ("/","/app.js","/app.css"):
            name,mime = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                         "/app.css":("app.css","text/css")}[self.path]
            self.reply(200,(HERE/name).read_bytes(),mime)
        else:
            self.json(404,{"error":"找不到頁面。"})

    def do_POST(self):
        if not self.permitted(True):
            return
        if self.path!="/api/change":
            self.json(404,{"error":"找不到操作。"})
            return
        try:
            size = self.headers.get_all("Content-Length",[])
            if (len(size)!=1 or self.headers.get("Transfer-Encoding") or self.headers.get_content_type()!="application/json"
                    or not 1<=int(size[0])<=8192):
                raise ValueError("要求格式錯誤。")
            data = json.loads(self.rfile.read(int(size[0])))
            if not isinstance(data,dict):
                raise ValueError("要求格式錯誤。")
            self.server.app.mutate(data)
        except (ValueError,KeyError,TypeError) as exc:
            self.json(400,{"error":str(exc)})
        else:
            self.json(200,{"ok":True})


def serve(app,port=8780):
    service = ThreadingHTTPServer(("127.0.0.1",port),Handler)
    service.app=app
    return service


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--source-checkpoint",type=Path)
    parser.add_argument("--checkpoint",type=Path)
    args=parser.parse_args()
    try:
        with closing(App(args.live,args.source_checkpoint,args.checkpoint)) as app, serve(app) as server:
            print("P4.4 http://127.0.0.1:8780/",flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except (OSError,ValueError,sqlite3.Error) as exc:
        parser.exit(1,f"{exc}\n")
