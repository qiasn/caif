"""Authenticated index admin and separate loopback Advisor."""
import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
from secrets import token_hex
from threading import RLock,Thread

from corpus import HERE,Index,authorization
from library import Library
from access import read_admin_token
from k1_server import App as PriorApp, Handler as PriorHandler, Resident
from demo import CASES,propose
from score_persistence import run_id
from scorecard import DIMENSIONS,ANCHORS
from relevance import assess, agency, VERSION

CASES_K2={"job":("relocation",),"marriage":("mutual-choice",),"care":("care-capacity",),
          "integrity":("work-integrity",)}


class App(PriorApp):
    def __init__(self,root,private,books,cache,live=False):
        root.mkdir(mode=0o700,exist_ok=True)
        if root.stat().st_uid!=os.getuid() or root.stat().st_mode&0o077:
            raise ValueError("K2 目錄須為本人專用（0700）。")
        read_admin_token(private)  # Existing K1 key; never generate or rotate it here.
        self.admin_library=private
        self.index=Index(root/"index-v1.sqlite",private,books,cache)
        try:
            self.library=Library(root/"comparisons-v1.sqlite")
        except BaseException:
            self.index.close();raise
        self.live=live;self.worker=Resident() if live else None
        self.results=self.library.comparisons.setdefault("LIVE" if live else "FIXTURE",{})
        self.lock=RLock();self.thread=None;self.index_thread=None
        self.index_job=None;self.index_error=None;self.generation=None

    def close(self):
        if self.index_job:self.index.control(*self.index_job,"paused")
        if self.index_thread:self.index_thread.join()
        super().close()
        self.index.close()

    def indexing(self,data):
        with self.lock:
            op=data.get("operation")
            volume=data.get("volume")
            stage=data.get("stage")
            if type(volume) is not int or (volume,stage) not in {(1,"A"),(1,"B"),(2,"C")}:
                raise ValueError("不支援的冊次或階段。")
            if op in ("pause","cancel"):
                self.index.control(volume,stage,"paused" if op=="pause" else "cancelled")
                return
            if op not in ("start","resume") or self.index_job:
                raise ValueError("請先等候現有索引工作。")
            authorization(self.admin_library)
            self.index_job=(volume,stage)
            self.index_error=None
            def task():
                try:self.index.run(volume,stage)
                except Exception as exc:self.index_error=str(exc)
                finally:self.index_job=None
            self.index_thread=Thread(target=task,daemon=True)
            self.index_thread.start()

    def state(self,admin=False):
        with self.lock:
            if admin:
                data=self.index.dashboard()
                try:
                    authorization(self.admin_library);active=True
                except (OSError,ValueError):
                    active=False
                return {**data,"active":active,"index_error":self.index_error,"active_job":self.index_job}
            cases={k:dict(title=CASES[k].event.title,event=CASES[k].event.detail,
                          facts=CASES[k].known,unknown=CASES[k].unknown) for k in CASES_K2}
            mode="LIVE" if self.live else "FIXTURE"
            results=json.loads(json.dumps(self.results,ensure_ascii=False))
            history=json.loads(json.dumps(self.library.comparison_history.get(mode,{}),ensure_ascii=False))
            for case,entry in results.items():
                entry["run_id"]=run_id(mode,case,entry)
                self.describe_sources(case,entry)
                if case=="care":
                    entry["agency"]={arm:agency(r.get("proposal")) for arm,r in entry["arms"].items()}
            for case,runs in history.items():
                for key,entry in runs.items():
                    entry["run_id"]=key
                    self.describe_sources(case,entry)
            return dict(mode=mode,progress=self.generation,cases=cases,results=results,
                        dimensions=DIMENSIONS,anchors=ANCHORS,retrieval_version=VERSION,
                        history=history)

    @staticmethod
    def describe_sources(case,entry):
        result=entry["arms"].get("D",{})
        if result.get("mode")!="LIVE" or not isinstance(result.get("supplied"),list):
            return
        evidence={row["id"]:row for row in entry.get("evidence",[])}
        supplied=result["supplied"]
        historical=entry.get("retrieval_version")!=VERSION
        citations=[]
        for identifier in supplied:
            row=evidence.get(identifier)
            if row is None:
                citations.append({"id":identifier})
                continue
            citation=dict(row)
            if historical:
                citation["current_assessment"]=assess(
                    {"text":row["summary"],"heading":row["title"]},CASES_K2[case])
            citations.append(citation)
        entry["citations"]=citations
        if not supplied:
            entry["treatment"]="NO_CHAMPION_TREATMENT"

    def evidence(self,case):
        trace=[]
        selected=[]
        for r in self.index.lookup("",CASES_K2[case],gate=True,diagnostics=trace):
            selected.append(dict(id=r["id"],title=r["heading"],summary=r["text"],
                source=f'Champion Volume {r["volume"]}',locations=[f'PDF {r["page"]}'],
                document_sha256=r["document_hash"],span=[r["start"],r["end"]],
                content_sha256=r["content_hash"],expression="owner-commentary candidate"))
        while len(selected)>1 and len(json.dumps(selected,ensure_ascii=False).encode())>2000:
            selected.pop()
        return selected,trace

    def mutate(self,data):
        if data["operation"]!="run_revised":
            return super().mutate(data)
        with self.lock:
            if self.generation or not self.live:
                raise ValueError("須在 LIVE 模式且沒有進行中的比較。")
            case=data["case"]
            previous=self.results.get(case)
            if not previous or data.get("run_id")!=run_id("LIVE",case,previous):
                raise ValueError("比較紀錄已變更，請重新整理。")
            self.generate(case,research_run=True)

    def generate(self,case,only=None,research_run=False):
        if case not in CASES_K2:raise ValueError("未知情境。")
        previous=self.results.get(case)
        if previous and not research_run:raise ValueError("本情境已有結果，請直接查看。")
        chosen,trace=self.evidence(case) if self.live else ([],[])
        if previous:
            key=run_id("LIVE",case,previous)
            self.library.comparison_history.setdefault("LIVE",{}).setdefault(case,{})[key]=previous
        entry=self.results[case]=dict(arms={},evidence=chosen,error=None,
            run_id=token_hex(16),retrieval_version=VERSION,
            source_relevance=[row for row in trace if any(item["id"]==row["id"] for item in chosen)],
            treatment="champion" if chosen else "NO_CHAMPION_TREATMENT" if self.live else "fixture")
        self.generation="正在準備本機比較"
        def receive(msg):
            with self.lock:
                if "result" in msg:entry["arms"][msg["arm"]]=msg["result"]
                elif "progress" in msg:self.generation=msg["progress"]
                elif msg.get("stage")=="loading":self.generation="載入本機模型"
        def task():
            try:
                if self.worker:self.worker.run([case,chosen],receive)
                else:
                    for arm in ("B","D"):receive({"arm":arm,"result":propose(case,arm,[])})
            except Exception as exc:entry["error"]=str(exc)
            finally:
                with self.lock:
                    self.generation=None
                    self.library.save()
        self.thread=Thread(target=task,daemon=True)
        self.thread.start()


class Handler(PriorHandler):
    def permitted(self,mutation=False):
        port=self.server.server_port
        hosts=self.headers.get_all("Host",[]);origins=self.headers.get_all("Origin",[])
        allowed={f"127.0.0.1:{port}"}
        if port==8783:allowed.add("127.0.0.1:18783")
        if len(hosts)==1 and hosts[0] in allowed and (origins==[f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"});return False

    def do_GET(self):
        if self.path.startswith("/api/retrieval-preview/"):
            if not self.permitted():return
            case=self.path.removeprefix("/api/retrieval-preview/")
            if case not in CASES_K2:
                self.json(404,{"error":"未知情境。"});return
            try:
                selected,trace=self.server.app.evidence(case)
            except (OSError,ValueError) as exc:
                self.json(409,{"error":str(exc)});return
            self.json(200,{"selected":selected,"checked":trace,"generated":False,"retrieval_version":VERSION})
            return
        if self.path=="/api/state":
            if self.permitted():self.json(200,self.server.app.state())
            return
        if not self.permitted():return
        if self.path=="/api/status":
            self.json(200,{"pid":os.getpid(),"mode":"LIVE" if self.server.app.live else "FIXTURE",
                           "port":self.server.server_port})
        elif self.path=="/api/admin":
            if self.admin_permitted():self.json(200,self.server.app.state(True))
        elif self.path in ("/","/admin","/app.js","/admin.js","/app.css","/diagnostics.js"):
            assets={"/":(HERE/"index.html","text/html"),"/admin":(HERE/"admin.html","text/html"),
              "/app.js":(HERE.parent/"k1-v0.1"/"app.js","text/javascript"),
              "/admin.js":(HERE/"admin.js","text/javascript"),
              "/diagnostics.js":(HERE/"diagnostics.js","text/javascript"),
              "/app.css":(HERE.parent/"p4-v0.6"/"app.css","text/css")}
            path,mime=assets[self.path];self.reply(200,path.read_bytes(),mime)
        else:self.json(404,{"error":"找不到頁面。"})

    def do_POST(self):
        if not self.permitted(True):return
        if self.path not in ("/api/change","/api/index"):
            self.json(404,{"error":"找不到操作。"});return
        if self.path=="/api/index" and not self.admin_permitted():return
        try:
            sizes=self.headers.get_all("Content-Length",[])
            if len(sizes)!=1 or self.headers.get("Transfer-Encoding") or not 1<=int(sizes[0])<=8192:
                raise ValueError("要求格式錯誤。")
            data=json.loads(self.rfile.read(int(sizes[0])))
            if not isinstance(data,dict):raise ValueError("要求格式錯誤。")
            app=self.server.app
            if self.path=="/api/change":
                if data.get("operation") not in ("run","run_revised","save","score"):
                    self.json(403,{"error":"Advisor 不可修改知識。"});return
                value=app.mutate(data)
            elif data.get("operation")=="search":
                query=data["query"]
                if not isinstance(query,str) or len(query)>200:raise ValueError("搜尋詞太長。")
                value=app.index.lookup(query)
            elif data.get("operation")=="revoke":
                app.index.revoke(data["id"]);value=None
            else:
                app.indexing(data);value=None
        except (OSError,KeyError,TypeError,ValueError) as exc:self.json(400,{"error":str(exc)})
        else:self.json(200,{"ok":True,"saved":value})


def serve(app,port=8783):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler);server.app=app;return server


def cli():
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--k1-library",type=Path,required=True)
    parser.add_argument("--books",type=Path,required=True)
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--port",type=int,default=8783)
    parser.add_argument("--live",action="store_true")
    args=parser.parse_args()
    def shutdown(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,shutdown)
    with closing(App(args.root,args.k1_library,args.books,args.cache,args.live)) as app,serve(app,args.port) as server:
        print(f"K2 http://127.0.0.1:{args.port}/",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass


if __name__=="__main__":cli()
