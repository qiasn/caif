"""P5.3b entry point. P5.1 and P5.3a remain independently launchable."""
import argparse
import json
import os
from pathlib import Path
import sys
from threading import Thread
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p5-v0.3a"))
from pilot import Pilot, PilotHandler, Runtime, VERIFIER, server_for
from observation import SECRET
from local_draft import preview_draft
from participation import Approval, Ledger, Publisher, RECENT, ReadAPI, ReadFailure, search_path, checksum, read_key, setup_key


class Governed(Pilot):
    def __init__(self,runtime,ledger,api):
        super().__init__(runtime)
        self.ledger=ledger
        self.api=api
        self.connection={"identity":"unverified","data":"none","posts":[]}
        self.preview=None
        self.operation=None
        self.external_thread=None
        self.last_read=None

    def external(self,operation,post_id=None,query=None):
        with self.lock:
            if self.busy:
                raise ValueError("請等候目前操作完成。")
            if query is not None and (not isinstance(query,str) or not 0<len(query.strip())<=160):
                raise ValueError("搜尋文字須為 1 至 160 字。")
            post=next((row for row in self.connection["posts"] if row["id"]==post_id),None)
            if operation=="draft" and post is None:
                raise ValueError("請先選取本次取得的公開貼文。")
            if operation=="read":
                now=monotonic()
                if self.last_read is not None and now-self.last_read<30:
                    raise ValueError("請稍後再讀取。")
                self.last_read=now
            self.busy=True
            self.operation=operation
            self.connection.pop("error",None)
            self.external_thread=Thread(target=self.external_work,args=(operation,post,query),daemon=True)
            self.external_thread.start()

    def external_work(self,operation,post,query):
        try:
            if operation=="read":
                identity,rows=self.api.fetch(query)
                rows=[row for row in rows if not any(SECRET.search(value) for value in row.values() if isinstance(value,str))]
                endpoint=RECENT if query is None else search_path(query.strip())
                code=("REAL_DATA" if rows else "EMPTY_SEARCH" if query is not None else "EMPTY_FEED")
                if identity!="claimed":
                    code="AUTH_ERROR"
                self.ledger.append("read",{"identity":identity,"endpoint":endpoint,
                    "result":code,"sources":[checksum(row) for row in rows]})
                with self.lock:
                    self.connection.update(identity=identity,data=code,posts=rows,endpoint=endpoint,http_status=200)
                    self.preview=None
            else:
                review=preview_draft(self.runtime,post,VERIFIER)
                payload=dict(destination=post["id"],source=post,endpoint=self.connection["endpoint"],review=review)
                self.ledger.append("draft",payload)
                with self.lock:
                    self.preview={**payload,"sha256":checksum(payload)}
        except ReadFailure as exc:
            with self.lock:
                self.connection.update(data=exc.code,posts=[],error=str(exc),http_status=exc.http_status)
                self.preview=None
            self.ledger.append("failure",{"operation":operation,"type":exc.code,"http_status":exc.http_status})
        except Exception as exc:
            # Never reflect arbitrary upstream data or model exception strings.
            with self.lock:
                self.connection["error"]="操作未完成。請確認憑證、認領狀態、網路或本機模型。"
                if operation=="read":
                    self.connection.update(data="API_ERROR",posts=[],http_status=None)
                self.preview=None
            try:
                self.ledger.append("failure",{"operation":operation,"type":type(exc).__name__})
            except (OSError,ValueError):
                pass
        finally:
            with self.lock:
                try:
                    if operation=="draft":
                        self.runtime.close()
                finally:
                    self.busy=False
                    self.operation=None

    def public_state(self):
        with self.lock:
            try:
                configured=read_key(self.api.root) is not None
            except (OSError,ValueError):
                configured=False
            return {**self.connection,"credential":configured,"preview":self.preview,
                    "operation":self.operation,"publishing":False}

    def close(self):
        if self.external_thread:
            self.external_thread.join()
        super().close()


class GovernedHandler(PilotHandler):
    def do_GET(self):
        if self.path not in ("/moltbook","/participation.js","/connection"):
            return super().do_GET()
        if not self.allowed():
            return
        if self.path=="/connection":
            self.json(200,self.server.session.public_state())
        else:
            name,kind=("participation.html","text/html") if self.path=="/moltbook" else ("participation.js","text/javascript")
            self.reply(200,(HERE/name).read_bytes(),kind)

    def log_request(self,code="-",size="-"):
        if self.command=="GET" and self.path=="/connection" and str(code)=="200":
            return
        super().log_request(code,size)

    def do_POST(self):
        if self.path not in ("/public-read","/public-search","/local-draft"):
            return super().do_POST()
        if not self.allowed(True):
            return
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if (self.headers.get("Transfer-Encoding") or len(lengths)!=1
                or not 0<=int(lengths[0])<=2048):
                raise ValueError("要求格式不符。")
            body=self.rfile.read(int(lengths[0]))
            if self.path=="/public-read" and not body:
                self.server.session.external("read")
            elif self.path=="/public-search":
                data=json.loads(body)
                if not isinstance(data,dict) or set(data)!={"query"} or not isinstance(data["query"],str):
                    raise ValueError("要求格式不符。")
                self.server.session.external("read",query=data["query"])
            elif self.path=="/local-draft":
                data=json.loads(body)
                if not isinstance(data,dict) or set(data)!={"id"}:
                    raise ValueError("要求格式不符。")
                self.server.session.external("draft",data["id"])
            else:
                raise ValueError("要求格式不符。")
            self.json(202,{"ok":True})
        except ValueError:
            self.json(400,{"error":"操作無法開始。請確認所選貼文及目前狀態。"})


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=("serve","set-key","status","approve"),nargs="?",default="serve")
    parser.add_argument("digest",nargs="?")
    args=parser.parse_args()
    for name in ("MOLTBOOK_API_KEY","MOLTBOOK_APP_KEY","MOLTBOOK_AGENT_API_KEY"):
        os.environ.pop(name,None)
    try:
        if args.command=="set-key":
            setup_key()
            return
        if args.command=="status":
            print("credential:", "present" if read_key() else "absent", "| publishing: disabled")
            return
        ledger=Ledger()
        if args.command=="approve":
            draft=next((event["payload"] for event in reversed(ledger.all())
                        if event["kind"]=="draft" and checksum(event["payload"])==args.digest),None)
            if not draft or draft["review"]["status"]!="reviewed":
                raise ValueError("No matching reviewed draft.")
            print("Destination:",draft["destination"])
            print("Final message:",draft["review"]["draft"])
            if input("Type APPROVE to lock this message locally: ")!="APPROVE":
                raise ValueError("Approval cancelled.")
            Publisher(ledger).approve(Approval(draft["destination"],args.digest))
            print("Local approval recorded. Nothing sent.")
            return
        session=Governed(Runtime(),ledger,ReadAPI())
        try:
            with server_for(session,8785) as server:
                server.RequestHandlerClass=GovernedHandler
                print("P5.3b http://127.0.0.1:8785/",flush=True)
                server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            session.close()
    except (OSError,ValueError) as exc:
        parser.exit(1,str(exc)+"\n")


if __name__=="__main__":
    main()
