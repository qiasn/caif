"""Read-only autonomous prototype, using the existing reader and dialogue pages."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException

from workflow import AutonomousRuntime, HERE, POLICY, PRIVATE, run
from observation import SECRET
from governed import Governed, GovernedHandler, server_for
from participation import HOST, POST_ID, ROOT, Ledger, ReadAPI, ReadFailure, checksum, read_key

STATE = ROOT / "autonomous"


class PublicReader(ReadAPI):
    def full_post(self,post_id):
        if not isinstance(post_id,str) or not POST_ID.fullmatch(post_id):
            raise ValueError("Invalid post ID")
        key=read_key(self.root)
        if not key:
            raise ReadFailure("AUTH_ERROR","尚未設定 Agent API 憑證。")
        try:
            with closing(self.connect(HOST,timeout=8)) as connection:
                connection.request("GET","/api/v1/posts/"+post_id,
                                   headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
                response=connection.getresponse()
                if response.status!=200:
                    code="AUTH_ERROR" if response.status in (401,403) else "API_ERROR"
                    raise ReadFailure(code,"無法讀取完整貼文。",response.status)
                raw=response.read(262145)
        except (OSError,HTTPException):
            raise ReadFailure("NETWORK_ERROR","無法連線至 Moltbook。") from None
        try:
            data=json.loads(raw)
            row=data["post"]
            if (len(raw)>262144 or data.get("success") is False or row["id"]!=post_id
                or row.get("is_deleted") is True or row.get("visibility","public")!="public"
                or not isinstance(row["title"],str) or not isinstance(row["content"],str)
                or not row["content"].strip()):
                raise ValueError("Unexpected post")
            return {k:row[k] for k in ("id","title","content")}
        except (ValueError,TypeError,KeyError):
            raise ReadFailure("PARSE_ERROR","無法核對完整公開貼文。",200) from None


class AutonomousLedger(Ledger):
    def reserve(self,post_id,policy):
        day=datetime.now(timezone.utc).date().isoformat()
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            records=list(self.records(db))
            reservations=[r["payload"] for r in records if r["kind"]=="reservation"]
            if sum(r["day"]==day for r in reservations)>=policy["daily_draft_budget"]:
                return "daily_budget"
            if any(r["id"]==post_id for r in reservations):
                return "already_processed"
            payload=dict(day=day,id=post_id,policy=policy["version"],policy_sha256=checksum(policy))
            item=dict(kind="reservation",payload=payload,previous=checksum(records[-1]) if records else "",
                      utc=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO audit(body,digest) VALUES (?,?)",(json.dumps(item),checksum(item)))
        return None


class Autonomous(Governed):
    def enabled(self):
        return POLICY["enabled"] and not (self.ledger.path.parent/"disabled").exists()

    def disable(self):
        (self.ledger.path.parent/"disabled").touch(mode=0o600)
        self.ledger.append("emergency_disable",{"policy":POLICY["version"],"policy_sha256":checksum(POLICY)})

    def public_state(self):
        return {**super().public_state(),"enabled":self.enabled(),"policy":POLICY["version"]}

    def external_work(self,operation,post,query):
        if operation!="draft":
            return super().external_work(operation,post,query)
        decision=dict(status="SKIPPED",versions=[],policy=POLICY["version"],policy_sha256=checksum(POLICY))
        source={k:post[k] for k in ("id","title","author")}
        try:
            reason=self.ledger.reserve(post["id"],POLICY) if self.enabled() else "emergency_disabled"
            if reason:
                decision["reason"]=reason
            else:
                full=self.api.full_post(post["id"])
                decision=run(self.runtime,full,enabled=self.enabled)
                public_text=full["title"]+"\n"+full["content"]
                if len(public_text)<=5500 and not SECRET.search(public_text) and not PRIVATE.search(public_text):
                    source.update(title=full["title"],content=full["content"])
        except ReadFailure as exc:
            decision.update(reason=exc.code,http_status=exc.http_status)
        except (ValueError,OSError,sqlite3.Error):
            decision["reason"]="local_workflow_error"
        finally:
            try:
                self.runtime.close()
                payload=dict(source=source,destination=post["id"],review=decision)
                self.ledger.append("autonomous_review",payload)
                with self.lock:
                    self.preview=payload
            except (OSError,ValueError,sqlite3.Error):
                with self.lock:
                    self.preview=None
                    self.connection["error"]="無法保存本機稽核紀錄。"
            finally:
                with self.lock:
                    self.busy=False
                    self.operation=None


class Handler(GovernedHandler):
    def do_GET(self):
        if self.path not in ("/moltbook","/participation.js"):
            return super().do_GET()
        if not self.allowed():
            return
        name,kind=("participation.html","text/html") if self.path=="/moltbook" else ("participation.js","text/javascript")
        self.reply(200,(HERE/name).read_bytes(),kind)

    def do_POST(self):
        if self.path!="/emergency-disable":
            return super().do_POST()
        if self.allowed(True):
            if self.headers.get("Transfer-Encoding") is not None or self.headers.get_all("Content-Length",[]) not in ([],["0"]):
                self.json(400,{"error":"此操作不接受內容。"})
                return
            self.server.session.disable()
            self.json(200,{"ok":True})


if __name__=="__main__":
    for name in ("MOLTBOOK_API_KEY","MOLTBOOK_APP_KEY","MOLTBOOK_AGENT_API_KEY"):
        os.environ.pop(name,None)
    # The existing owner-only key directory is reused; the audit is separate.
    ROOT.mkdir(mode=0o700,exist_ok=True)
    session=Autonomous(AutonomousRuntime(),AutonomousLedger(STATE),PublicReader())
    try:
        with server_for(session,8785) as server:
            server.RequestHandlerClass=Handler
            print("P5.3b.2 http://127.0.0.1:8785/",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        session.close()
