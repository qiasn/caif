"""Loopback-only browser workflow. Documents are chosen explicitly."""
import argparse
import base64
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Thread, RLock

from demo import CASES, SCENARIOS, propose, retrieve, seed
from library import HERE, Library, digest, encode
from documents import Staging, MAX_UPLOAD, multipart, excerpt, file_hash
from lite_comparison import unique
from score_server import Worker
from scorecard import DIMENSIONS, ANCHORS, DIAGNOSTICS, normalize
from p3_server import Handler as BaseHandler

STYLE=HERE.parent/"p4-v0.6"/"app.css"


class Resident(Worker):
    def start(self):
        self.errors=TemporaryFile()
        self.process=subprocess.Popen([sys.executable,"-B",str(HERE/"worker_k1.py")],stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE,stderr=self.errors,text=True,encoding="utf-8")
        self.queue=Queue()
        def read():
            for line in self.process.stdout:
                self.queue.put(line)
            self.queue.put(None)
        self.thread=Thread(target=read,daemon=True)
        self.thread.start()


class App:
    def __init__(self,path,live=False,staging=None,discover=()):
        self.library=Library(path)
        self.staging=Staging(staging or path.parent/"staging",discover)
        self.live=live
        self.worker=Resident() if live else None
        self.results={}
        self.generation=None
        self.thread=None
        self.lock=RLock()
        if not live:
            seed(self.library)

    def close(self):
        if self.thread: self.thread.join()
        if self.worker: self.worker.close()
        self.library.close()

    def state(self,admin=False):
        with self.lock:
            data=(dict(rows=self.library.inventory(not self.live),audit=self.library.audit,
                      documents=[{"id":k,**v} for k,v in self.staging.items.items()], discovery_errors=self.staging.errors) if admin else
                  dict(mode="LIVE" if self.live else "FIXTURE",progress=self.generation,draft_error=getattr(self,"draft_error",None),results=self.results,
                       dimensions=DIMENSIONS,anchors=ANCHORS,
                       cases={i:{"title":CASES[i].event.title,"event":CASES[i].event.detail,
                                 "facts":CASES[i].known,"unknown":CASES[i].unknown} for i in SCENARIOS}))
            return json.loads(json.dumps(data,ensure_ascii=False))

    def mutate(self, data):
        with self.lock:
            if self.generation:
                raise ValueError("請等待目前比較完成。")
            op,lib=data["operation"],self.library
            if op=="confirm":
                info=self.staging.items[data["id"]]
                title=(data.get("title") or info["title"] or info["filename"]).strip()
                author=(data.get("author") or info["author"] or "未確認").strip()
                if len(title)>300 or len(author)>300:
                    raise ValueError("標題或作者超出限制。")
                lib.create(data["id"],"document",dict(title=title,origin=author,source=info["filename"],
                    filename=info["filename"],version=data.get("edition") or "未確認",date=info["date"],
                    original_path=info["path"],original_sha256=info["sha256"],extract="",metadata=info))
            elif op=="section":
                doc=lib.rows[data["id"]]
                if doc["kind"]!="document" or not self.analysis_allowed(doc):
                    raise ValueError("請先批准此文件的本地分析。")
                p=doc["payload"];path=Path(p["original_path"])
                if file_hash(path)!=p["original_sha256"]:
                    raise ValueError("來源檔已變更。")
                start,end=data["start"],data["end"]
                text=excerpt(path,start,end)
                identifier="SEG-"+digest(encode([doc["id"],start,end,text]))
                if identifier not in lib.rows:
                    lib.create(identifier,"segment",dict(document=doc["id"],text=text,location=f"PDF頁 {start}–{end}" if path.suffix==".pdf" else "文字擷取起始段"),False)
            elif op=="draft":
                self.draft(data["id"])
            elif op=="free_record":
                segment=lib.rows[data["id"]]
                fields=data["fields"]
                identifier="REC-"+digest(encode([segment["id"],fields]))
                lib.record(identifier,[segment["id"]],fields)
            elif op=="intake":
                lib.intake(data["id"],data["filename"],base64.b64decode(data["file"],validate=True),data["metadata"])
            elif op=="segment":
                lib.segment(data["id"],data["document"],data["text"])
            elif op=="record":
                lib.record(data["id"],data["segments"],data["fields"])
            elif op=="edge":
                lib.edge(data["id"],data["record"],data["target"],data["relation"],data["reason"])
            elif op=="review":
                lib.review(data["id"],data["review"])
            elif op=="decide":
                lib.decide(data["id"],data["decision"])
            elif op=="score":
                result=self.results[data["case"]]["arms"][data["arm"]]
                if not result["proposal"]:
                    raise ValueError("無有效建議。")
                result["manual"]=normalize(dict(data["rating"],diagnostics={k:"na" for k in DIAGNOSTICS}))
            elif op=="run":
                self.generate(data["case"])
            else:
                raise ValueError("未知操作。")

    @staticmethod
    def analysis_allowed(row):
        review=row.get("review",{})
        return (row["status"]=="approved" and review.get("rights")=="confirmed" and
                review.get("scope")=="local" and "local_ai_analysis" in review.get("uses",[]) and
                row["sha256"]==digest(encode(row["payload"])))

    def draft(self,id):
        lib=self.library
        part=lib.rows[id]
        if part["kind"]!="segment" or not self.worker or not self.analysis_allowed(part):
            raise ValueError("須在 LIVE 模式下明確批准該段落的本地 AI 分析。")
        doc=lib.rows[part["payload"]["document"]]
        if not self.analysis_allowed(doc) or file_hash(Path(doc["payload"]["original_path"]))!=doc["payload"]["original_sha256"]:
            raise ValueError("文件分析權限或雜湊無效。")
        self.generation="正在本機產生待審核草稿。"
        self.draft_error=None
        def run():
            outcome={}
            def receive(msg):
                if msg.get("arm")=="draft" and "result" in msg: outcome.update(msg["result"])
            try:
                self.worker.run({"operation":"draft","text":part["payload"]["text"]},receive)
                if outcome.get("cap"): raise ValueError("草稿達到長度上限。")
                fields=json.loads(outcome["raw"],object_pairs_hook=unique)
                with self.lock:
                    identifier="REC-"+digest(encode([id,fields]))
                    if identifier not in lib.rows:
                        row=lib.record(identifier,[id],fields)
                        row["generated_by"]="local Qwen; pending human review"
                        lib.log(identifier,"draft_generated")
                        for target in fields["principles"]+fields["references"]+fields["tags"]:
                            rel="ILLUSTRATES" if target in fields["principles"] else "REQUIRES_CONTEXT" if target in fields["references"] else "APPLIES_TO_SITUATION"
                            edge_id="REL-"+digest(encode([identifier,target,rel]))
                            if edge_id not in lib.rows:
                                lib.edge(edge_id,identifier,target,rel,"模型草稿關係；有待人工核對。")
            except Exception as exc:
                with self.lock:self.draft_error=str(exc)
            finally:
                with self.lock:self.generation=None
        self.thread=Thread(target=run,daemon=True);self.thread.start()

    def generate(self,case):
        chosen=retrieve(self.library,case,not self.live)
        record=self.results[case]={"arms":{},"evidence":chosen,"error":None}
        self.generation="準備本機比較。"
        def receive(msg):
            with self.lock:
                if "result" in msg: record["arms"][msg["arm"]]=msg["result"]
                elif "progress" in msg: self.generation=msg["progress"]
                elif msg.get("stage")=="loading": self.generation="載入本機模型。"
        def run():
            try:
                if self.worker: self.worker.run([case,chosen],receive)
                else:
                    for arm in ("B","D"):
                        receive(dict(arm=arm,result=propose(case,arm,chosen)))
            except Exception as exc:
                with self.lock: record["error"]=str(exc) or "比較失敗。"
            finally:
                with self.lock: self.generation=None
        self.thread=Thread(target=run,daemon=True)
        self.thread.start()


class Handler(BaseHandler):
    def permitted(self,mutation=False):
        port=self.server.server_port
        hosts=self.headers.get_all("Host",[]);origins=self.headers.get_all("Origin",[])
        allowed={f"127.0.0.1:{port}"}
        if port==8782: allowed.add("127.0.0.1:18782")
        if len(hosts)==1 and hosts[0] in allowed and (origins==[f"http://{hosts[0]}"] or (not mutation and not origins)):
            return True
        self.json(403,{"error":"僅接受同源本機存取。"})
        return False

    def do_GET(self):
        if not self.permitted():return
        if self.path in ("/api/state","/api/admin"):
            self.json(200,self.server.app.state(self.path=="/api/admin"))
        elif self.path in ("/","/app.js","/app.css","/workflow.js"):
            path,mime={"/":(HERE/"index.html","text/html"),"/app.js":(HERE/"app.js","text/javascript"),
                       "/app.css":(STYLE,"text/css"),"/workflow.js":(HERE/"workflow.js","text/javascript")}[self.path]
            self.reply(200,path.read_bytes(),mime)
        else:self.json(404,{"error":"找不到頁面。"})

    def do_POST(self):
        if not self.permitted(True):return
        if self.path=="/api/upload":
            try:
                header=self.headers.get_all("Content-Length",[])
                content=self.headers.get_all("Content-Type",[])
                if len(header)!=1 or len(content)!=1 or self.headers.get("Transfer-Encoding") or not 1<=int(header[0])<=MAX_UPLOAD+4096:
                    raise ValueError("上傳大小或格式錯誤。")
                name,raw=multipart(content[0],self.rfile.read(int(header[0])))
                with self.server.app.lock:
                    result=self.server.app.staging.upload(name,raw)
                self.json(200,result)
            except (ValueError,OSError,TypeError) as exc:self.json(400,{"error":str(exc)})
            return
        if self.path!="/api/change":
            self.json(404,{"error":"找不到操作。"});return
        try:
            size=self.headers.get_all("Content-Length",[])
            if (len(size)!=1 or self.headers.get("Transfer-Encoding") or self.headers.get_content_type()!="application/json"
                    or not 1<=int(size[0])<=740000):
                raise ValueError("要求格式錯誤。")
            data=json.loads(self.rfile.read(int(size[0])))
            if not isinstance(data,dict):raise ValueError("要求格式錯誤。")
            self.server.app.mutate(data)
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            self.json(400,{"error":str(exc)})
        else:self.json(200,{"ok":True})


def serve(app,port=8782):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler);server.app=app
    return server


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--library",required=True,type=Path)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--staging",type=Path)
    parser.add_argument("--discover-dir",type=Path,action="append",default=[])
    args=parser.parse_args()
    with closing(App(args.library,args.live,args.staging,args.discover_dir)) as app,serve(app) as server:
        print("K1 http://127.0.0.1:8782/",flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
