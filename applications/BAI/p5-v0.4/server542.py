"""Unified BAI portal and dual-mode local Agent Administration."""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import sqlite3

from modules542 import Handler as ModuleHandler, SharedRuntime, established
from reliability import ACTIVE
from server541 import ReliableApp, ReviewLedger, PublicReader, STORAGE, server_for

HERE=Path(__file__).resolve().parent
VERSION="P5.4.2"


class UnifiedApp(ReliableApp):
    version=VERSION

    def close(self):
        with self.lock:
            if self.job and self.job.get("status") in ACTIVE-{"STOP_REQUESTED"}:
                self.transition("STOP_REQUESTED",self.job["stage"],"server_shutdown")
            self.step_event.set()
        super().close()

    def state54(self,token):
        state=super().state54(token)
        state["version"]=VERSION
        if state["authenticated"]:
            state["saved_sources"]=[{k:row[k] for k in ("id","title")} for row in self.saved_posts()]
        return state


class Handler(ModuleHandler):
    def do_GET(self):
        asset={"/":"portal542.html","/portal":"portal542.html","/admin":"admin542.html",
               "/agents/admin":"admin542.html","/admin542.js":"admin542.js"}.get(self.path)
        if asset:
            if self.allowed():
                self.reply(200,(HERE/asset).read_bytes(),"text/javascript" if asset.endswith(".js") else "text/html")
            return
        return super().do_GET()

    def do_POST(self):
        if self.path not in ("/cycle","/manual-advance"):
            return super().do_POST()
        if not self.allowed(True):
            return
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<=int(lengths[0])<=2048:
                raise ValueError("Invalid local request.")
            data=json.loads(self.rfile.read(int(lengths[0])) or b"{}")
            if not isinstance(data,dict) or data.get("mode","automatic") not in ("manual","automatic"):
                raise ValueError("Invalid execution mode.")
            token=self.token()
            result={}
            if self.path=="/manual-advance":
                self.server.session.advance(token,data.get("job_id"),data.get("pause_at"))
            else:
                result["job_id"]=self.server.session.cycle(token,
                    manual=data.get("mode")=="manual",post_id=data.get("post_id"))
        except (ValueError,OSError,sqlite3.Error) as exc:
            return self.json(409,{"error":str(exc)})
        return self.json(202,{"ok":True,**result})


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--fixture",action="store_true",help="CPU-only startup for legacy module checks")
    args=parser.parse_args()
    for name in tuple(os.environ):
        if name.startswith("MOLTBOOK_"):
            os.environ.pop(name,None)
    phrase=getpass("Set a local BAI owner phrase: ")
    if len(phrase)<12:
        raise SystemExit("The local owner phrase must be at least 12 characters.")
    runtime=SharedRuntime()
    app=UnifiedApp(runtime,ReviewLedger(STORAGE/"p5-autonomous-v541"),PublicReader(),phrase)
    try:
        with server_for(app,8785) as server:
            server.RequestHandlerClass=Handler
            registry=established(runtime,STORAGE,Path("/mnt/ai-models/bai-training/m2-champion-input"),
                                 Path("/mnt/ai-models/bai-training/m2c-champion-v0.1"),
                                 live=not args.fixture,p45_checkpoint=not args.fixture)
            server.registry=registry
            try:
                app.recover_interrupted_job()
                if args.fixture:
                    app.readiness="ERROR"
                    app.thread_error="Fixture startup: P4.5 and K2 are in fixture mode; Agent inference is disabled."
                else:
                    app.warm_start()
                print(f"{VERSION} http://127.0.0.1:8785/ · Publisher DISABLED",flush=True)
                server.serve_forever()
            finally:
                registry.close()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    main()
