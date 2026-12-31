"""Loopback-only owner session and autonomous local drafting."""
from contextlib import closing
from getpass import getpass
from http.cookies import CookieError, SimpleCookie
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from threading import Thread
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p5-v0.3c"))
from pilot_c import Pilot, ReviewLedger, PublicReader, server_for
from server import Handler as LocalHandler
from resident import Resident
from cycle import STRATEGIES, VERSION, execute, live_observations
from participation import ReadFailure, read_key
from dialogue_publisher import Transport, RateLimited

STORAGE=Path("/mnt/ai-models/bai-evaluation")
TTL=1800


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Archive:
    def __init__(self,name):
        self.path=STORAGE/name/"audit.sqlite"

    def all(self):
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True)) as db:
            return list(ReviewLedger.records(self,db))


class ReadOnlyThreads(Transport):
    def _request(self,method,path,body=None):
        if method!="GET":
            raise ValueError("P5.4 has no outbound write transport.")
        return super()._request(method,path,body)


class App(Pilot):
    def __init__(self,runtime,ledger,reader,phrase):
        super().__init__(runtime,ledger,reader,None,ledger)
        self.phrase=phrase
        self.session_hash=None
        self.expires=0
        self.mission=None
        self.cycle_result=None
        self.last_public=0
        self.threads=ReadOnlyThreads(read_key)

    def session(self,token):
        return bool(token and self.session_hash and monotonic()<self.expires and
                    hmac.compare_digest(digest(token),self.session_hash))

    def login(self,phrase):
        if not isinstance(phrase,str) or not hmac.compare_digest(phrase.encode(),self.phrase.encode()):
            raise ValueError("Owner authentication failed.")
        with self.lock:
            if self.busy:
                raise ValueError("Wait for the active local job.")
            token=secrets.token_urlsafe(32)
            self.session_hash=digest(token)
            self.expires=monotonic()+TTL
            self.mission=None
        return token

    def mission_once(self,token,value):
        with self.lock:
            if not self.session(token) or self.mission is not None or self.busy:
                raise ValueError("An active owner session can configure one mission.")
            strategies=value.get("strategies")
            if (value.get("scope") not in ("saved","public") or not isinstance(strategies,list)
                or not strategies or not all(isinstance(s,str) and s in STRATEGIES for s in strategies)
                or "silence" in strategies and len(strategies)!=1):
                raise ValueError("Choose a valid observation scope and strategy.")
            self.mission={"scope":value["scope"],"strategies":list(dict.fromkeys(strategies)),"daily_limit":5}
            self.publish_ledger.append("mission_selected",self.mission)

    def saved_posts(self):
        posts={}
        for event in Archive("p5-review-v4").all():
            item=event["payload"]
            src=item.get("source",{})
            if event["kind"]=="autonomous_review" and src.get("content") and src.get("id"):
                posts.setdefault(src["id"],{k:src[k] for k in ("id","title","content")})
        return list(posts.values())

    def saved_playback(self):
        from types import SimpleNamespace
        return Pilot.playback(SimpleNamespace(ledger=Archive("p5-review-v4"),publish_ledger=Archive("p5-publisher-c")))

    def cycle(self,token):
        with self.lock:
            if not self.session(token) or not self.mission:
                raise ValueError("Sign in and set the mission before running a cycle.")
            if self.busy or not self.enabled() or self.readiness!="READY":
                raise ValueError("Wait for READY or check the emergency stop.")
            mission=dict(self.mission)
            if mission["scope"]=="public" and monotonic()<self.last_public:
                raise ValueError("Public read cooldown is active.")
            if mission["scope"]=="public":
                self.last_public=monotonic()+60
            self.busy=True
            self.job_started=monotonic()
            self.thread_stage="observe"
            self.thread_error=None
            self.cycle_result=None
            self.external_thread=Thread(target=self.cycle_work,args=(token,mission),daemon=True)
            self.external_thread.start()

    def cycle_work(self,token,mission):
        def enabled():
            with self.lock:
                return self.enabled() and self.session(token)

        def progress(stage):
            with self.lock:
                self.thread_stage=stage

        try:
            self.runtime.calls.clear()
            observation_started=monotonic()
            self.threads.timings.clear()
            if mission["strategies"]==["silence"]:
                observations=[]
            else:
                observations=(self.saved_posts() if mission["scope"]=="saved"
                              else live_observations(self.api,self.threads,enabled))
            observation_seconds=monotonic()-observation_started
            result=execute(self.runtime,self.publish_ledger,observations,mission,knowledge=self.knowledge,
                           enabled=enabled,progress=progress,observation={
                               "seconds":observation_seconds,"thread_api":list(self.threads.timings)})
            with self.lock:
                self.cycle_result={**result,"observation_seconds":observation_seconds}
        except (ReadFailure,ValueError,OSError,RuntimeError,sqlite3.Error,KeyError) as exc:
            with self.lock:
                if isinstance(exc,RateLimited):
                    import time
                    self.last_public=monotonic()+max(0,exc.until-time.time())
                elif getattr(exc,"http_status",None)==429:
                    self.last_public=monotonic()+900
                self.thread_error=str(exc) if isinstance(exc,(ReadFailure,RateLimited)) else f"Local cycle failed ({type(exc).__name__})."
            try:
                self.publish_ledger.append("cycle_failure",{"version":VERSION,"stage":self.thread_stage,
                    "scope":mission["scope"],"error":self.thread_error,
                    "http_status":getattr(exc,"http_status",None)})
            except (ValueError,sqlite3.Error,OSError):
                pass
        finally:
            with self.lock:
                self.busy=False
                self.job_started=None
                self.thread_stage=None

    def emergency_stop(self,token):
        with self.lock:
            if not self.session(token):
                raise ValueError("Owner session expired.")
            (self.publish_ledger.path.parent/"disabled").touch(mode=0o600)
            self.publish_ledger.append("autonomous_stop",{"version":VERSION})

    def state54(self,token):
        with self.lock:
            return {"version":VERSION,"authenticated":self.session(token),"mission":self.mission,
                    "state":"BUSY" if self.busy else "ERROR" if self.thread_error else self.readiness,
                    "stage":self.thread_stage,"elapsed_seconds":round(monotonic()-self.job_started) if self.job_started else 0,
                    "enabled":self.enabled(),"startup_ready":self.readiness=="READY","publishing":False,"error":self.thread_error,
                    "result":self.cycle_result,"startup":self.startup_metrics,
                    "session_seconds":max(0,int(self.expires-monotonic())) if self.session(token) else 0}


class Handler(LocalHandler):
    def token(self):
        cookie=SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie",""))
        except (CookieError,ValueError,TypeError):
            return None
        item=cookie.get("bai54_owner")
        return item.value if item else None

    def do_GET(self):
        if not self.allowed():
            return
        app=self.server.session
        if self.path=="/":
            return self.reply(200,(HERE/"index.html").read_bytes(),"text/html")
        if self.path=="/app.js":
            return self.reply(200,(HERE/"app.js").read_bytes(),"text/javascript")
        if self.path=="/app.css":
            return self.reply(200,(HERE.parent/"p4-v0.6/app.css").read_bytes(),"text/css")
        if self.path=="/state54":
            return self.json(200,app.state54(self.token()))
        if self.path=="/replay":
            try:
                return self.json(200,{"runs":app.saved_playback()})
            except (ValueError,sqlite3.Error):
                return self.json(409,{"error":"Historical audit validation failed."})
        return self.json(404,{"error":"Unknown local route."})

    def do_POST(self):
        if not self.allowed(True):
            return
        if self.path not in ("/login","/mission","/cycle","/stop"):
            return self.json(404,{"error":"No publishing route is installed."})
        app=self.server.session
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<=int(lengths[0])<=2048:
                raise ValueError("Invalid local request.")
            data=json.loads(self.rfile.read(int(lengths[0])) or b"{}")
            if not isinstance(data,dict):
                raise ValueError("Invalid local request.")
            if self.path=="/login":
                token=app.login(data.get("phrase"))
                self.send_response(200)
                lifetime="" if hasattr(app,"idle_timeout") else f"; Max-Age={TTL}"
                self.send_header("Set-Cookie",f"bai54_owner={token}; Path=/; HttpOnly; SameSite=Strict"+lifetime)
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length","0")
                self.end_headers()
                return
            if self.path=="/mission":
                app.mission_once(self.token(),data)
            elif self.path=="/cycle":
                app.cycle(self.token())
            else:
                app.emergency_stop(self.token())
        except (ValueError,sqlite3.Error) as exc:
            return self.json(409,{"error":str(exc)})
        return self.json(202,{"ok":True})

    def log_request(self,code="-",size="-"):
        if self.command=="GET" and self.path=="/state54" and str(code)=="200":
            return
        super().log_request(code,size)


def main():
    for name in tuple(os.environ):
        if name.startswith("MOLTBOOK_"):
            os.environ.pop(name,None)
    phrase=getpass("Set a local P5.4 owner phrase: ")
    if len(phrase)<12:
        raise SystemExit("The local owner phrase must be at least 12 characters.")
    app=App(Resident(),ReviewLedger(STORAGE/"p5-autonomous-v54"),PublicReader(),phrase)
    try:
        with server_for(app,8785) as server:
            server.RequestHandlerClass=Handler
            app.warm_start()
            print("P5.4 http://127.0.0.1:8785/ · Publisher DISABLED",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    from server543 import main as launch_current
    launch_current()
