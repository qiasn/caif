"""Versioned local P5 GUI, retaining the P5.1 server and debate."""
import argparse
from pathlib import Path
import sys
from threading import Thread

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p5-v0.1"))
from dialogue import VERIFIER
from runtime import Runtime
from server import Handler, Session, server_for
from observation import MoltbookReadOnly, digest, review_turn


class Pilot(Session):
    def __init__(self,runtime):
        super().__init__(runtime)
        self.audit = {"status":"idle","records":[]}
        self.audit_thread = None

    def observe(self):
        with self.lock:
            if self.busy or self.status not in ("complete","paused","stopped","blocked"):
                raise ValueError("請先完成或暫停對談。")
            turns = [{"role":turn["role"],"text":turn["text"]}
                     for turn in self.discussion.turns if turn["released"]]
            if not turns:
                raise ValueError("沒有可檢查的已發布發言。")
            self.audit = {"status":"running","records":[]}
            self.busy = True
            self.audit_thread = Thread(target=self.run_audit,args=(turns,),daemon=True)
            self.audit_thread.start()

    def run_audit(self,turns):
        try:
            for index, turn in enumerate(turns):
                finding = review_turn(self.runtime,turn["role"],turn["text"],turns[:index],VERIFIER)
                with self.lock:
                    self.audit["records"].append({"turn":index+1,"role":turn["role"],
                                                  "text_sha256":digest(turn["text"]),**finding})
            with self.lock:
                self.audit["status"]="complete"
        except (RuntimeError,ValueError,OSError) as exc:
            with self.lock:
                self.audit.update(status="blocked",error=str(exc))
        finally:
            with self.lock:
                self.runtime.close()
                self.busy=False

    def close(self):
        if self.audit_thread:
            self.audit_thread.join()
        super().close()


class PilotHandler(Handler):
    def log_request(self,code="-",size="-"):
        if self.command=="GET" and self.path=="/pilot-state" and str(code)=="200":
            return
        super().log_request(code,size)

    def do_GET(self):
        if self.path not in ("/","/governance","/moltbook","/pilot.js","/pilot-state"):
            return super().do_GET()
        if not self.allowed():
            return
        if self.path=="/pilot-state":
            with self.server.session.lock:
                self.json(200,{"audit":self.server.session.audit,"moltbook":MoltbookReadOnly().observe()})
        elif self.path=="/pilot.js":
            self.reply(200,(HERE/"pilot.js").read_bytes(),"text/javascript")
        else:
            source = HERE.parent/"p5-v0.1/index.html" if self.path=="/" else HERE/"pilot.html"
            nav = '<p><a href="/">福音對談</a> · <a href="/governance">治理觀察</a> · <a href="/moltbook">Moltbook 觀察</a></p>'
            self.reply(200,source.read_text().replace("<main>","<main>"+nav,1).encode(),"text/html")

    def do_POST(self):
        if self.path!="/audit":
            return super().do_POST()
        if not self.allowed(True):
            return
        if self.headers.get("Transfer-Encoding") is not None or self.headers.get_all("Content-Length",[]) not in ([],["0"]):
            self.json(400,{"error":"此操作不接受內容。"})
            return
        try:
            self.server.session.observe()
            self.json(200,{"ok":True})
        except ValueError as exc:
            self.json(409,{"error":str(exc)})


def main():
    parser = argparse.ArgumentParser()
    parser.parse_args()
    session = Pilot(Runtime())
    try:
        with server_for(session,8785) as server:
            server.RequestHandlerClass = PilotHandler
            print("P5.3a http://127.0.0.1:8785/",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        session.close()


if __name__=="__main__":
    main()
