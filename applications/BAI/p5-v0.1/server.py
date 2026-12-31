"""Loopback-only P5.1 demonstration. One bounded discussion per local server."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock, Thread

from dialogue import CRITERIA, LIMIT, OUTCOMES, TOPIC, Discussion
from runtime import Runtime

HERE = Path(__file__).resolve().parent


class Session:
    def __init__(self,runtime):
        self.runtime = runtime
        self.discussion = Discussion(runtime)
        self.lock = Lock()
        self.status = "idle"
        self.error = None
        self.busy = False
        self.thread = None

    def view(self):
        with self.lock:
            return dict(topic=TOPIC,turns=list(self.discussion.turns),status=self.status,
                        busy=self.busy,error=self.error,phase=getattr(self.runtime,"phase",None),limit=LIMIT,criteria=CRITERIA,outcomes=OUTCOMES)

    def change(self,command):
        with self.lock:
            if command=="stop":
                self.status="stopped"
                if not self.busy:
                    self.runtime.close()
                return
            if command=="pause" and self.status=="running":
                self.status="paused"
                return
            if command=="start" and not self.busy and self.status in ("idle","stopped","complete","blocked"):
                self.discussion.reset()
                self.error=None
                self.status="running"
            elif command=="next" and not self.busy and self.status=="paused":
                pass
            else:
                raise ValueError("目前無法執行此操作。")
            self.busy=True
            self.thread=Thread(target=self.run,daemon=True)
            self.thread.start()

    def run(self):
        try:
            while True:
                more=self.discussion.step()
                with self.lock:
                    if self.status=="stopped":
                        break
                    if not more:
                        self.status="complete" if self.discussion.turns[-1]["released"] else "blocked"
                        break
                    if self.status!="running":
                        break
        except Exception as exc:
            with self.lock:
                self.error=f"{type(exc).__name__}: {exc}"
                if self.status!="stopped":
                    self.status="blocked"
        finally:
            with self.lock:
                if self.status!="paused":
                    self.runtime.close()
                self.busy=False

    def close(self):
        self.change("stop")
        if self.thread:
            self.thread.join()
        self.runtime.close()


class Handler(BaseHTTPRequestHandler):
    def log_request(self,code="-",size="-"):
        if self.command=="GET" and self.path=="/state" and str(code)=="200":
            return
        super().log_request(code,size)

    def reply(self,status,body,kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self,status,data):
        self.reply(status,json.dumps(data,ensure_ascii=False).encode())

    def allowed(self,post=False):
        hosts=self.headers.get_all("Host",[])
        origins=self.headers.get_all("Origin",[])
        if len(hosts)==1 and hosts[0] in self.server.hosts:
            if not post or origins==["http://"+hosts[0]]:
                return True
        self.json(403,{"error":"僅供同源本機使用。"})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        assets={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}
        if self.path=="/state":
            self.json(200,self.server.session.view())
        elif self.path in assets:
            name,kind=assets[self.path]
            self.reply(200,(HERE/name).read_bytes(),kind)
        else:
            self.json(404,{"error":"找不到頁面。"})

    def do_POST(self):
        if not self.allowed(True):
            return
        if self.path not in ("/start","/pause","/next","/stop"):
            self.json(404,{"error":"找不到操作。"})
            return
        if self.headers.get("Transfer-Encoding") is not None or self.headers.get_all("Content-Length",[]) not in ([],["0"]):
            self.json(400,{"error":"此操作不接受內容。"})
            return
        try:
            self.server.session.change(self.path[1:])
        except ValueError as exc:
            self.json(409,{"error":str(exc)})
        else:
            self.json(200,{"ok":True})


def server_for(session,port=8785):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    server.hosts={f"127.0.0.1:{server.server_port}"}
    if port==8785:
        server.hosts.add("127.0.0.1:18785")
    server.session=session
    return server


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.parse_args()
    session=Session(Runtime())
    try:
        with server_for(session) as server:
            print("P5.1 http://127.0.0.1:8785/ · LIVE",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        session.close()
