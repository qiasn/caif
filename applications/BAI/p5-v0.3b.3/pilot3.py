"""Versioned UI and job state for attributed Gospel review."""
import os
import json
from datetime import datetime, timezone
from threading import Thread
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from review_flow import HERE, POLICY, PRIVATE, run
from autonomous import Autonomous, AutonomousLedger, Handler as PriorHandler, PublicReader, ROOT, SECRET
from workflow import AutonomousRuntime
from governed import server_for
from participation import ReadFailure, checksum


CODE_VERSION = "P5.3b.7"


class ReviewLedger(AutonomousLedger):
    def reserve(self,post_id,policy,*,research=False):
        now=datetime.now(timezone.utc)
        day=now.date().isoformat()
        category="research" if research else "normal"
        limit=None if research else policy["daily_draft_budget"]
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            records=list(self.records(db))
            reservations=[event["payload"] for event in records if event["kind"]=="reservation"]
            for row in reservations:
                row.setdefault("category","research" if row["id"].startswith("research:") else "normal")
            matching=[row for row in reservations if row["category"]==category]
            if limit is not None and sum(row["day"]==day for row in matching)>=limit:
                return "normal_daily_budget"
            if any(row["id"]==post_id for row in matching):
                return "already_processed"
            payload=dict(day=day,id=post_id,category=category,limit=limit,
                         policy=policy["version"],policy_sha256=checksum(policy))
            # Read the stored digest because legacy payloads lack a category.
            latest=db.execute("SELECT digest FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            item=dict(kind="reservation",payload=payload,previous=latest[0] if latest else "",
                      utc=now.isoformat())
            db.execute("INSERT INTO audit(body,digest) VALUES (?,?)",(json.dumps(item),checksum(item)))
        return None


class Pilot3(Autonomous):
    job=None

    def __init__(self,*args):
        super().__init__(*args)
        self.started_at=datetime.now(timezone.utc).isoformat()

    def replay_sources(self):
        return {payload["destination"]:payload
                for event in self.ledger.all() if event["kind"]=="autonomous_review"
                and not (payload:=event["payload"]).get("research")
                and payload["source"].get("content")}

    def replay(self,post_id):
        with self.lock:
            if self.busy or not self.enabled():
                raise ValueError("請等候目前操作完成，並確認自動審查已啟用。")
            parent=self.replay_sources().get(post_id)
            if parent is None:
                raise ValueError("沒有可重測的完整來源紀錄。")
            source=parent["source"]
            expected=parent["review"].get("source_sha256")
            if expected!=checksum({k:source[k] for k in ("id","title","content")}):
                raise ValueError("儲存的來源雜湊不符。")
            self.busy=True
            self.operation="research_replay"
            self.connection.pop("error",None)
            self.external_thread=Thread(target=self.external_work,
                args=("research_replay",source,parent["job_id"]),daemon=True)
            self.external_thread.start()

    def enabled(self):
        return POLICY["enabled"] and not (self.ledger.path.parent/"disabled").exists()

    def disable(self):
        (self.ledger.path.parent/"disabled").touch(mode=0o600)
        self.ledger.append("emergency_disable",{"policy":POLICY["version"],"policy_sha256":checksum(POLICY)})

    def public_state(self):
        state=super().public_state()
        with self.lock:
            try:
                options=[{k:row["source"][k] for k in ("id","title")} for row in self.replay_sources().values()]
            except (ValueError,sqlite3.Error):
                options=[]
            return {**state,"job":self.job,"policy":POLICY["version"],"replay_options":options,
                    "code_version":CODE_VERSION,"started_at":self.started_at}

    def external_work(self,operation,post,query):
        if operation not in ("draft","research_replay"):
            return super().external_work(operation,post,query)
        research=operation=="research_replay"
        job_id=uuid4().hex
        def progress(phase):
            with self.lock:
                self.job={"id":job_id,"phase":phase,"post_id":post["id"]}
                if phase=="reading":
                    self.preview=None
        progress("reading")
        source={key:post.get(key) for key in ("id","title","author")}
        decision=dict(status="SKIPPED",reason=None,versions=[],policy=POLICY["version"],
                      policy_sha256=checksum(POLICY),changed_revisions=0,revision_needed=False)
        terminal="skipped"
        try:
            reservation_id=f"research:{job_id}" if research else post["id"]
            reservation=self.ledger.reserve(reservation_id,POLICY,research=research) if self.enabled() else "emergency_disabled"
            if reservation:
                decision["reason"]=reservation
            else:
                full={k:post[k] for k in ("id","title","content")} if research else self.api.full_post(post["id"])
                decision=run(self.runtime,full,enabled=self.enabled,progress=progress)
                text=full["title"]+"\n"+full["content"]
                if len(text)<=5500 and not SECRET.search(text) and not PRIVATE.search(text):
                    source.update(title=full["title"],content=full["content"])
                if decision["status"]=="LOCAL_PASS":
                    terminal="complete"
                elif decision["reason"]=="model_or_validation_failure":
                    terminal="error"
        except ReadFailure as exc:
            decision.update(reason=exc.code,http_status=exc.http_status)
            terminal="error"
        except (ValueError,OSError,sqlite3.Error):
            decision["reason"]="local_workflow_error"
            terminal="error"
        finally:
            try:
                progress("saving")
                self.runtime.close()
                payload=dict(job_id=job_id,source=source,destination=post["id"],review=decision,
                             code_version=CODE_VERSION,research=research,parent_job_id=query if research else None)
                self.ledger.append("autonomous_review",payload)
                with self.lock:
                    self.preview=payload
            except (ValueError,OSError,sqlite3.Error):
                with self.lock:
                    self.connection["error"]="無法保存本機稽核紀錄。"
                terminal="error"
            finally:
                progress(terminal)
                with self.lock:
                    self.operation=None
                    self.busy=False


class Handler(PriorHandler):
    def do_POST(self):
        if self.path!="/research-replay":
            return super().do_POST()
        if not self.allowed(True):
            return
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<int(lengths[0])<=256:
                raise ValueError("要求格式不符。")
            body=json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(body,dict) or set(body)!={"id"} or not isinstance(body["id"],str):
                raise ValueError("要求格式不符。")
            self.server.session.replay(body["id"])
        except (ValueError,sqlite3.Error) as exc:
            self.json(400,{"error":str(exc)})
        else:
            self.json(202,{"ok":True})

    def do_GET(self):
        if self.path not in ("/moltbook","/participation.js"):
            return super().do_GET()
        if not self.allowed():
            return
        name,kind=("participation.html","text/html") if self.path=="/moltbook" else ("participation.js","text/javascript")
        self.reply(200,(HERE/name).read_bytes(),kind)


if __name__=="__main__":
    for name in ("MOLTBOOK_API_KEY","MOLTBOOK_APP_KEY","MOLTBOOK_AGENT_API_KEY"):
        os.environ.pop(name,None)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    app=Pilot3(AutonomousRuntime(),ReviewLedger(Path("/mnt/ai-models/bai-evaluation/p5-review-v4")),PublicReader())
    try:
        with server_for(app,8785) as server:
            server.RequestHandlerClass=Handler
            print("P5.3b.7 http://127.0.0.1:8785/",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()
