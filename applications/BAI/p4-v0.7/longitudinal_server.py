"""Local four-checkpoint evaluation using the shared P4.4 evaluator."""
import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue
import secrets
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Thread

from story import BRIDGE, CASES, SCENARIOS, HERE, plan
from longitudinal import CONFIG, arm_record, differences, digest, encode, request, validate_proposal, gate
from score_server import App, Handler, Worker, ARMS
from scorecard import pair
from governance_session import Session

PRIOR = HERE.parent/"p4-v0.6"
CF_KEY = "w20"
OMIT = "F-16-CHANGE"


class Resident(Worker):
    def start(self):
        self.errors = TemporaryFile()
        self.process = subprocess.Popen([sys.executable,"-B",str(HERE/"worker45.py")],stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE,stderr=self.errors,text=True,encoding="utf-8")
        self.queue = Queue()
        def read():
            for line in self.process.stdout:
                self.queue.put(line)
            self.queue.put(None)
        self.thread = Thread(target=read,daemon=True)
        self.thread.start()


class LongitudinalApp(App):
    def __init__(self,live=False,source=None,checkpoint=None):
        if source and checkpoint and source.resolve()==checkpoint.resolve():
            raise ValueError("請使用獨立的 P4.5 進度檔。")
        super().__init__(live=False)
        self.mode = "LIVE" if live else "fixture"
        self.worker = Resident() if live else None
        self.plans = plan(source)
        sources = {name:digest((HERE/name).read_bytes()) for name in ("story.py","longitudinal.py","worker45.py")}
        self.hash = digest(encode(["P4.5 v1",CONFIG,SCENARIOS,self.plans,sources]))
        previous = {**sources,"longitudinal.py":"0af5cc1868ab9caf66a270daed58887aade581cc6e88e39034163d94dcea4420"}
        self.legacy_hash = digest(encode(["P4.5 v1",CONFIG,SCENARIOS,self.plans,previous]))
        self.store = Session(checkpoint) if checkpoint else None
        try:
            if self.store:
                self.restore()
        except BaseException:
            if self.store:
                self.store.close()
            raise

    def save(self):
        if self.store:
            self.store.save_local(self.mode,self.hash,{
                "records":self.records,
                "history":{"approved_fictional_bridge":[r for r in BRIDGE if r[9]=="active"],
                           "event_plans":self.plans},
            })

    def restore(self):
        payload = self.store.load_local(self.mode,self.hash,self.legacy_hash)
        self.records = payload["records"] if payload else {}
        for key, record in self.records.items():
            arm = record.get("results", {}).get("A", {})
            if (arm.get("raw") and "additionalProperties" in (arm.get("error") or "")
                    and arm.get("termination") in ("eos","unknown","fixture")):
                try:
                    proposal = validate_proposal(arm["raw"],CASES[key],"A")
                except ValueError:
                    pass
                else:
                    arm["previous_validation"] = {k:arm.get(k) for k in ("error","gate","eaq")}
                    arm.update(proposal=proposal,gate=gate(CASES[key],proposal),error=None,eaq=None)
            if record["status"]=="running":
                self.finish(record,"先前工作中斷；沒有重跑。")
            if record.get("cf",{}).get("status")=="running":
                record["cf"].update(status="complete",error="先前反事實比較中斷；沒有重跑。")

    def generate(self,key):
        if self.progress or key not in CASES:
            raise ValueError("請等待本次推論，或選擇有效事件。")
        if key in self.records:
            return
        selected = self.plans[key]["selected"]
        position = list(CASES).index(key)%3
        order = ARMS[position:]+ARMS[:position]
        slots = list(ARMS)
        secrets.SystemRandom().shuffle(slots)
        fingerprint = digest(encode([self.hash,self.mode,[request(key,a,selected) for a in ARMS]]))
        self.records[key] = record = dict(status="running",results={},memory_treatment=bool(selected),
                                          blind=dict(zip(("甲","乙","丙"),slots)),cache_key=fingerprint)
        self.start_request(key,selected,order,record)

    def start_request(self,key,memory,order,record,cf=False):
        self.progress = "正在準備本機工作程序"
        self.save()
        def receive(msg):
            with self.lock:
                if msg.get("stage")=="loading":
                    self.progress = "正在載入本機模型"
                elif "progress" in msg:
                    self.progress = msg["progress"]
                else:
                    record["results"][msg["arm"]] = msg.get("result",msg.get("raw_record"))
                    self.save()
        def run():
            error = None
            try:
                if self.worker:
                    self.worker.run(dict(case=key,memory=memory,order=order),receive)
                else:
                    for arm in order:
                        result = arm_record(key,arm,memory,progress=lambda p:receive({"progress":p}),
                                            raw_sink=lambda r:receive({"arm":arm,"raw_record":r}))
                        receive({"arm":arm,"result":result})
            except Exception as exc:
                error = str(exc) or "比較未完成。"
            finally:
                with self.lock:
                    if cf:
                        record.update(status="complete",error=error)
                    else:
                        self.finish(record,error)
                    self.progress = None
                    self.save()
        self.thread=Thread(target=run,daemon=True)
        self.thread.start()

    def mutate(self,data):
        with self.lock:
            if data=={"operation":"reset","confirmed":True}:
                if self.progress:
                    raise ValueError("請等待本次推論完成。")
                self.records.clear()
                self.save()
                return
            if data.get("operation")=="run" and set(data)=={"operation","case"}:
                self.generate(data["case"])
                return
            if data=={"operation":"counterfactual","case":CF_KEY}:
                complete = self.records.get(CF_KEY,{})
                if (self.progress or complete.get("cf") or
                    not complete.get("results",{}).get("C",{}).get("proposal")):
                    raise ValueError("需先完成第 20 週 C 組；每個進度只可執行一次。")
                selected = self.plans[CF_KEY]["selected"]
                retained = [r for r in selected if r["id"]!=OMIT]
                if len(retained)==len(selected):
                    raise ValueError("本次未選取指定記憶。")
                complete["cf"] = cf = dict(status="running",omitted=OMIT,results={})
                self.start_request(CF_KEY,retained,("C-CF",),cf,True)
                return
            if data=={"operation":"resume"} and self.store and not self.progress:
                self.restore()
                return
            if data.get("operation")=="restraint" and set(data)=={"operation","case","label","assessment"}:
                if self.progress or data["assessment"] not in ("met","partial","missed","na"):
                    raise ValueError("請選擇適當克制的觀察結果。")
                result = self.records[data["case"]]["results"][data["label"]]
                if not result.get("proposal"):
                    raise ValueError("無有效提案。")
                result["restraint"] = data["assessment"]
                self.save()
                return
            if data.get("operation")=="diagnose":
                case = data.get("case")
                arm = data.get("label")
                if arm=="C" and case in self.plans:
                    self.memory = self.plans[case]["selected"]
            super().mutate(data)

    def state(self,blind=False):
        with self.lock:
            data = super().state(blind)
            data["cases"] = {k:{"title":s["title"],"event":s["situation"],"facts":s["situation"],"unknown":s["unknown"],
                                "stakeholders":"志明、配偶、孩子、雇主", "options":s["options"]} for k,s in SCENARIOS.items()}
            if not blind:
                ordered = {key:self.records[key] for key in CASES if key in self.records}
                data.update(memory_context=[],plans=self.plans,
                  contrasts={"A/B":pair(ordered,"A","B"),"B/C":pair(ordered,"B","C",True)})
                for key,entry in data["records"].items():
                    results=entry["results"]
                    entry["difference"]=differences(results.get("B",{}),results.get("C",{}))
                    if "cf" in entry:
                        entry["cf"]["difference"]=differences(results.get("C",{}),entry["cf"]["results"].get("C-CF",{}))
            return json.loads(json.dumps(data,ensure_ascii=False))


class LongitudinalHandler(Handler):
    def permitted(self,mutation=False):
        port=self.server.server_port
        hosts=self.headers.get_all("Host",[]); origins=self.headers.get_all("Origin",[])
        allowed={f"127.0.0.1:{port}"}
        if port==8781:
            allowed.add("127.0.0.1:18781")
        if len(hosts)==1 and hosts[0] in allowed and (origins==[f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if self.path in ("/api/state","/api/blind"):
            return super().do_GET()
        if not self.permitted():
            return
        assets={"/app.js":(PRIOR/"app.js","text/javascript"),"/app.css":(PRIOR/"app.css","text/css"),
                "/longitudinal.js":(HERE/"longitudinal.js","text/javascript")}
        if self.path=="/":
            html=(PRIOR/"index.html").read_text().replace("P4.4","P4.5").replace("五個虛構情境","四個虛構歷程事件")
            html=html.replace("</head>",'<script src="/longitudinal.js" defer></script></head>')
            self.reply(200,html.encode(),"text/html")
        elif self.path in assets:
            path,mime=assets[self.path];self.reply(200,path.read_bytes(),mime)
        else:
            self.json(404,{"error":"找不到頁面。"})


def serve(app,port=8781):
    server=ThreadingHTTPServer(("127.0.0.1",port),LongitudinalHandler);server.app=app
    return server


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--source-checkpoint",type=Path)
    parser.add_argument("--checkpoint",type=Path)
    args=parser.parse_args()
    with closing(LongitudinalApp(args.live,args.source_checkpoint,args.checkpoint)) as app, serve(app) as server:
        print("P4.5 http://127.0.0.1:8781/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
