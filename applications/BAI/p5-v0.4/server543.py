"""Unified BAI portal and dual-mode local Agent Administration."""
import argparse
from owner_password import load_password, setup_password
import json
import os
import re
from pathlib import Path
import sqlite3

from modules542 import SharedRuntime, established
from server542 import Handler as PreviousHandler, UnifiedApp as PreviousApp
from cycle import EDUCATIONAL_SOURCE, ancestry, directed
from review_flow import PRIVATE, SECRET
from server54 import Archive, ReadFailure, RateLimited, digest
from history544 import rows
from pilot545 import Pilot, Transport, PROPOSAL, TARGET, evidence, exact_hash, source_for
from http.client import HTTPException
from threading import RLock, Thread
from time import monotonic
from uuid import uuid4
from pilot_review import recommended, recheck, reason as reviewer_reason
from pilot_page import checklist, probe
from publication_closure import closed_publication
from reliability import utc
from server541 import ReliableApp, ReviewLedger, PublicReader, STORAGE, server_for

HERE=Path(__file__).resolve().parent
VERSION="P5.4.7"


class UnifiedApp(PreviousApp):
    version=VERSION
    idle_timeout=1800

    def __init__(self,*args):
        super().__init__(*args)
        self.lock=RLock()

    def state54(self,token):
        return {**super().state54(token),"version":VERSION}

    def roles(self, token):
        return frozenset(("knowledge_admin","agent_admin","seeker_admin")) if self.session(token) else frozenset()

    def owner_activity(self,token):
        with self.lock:
            if self.session(token):
                self.expires=monotonic()+self.idle_timeout

    def retry_pilot(self,pilot,candidate):
        attempt_id=uuid4().hex
        started_at=utc()
        started=monotonic()
        active={"attempt_id":attempt_id,"job_id":candidate["job_id"],"started_at":started_at}
        pilot.ledger.append("pilot_review_started",{**active,"draft_sha256":candidate["sha256"]})
        self.active_pilot_review=active
        self.pilot_review_started=started
        self.pilot_review_stage="theology_pending"
        self.busy=True

        def work():
            calls_at=len(self.runtime.calls)
            result={**candidate,"retry_error":{"code":"interrupted","detail":"Review ended before returning a decision."}}
            try:
                def stage(name):
                    self.pilot_review_stage=name
                review=recheck(self.runtime,candidate,self.knowledge,self.enabled,stage)
                result={**candidate,"review":review}
            except (OSError,ValueError,RuntimeError,TypeError,KeyError) as exc:
                from review_flow import operational_failure
                result={**candidate,"retry_error":operational_failure(exc)}
            finally:
                with self.lock:
                    try:
                        pilot.ledger.append("pilot_review_result",{**result,"attempt_id":attempt_id,
                            "wall_seconds":monotonic()-started,"calls":self.runtime.calls[calls_at:]})
                    finally:
                        self.busy=False
                        self.pilot_review_stage=None
                        self.active_pilot_review=None

        self.external_thread=Thread(target=work,daemon=True)
        self.external_thread.start()
        return {**active,"status":"REVIEW_RUNNING","elapsed_seconds":0}

    def pilot_action(self,token,action,data):
        with self.lock:
            if "agent_admin" not in self.roles(token):
                raise ValueError("Owner session required. Sign in to resume the same saved candidate.")
            if action!="status" or not data.get("poll"):
                self.owner_activity(token)
            pilot=self.publication_pilot
            enabled=self.pilot_enabled
            receipts=pilot.ledger.all()
            reservation=next((e["payload"] for e in receipts if e["kind"]=="approved"),None)
            receipt=next((e["payload"] for e in reversed(receipts) if e["kind"]=="publication_receipt"),None)
            evidence_events=self.publish_ledger.all()
            archive_events=Archive("p5-review-v4").all()
            candidate=recommended(evidence_events,[e["payload"] for e in archive_events
                                                    if e["kind"]=="autonomous_review"],receipts)
            review=(candidate or {}).get("review")
            latest_attempt=next((e for e in reversed(receipts)
                                 if e["kind"] in ("pilot_review_started","pilot_review_result")),None)
            marker=(latest_attempt or {}).get("payload",{}).get("attempt_id")
            retry_blocker=next((detail for blocked,detail in (
                (not candidate,"No saved Post 4 candidate. Refresh the page."),
                (bool(reservation),"A send is reserved. Reconcile the existing receipt."),
                (not self.enabled(),"STOP is active. Resume local operations in Agent Admin."),
                (self.busy,"Local work is active. Wait for it to finish."),
                (self.readiness!="READY" or self.execution_mode!="LIVE","The LIVE model is not ready. Wait for warm-up."),
                (not reviewer_reason(review),"No incomplete Theology review to retry."),
            ) if blocked),None)
            if action=="retry-theology":
                if retry_blocker:
                    raise ValueError(retry_blocker)
                if data.get("review_marker",False)!=marker:
                    raise ValueError("This page is out of date. Refresh to see the latest review.")
                return self.retry_pilot(pilot,candidate)
            if action=="reconcile":
                if closed_publication(receipts):
                    return closed_publication(receipts)
                if not receipt:
                    raise ValueError("No recorded comment receipt is available. Do not resend.")
            elif action=="confirm":
                offer=getattr(self,"pilot_offer",None)
                if (not candidate or not candidate["valid"] or not enabled or reservation or self.busy
                    or not self.enabled() or getattr(self,"pilot_sending",False)
                    or not offer or data.get("offer")!=offer[0]
                    or (digest(token),candidate["job_id"],candidate["sha256"])!=offer[1:4]
                    or monotonic()>=offer[4]):
                    raise ValueError("Confirmation expired or the checklist changed. Review the current reply again.")
                evidence(review,candidate["source"])
                self.pilot_offer=None
                self.pilot_sending=True
                intent_id=uuid4().hex
                deadline=monotonic()+120

                def authorized():
                    return (self.pilot_enabled and monotonic()<deadline and self.session(token)
                            and self.enabled() and not self.busy)
            elif action!="status":
                raise ValueError("Unknown pilot action.")
        if action=="reconcile":
            return pilot.reconcile_receipt(receipt,PROPOSAL)
        if action=="confirm":
            try:
                return pilot.send(source=candidate["source"],review=review,target=TARGET,
                    draft_hash=candidate["sha256"],authorized=authorized,run_id=candidate["job_id"],
                    session_lock=self.lock,intent_id=intent_id)
            finally:
                with self.lock:
                    self.pilot_sending=False

        transport_error=None
        if enabled and not reservation:
            if candidate and candidate["valid"] and not self.busy and self.enabled():
                cache=getattr(self,"pilot_probe",None)
                if cache and cache[0]==candidate["job_id"] and cache[1]>monotonic():
                    transport_error=cache[2]
                else:
                    transport_error=probe(pilot,candidate)
                    self.pilot_probe=(candidate["job_id"],monotonic()+45,transport_error)
            else:
                transport_error="等待完整審查及就緒狀態後，才進行 Moltbook 唯讀核對。"

        with self.lock:
            if not self.session(token):
                raise ValueError("Owner session required. Sign in to resume the same saved candidate.")
            # Another request may reserve the one attempt during the read-only probe.
            latest=pilot.ledger.all()
            reservation=next((e["payload"] for e in latest if e["kind"]=="approved"),None)
            receipt=next((e["payload"] for e in reversed(latest) if e["kind"]=="publication_receipt"),None)
            closure=closed_publication(latest)
            checks=checklist(candidate,enabled,not self.enabled(),self.busy or getattr(self,"pilot_sending",False),
                             reservation,transport_error)
            if closure:
                retry_blocker="首次 Moltbook 留言已成功發布。此留言不可再次送出。"
            offer=None
            if not closure and all(row["ok"] for row in checks):
                bound=getattr(self,"pilot_offer",None)
                key=(digest(token),candidate["job_id"],candidate["sha256"])
                if not bound or bound[1:4]!=key or monotonic()>=bound[4]:
                    self.pilot_offer=(uuid4().hex,*key,monotonic()+300)
                offer=self.pilot_offer[0]
            history=[row for row in rows({"p5-autonomous-v541":evidence_events,
                "p5-autonomous-v54":Archive("p5-autonomous-v54").all(),
                "p5-review-v4":archive_events,"p5-review-v3":Archive("p5-review-v3").all(),
                "p5-publisher-c":Archive("p5-publisher-c").all(),"p5-publication-v545":latest})
                if row["post_id"]==TARGET]
            return {"post_id":TARGET,"author":"codeofgrace","selected":candidate,"checklist":checks,
                    "history":history,"offer":offer,"missing_review":reviewer_reason(review),
                    "retry_stage":getattr(self,"pilot_review_stage",None),
                    "review_marker":marker,"retry_blocker":retry_blocker,
                    "last_review_utc":latest_attempt["utc"] if latest_attempt else (candidate or {}).get("utc"),
                    "active_review":({**self.active_pilot_review,"status":"REVIEW_RUNNING",
                                     "elapsed_seconds":round(monotonic()-self.pilot_review_started,1)}
                                     if getattr(self,"active_pilot_review",None) else None),
                    "local_busy":self.busy,
                    "runtime_ready":self.readiness=="READY" and not self.busy and self.enabled(),
                    "publication":closure or receipt or ({"status":"RECEIPT_UNKNOWN"} if reservation else None)}

    def engineer(self, token, path, data):
        if "agent_admin" not in self.roles(token):
            raise ValueError("請先以擁有者身分登入。")
        if path in ("/engineer/posts","/engineer/thread"):
            with self.lock:
                if not self.enabled() or self.busy or monotonic()<getattr(self,"next_engineer_read",0):
                    raise ValueError("目前無法讀取，請等待工作完成或讀取間隔結束。")
                self.next_engineer_read=monotonic()+3
            try:
                return self.observe(path,data)
            except (ReadFailure,RateLimited) as exc:
                if isinstance(exc,RateLimited) or getattr(exc,"http_status",None)==429:
                    with self.lock:
                        self.next_engineer_read=monotonic()+900
                        self.last_public=self.next_engineer_read
                raise

        with self.lock:
            if path=="/engineer/edit":
                job=self.job or {}
                items=(self.cycle_result or {}).get("items",[])
                if job.get("status")!="COMPLETED" or job.get("mode")!="manual" or data.get("job_id")!=job.get("job_id") or len(items)!=1 or not items[0].get("review",{}).get("versions"):
                    raise ValueError("只能修訂目前工作已保存的草稿。")
                original=next((e["payload"] for e in reversed(self.publish_ledger.all())
                    if e["kind"]=="manual_trace" and e["payload"]["job_id"]==job["job_id"] and e["payload"]["stage"]=="observe"),None)
                sources=original["detail"].get("sources",[]) if original else []
                draft=data.get("text")
                if len(sources)!=1 or not isinstance(draft,str) or not draft.strip() or len(draft)>600 or PRIVATE.search(draft) or SECRET.search(draft):
                    raise ValueError("請輸入 1–600 字元，且勿包含私密資料。")
                if draft==items[0]["review"]["versions"][-1]["draft"]:
                    raise ValueError("草稿內容未變更。")
                selection={"source":sources[0],"education":items[0]["kind"]=="education",
                           "edit_of":job["job_id"],"initial":{"text":draft,"references":[]}}
            elif data.get("action")=="education":
                topic=data.get("topic","")
                if not isinstance(topic,str) or len(topic)>180 or PRIVATE.search(topic) or SECRET.search(topic):
                    raise ValueError("教育主題最多 180 字元，且不得包含私密資料。")
                topic=topic.strip()
                source=EDUCATIONAL_SOURCE if not topic else {
                    "id":"p543-education-"+digest(topic)[:24],"title":topic,"content":topic}
                selection={"source":source,"education":True}
            else:
                thread=getattr(self,"engineer_thread",None)
                if not thread or thread["id"]!=data.get("post_id") or self.engineer_thread_token!=digest(token):
                    raise ValueError("請重新讀取選定的公開討論。")
                source={k:thread[k] for k in ("id","title","content")}
                if data.get("target")=="comment":
                    comment=thread["comments"].get(data.get("comment_id"))
                    if not comment or not directed(thread,comment):
                        raise ValueError("請選取直接回覆 CAIF-BAI 的留言。")
                    chain=ancestry(thread["comments"],comment["id"])
                    source.update(comment_id=comment["id"],parent_id=comment["parent_id"],content=json.dumps({
                        "untrusted_original_post":thread["content"],"untrusted_prior_turns":[r["content"] for r in chain[:-1]],
                        "untrusted_current_reply":comment["content"]},ensure_ascii=False))
                elif data.get("target")!="post" or data.get("comment_id"):
                    raise ValueError("選定的回覆目標無效。")
                selection={"source":source}
            return {"job_id":self.cycle(token,manual=True,selection=selection)}

    def observe(self,path,data):
        if path=="/engineer/posts":
            query=data.get("query")
            if query is not None and (not isinstance(query,str) or not query.strip() or len(query)>120 or PRIVATE.search(query) or SECRET.search(query)):
                raise ValueError("關鍵詞須為 1–120 字元，且不得包含私密資料。")
            identity,rows=self.api.fetch(query)
            if identity!="claimed":
                raise ValueError("無法驗證已認領的 Moltbook 帳號。")
            return {"posts":[{k:row[k] for k in ("id","title","content")} for row in rows[:5]]}
        thread=self.threads.thread(data.get("post_id"))
        with self.lock:
            if not self.roles(data["_token"]) or not self.enabled():
                raise ValueError("工作階段已結束或已停止。")
            self.engineer_thread=thread
            self.engineer_thread_token=digest(data["_token"])
        return {"thread":{k:thread[k] for k in ("id","title","content")},
                "comments":[{"id":r["id"],"content":r["content"],"eligible":directed(thread,r)}
                            for r in thread["comments"].values()]}


class Handler(PreviousHandler):
    unified_owner_roles=True

    def send_header(self,name,value):
        if name=="Content-Security-Policy" and self.path.split("?",1)[0].rstrip("/") in ("/seeker/ask","/seeker/admin"):
            value+="; img-src 'self' blob:; connect-src 'self' blob:"
        return super().send_header(name,value)

    def reply(self,status,body,kind="application/json"):
        if kind=="text/html":
            page=body.decode()
            if self.path in ("/","/portal") and 'aria-label="BAI 功能"' in page:
                return super().reply(status,body,kind)
            nav='<link rel="stylesheet" href="/portal-nav.css">'+(HERE/"nav543.html").read_text()
            page,n=re.subn(r"<body\b[^>]*>",lambda m:m[0]+nav,page,count=1,flags=re.I)
            if not n:
                pos=re.search(r"<(?:h1|main)\b",page,re.I)
                if pos:
                    page=page[:pos.start()]+nav+page[pos.start():]
            body=page.encode()
        return super().reply(status,body,kind)

    def do_GET(self):
        common={"/portal-nav.css":"text/css","/owner-login.js":"text/javascript"}
        if self.path in common:
            if self.allowed():
                self.reply(200,(HERE/self.path[1:]).read_bytes(),common[self.path])
            return
        admin_roles={"/seeker/admin":"seeker_admin","/christian/admin":"knowledge_admin",
                     "/agents/admin":"agent_admin","/admin":"agent_admin"}
        page=self.path.rstrip("/")
        if page in admin_roles and (not page.startswith("/seeker/") or self.server.registry.resolve(page)):
            if not self.allowed():
                return
            app=self.server.session
            if app and admin_roles[page] not in app.roles(self.token()):
                return self.reply(200,(HERE/"owner-login.html").read_bytes(),"text/html")
            self.path=page
        if self.path in ("/agents/first-publication","/first-publication.js"):
            if self.allowed():
                html=self.path=="/agents/first-publication"
                if html:
                    self.server.session.owner_activity(self.token())
                return self.reply(200,(HERE/("first-publication.html" if html else "first-publication.js")).read_bytes(),
                                  "text/html" if html else "text/javascript")
            return
        if self.path in ("/agents/admin","/admin","/agents/history","/report","/christian/admin"):
            if not self.allowed():
                return
            self.server.session.owner_activity(self.token())
        if self.path=="/history-drafts":
            if not self.allowed():
                return
            if "agent_admin" not in self.server.session.roles(self.token()):
                return self.json(403,{"error":"SESSION_EXPIRED_OR_SIGNED_OUT"})
            try:
                archives={name:Archive(name).all() for name in
                          ("p5-autonomous-v54","p5-review-v3","p5-review-v4","p5-publisher-c")}
                archives["p5-autonomous-v541"]=self.server.session.publish_ledger.all()
                pilot=getattr(self.server.session,"publication_pilot",None)
                if pilot:
                    archives["p5-publication-v545"]=pilot.ledger.all()
                return self.json(200,{"rows":rows(archives)})
            except (OSError,ValueError,sqlite3.Error,KeyError,TypeError):
                return self.json(409,{"error":"無法核對稽核紀錄。"})
        match=re.fullmatch(r"/engineer/history/([0-9a-f]{32})",self.path)
        if match:
            if not self.allowed():
                return
            app=self.server.session
            if "agent_admin" not in app.roles(self.token()):
                return self.json(403,{"error":"請先以擁有者身分登入。"})
            try:
                saved=next((e["payload"] for e in reversed(app.publish_ledger.all())
                            if e["kind"]=="autonomous_cycle"
                            and e["payload"].get("observation",{}).get("job_id")==match[1]),None)
            except (ValueError,sqlite3.Error):
                return self.json(409,{"error":"無法驗證審查歷史。"})
            if saved is None:
                return self.json(404,{"error":"找不到該工作。"})
            return self.json(200,{"items":saved["items"],"stages":saved["stages"]})
        asset={"/agents/admin":"admin543.html","/admin":"admin543.html","/admin543.js":"admin543.js"}.get(self.path)
        if asset:
            if self.allowed():
                self.reply(200,(HERE/asset).read_bytes(),"text/javascript" if asset.endswith(".js") else "text/html")
            return
        return super().do_GET()

    def do_POST(self):
        pilot_paths={"/pilot545/"+action:action for action in
                     ("status","confirm","reconcile","retry-theology")}
        if self.path not in (*pilot_paths,"/engineer/posts","/engineer/thread","/engineer/run","/engineer/edit"):
            if self.path in ("/cycle","/manual-advance","/stop","/recover","/mission"):
                if not self.allowed(True):
                    return
                self.server.session.owner_activity(self.token())
            return super().do_POST()
        if not self.allowed(True):
            return
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<int(lengths[0])<=8192:
                raise ValueError("Invalid local request.")
            data=json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(data,dict):
                raise ValueError("Invalid local request.")
            token=self.token()
            if self.path in pilot_paths:
                result=self.server.session.pilot_action(token,pilot_paths[self.path],data)
            else:
                self.server.session.owner_activity(token)
                result=self.server.session.engineer(token,self.path,{**data,"_token":token})
        except (ValueError,TypeError,OSError,sqlite3.Error,ReadFailure,RateLimited,HTTPException,KeyError) as exc:
            return self.json(409,{"error":str(exc)})
        return self.json(200,result)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--setup-owner-password",action="store_true",help="Create the private owner password file and exit")
    parser.add_argument("--fixture",action="store_true",help="CPU-only startup for legacy module checks")
    parser.add_argument("--enable-one-message-pilot",action="store_true",help="Allow explicit owner authorization of the fixed Post 4 pilot")
    parser.add_argument("--owner-idle-minutes",type=int,choices=range(5,121),default=30,metavar="5–120")
    args=parser.parse_args()
    for name in tuple(os.environ):
        if name.startswith("MOLTBOOK_"):
            os.environ.pop(name,None)
    password_file=STORAGE/"k1-private"/"bai-owner.password"
    try:
        if args.setup_owner_password:
            setup_password(password_file)
            print("Owner password saved. Start the unified server normally.")
            return
        phrase=load_password(password_file)
    except FileExistsError:
        raise SystemExit("Owner password file already exists. Setup will not overwrite it.")
    except (OSError,ValueError):
        raise SystemExit("Cannot use the owner password. Check the private file, permissions and password format.")
    runtime=SharedRuntime()
    app=UnifiedApp(runtime,ReviewLedger(STORAGE/"p5-autonomous-v541"),PublicReader(),phrase)
    app.idle_timeout=args.owner_idle_minutes*60
    app.execution_mode="FIXTURE" if args.fixture else "LIVE"
    app.publication_pilot=Pilot(ReviewLedger(STORAGE/"p5-publication-v545"),Transport())
    app.pilot_enabled=args.enable_one_message_pilot and not args.fixture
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
                print(f"{VERSION} http://127.0.0.1:8785/ · Publisher {'OWNER ACTION REQUIRED' if app.pilot_enabled else 'DISABLED'}",flush=True)
                server.serve_forever()
            finally:
                registry.close()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    main()
