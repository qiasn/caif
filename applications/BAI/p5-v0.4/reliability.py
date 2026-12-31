"""Durable P5.4.1 job lifecycle, independent of browser polling."""
from datetime import datetime, timezone
import sqlite3
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

from server54 import App, STORAGE, ReadFailure, RateLimited
from cycle import execute, live_observations
from review_flow import PRIVATE, SECRET

VERSION="P5.4.1"
PAUSED="PAUSED_FOR_INSPECTION"
ACTIVE={"RUNNING",PAUSED,"STOP_REQUESTED"}
TERMINAL={"STOPPED","COMPLETED","FAILED"}
CYCLE_LIMIT=180


def utc():
    return datetime.now(timezone.utc).isoformat()


class JobDeadline(Exception):
    pass


class JobStopped(Exception):
    pass


class ReliableApp(App):
    def __init__(self,*args):
        super().__init__(*args)
        events=self.publish_ledger.all()
        self.job=next((e["payload"] for e in reversed(events) if e["kind"]=="job_state"),None)
        if self.job and self.job["status"]=="COMPLETED":
            self.cycle_result=next((e["payload"] for e in reversed(events) if e["kind"]=="autonomous_cycle"
                and e["payload"].get("observation",{}).get("job_id")==self.job["job_id"]),None)
        self.last_browser_update=None
        self.step_event=Event()
        self.manual_waiting=False
        self.pause_started=None
        self.paused_seconds=0
        self.manual_trace=[e["payload"] for e in events if e["kind"]=="manual_trace"
                           and self.job and e["payload"]["job_id"]==self.job.get("job_id")]
        self.inherited_stop=(STORAGE/"p5-autonomous-v54/disabled").exists() and not any(
            e["kind"]=="autonomous_recovery" for e in events)

    def enabled(self):
        return not self.inherited_stop and super().enabled()

    def recover_interrupted_job(self):
        with self.lock:
            if self.job and self.job["status"] in ACTIVE:
                self.transition("FAILED","interrupted","Previous server stopped before the job reached a terminal state.")

    def transition(self,status,stage,reason=None,**extra):
        """Caller holds the lock. Write once, then expose the same state to clients."""
        entry={**(self.job or {}),**extra,"status":status,"stage":stage,"reason":reason,
               "updated_at":utc(),"monotonic_seconds":monotonic()}
        self.publish_ledger.append("job_state",entry)
        self.job=entry
        self.thread_stage=stage

    def login(self,phrase):
        # Login governs owner controls. Local jobs have a separate execution budget.
        import hmac
        import secrets
        from server54 import digest, TTL
        if not isinstance(phrase,str) or not hmac.compare_digest(phrase.encode(),self.phrase.encode()):
            raise ValueError("Owner authentication failed.")
        with self.lock:
            token=secrets.token_urlsafe(32)
            self.session_hash=digest(token)
            self.expires=monotonic()+getattr(self,"idle_timeout",TTL)
            return token

    def cycle(self,token,*,manual=False,post_id=None,selection=None):
        with self.lock:
            if not self.session(token):
                raise ValueError("Sign in before running a cycle.")
            if self.busy or not self.enabled() or self.readiness!="READY":
                raise ValueError("Wait for READY or recover from the emergency stop.")
            now=monotonic()
            if self.mission is None:
                default={"scope":"saved","strategies":["clarification","questions","ethical_reflection"],"daily_limit":5}
                self.publish_ledger.append("mission_selected",default)
                self.mission=default
            mission=dict(self.mission)
            if post_id is not None and (not manual or mission["scope"]!="saved"
                    or not any(row["id"]==post_id for row in self.saved_posts())):
                raise ValueError("Choose a saved source for manual inspection.")
            self.step_event.clear()
            self.manual_waiting=False
            self.manual_trace=[]
            if not selection and mission["scope"]=="public" and now<self.last_public:
                raise ValueError("Public read cooldown is active.")
            old=self.job
            self.job=None
            try:
                self.transition("RUNNING","observe",job_id=uuid4().hex,started_at=utc(),
                                mission=mission,version=getattr(self,"version",VERSION),
                                mode="manual" if manual else "automatic",selected_post_id=post_id,
                                execution_mode=getattr(self,"execution_mode","UNRECORDED"),
                                source_kind=("education" if selection.get("education") else "selected_public") if selection else None,
                                edit_of=selection.get("edit_of") if selection else None)
            except Exception:
                self.job=old
                raise
            if not selection and mission["scope"]=="public":
                self.last_public=now+60
            self.busy=True
            self.job_started=now
            self.pause_started=None
            self.paused_seconds=0
            self.thread_error=None
            self.cycle_result=None
            job_id=self.job["job_id"]
            self.external_thread=Thread(target=self.run_job,args=(job_id,mission,manual,post_id,selection),daemon=True)
            self.external_thread.start()
            return job_id

    def timing(self):
        if self.job_started is None:
            return {k:self.job.get(k) if self.job else None
                    for k in ("wall_seconds","execution_seconds","inspection_seconds")}
        now=monotonic()
        wall=now-self.job_started
        paused=self.paused_seconds+(now-self.pause_started if self.pause_started is not None else 0)
        return {"wall_seconds":wall,"execution_seconds":max(0,wall-paused),"inspection_seconds":paused}

    def advance(self,token,job_id=None,pause_at=None):
        with self.lock:
            if (not self.session(token) or not self.job or self.job["status"]!=PAUSED
                or job_id is not None and (job_id,pause_at)!=(self.job["job_id"],self.job["updated_at"])):
                raise ValueError("No matching paused stage is ready for advancement.")
            at=monotonic()
            self.transition("RUNNING",self.job["stage"])
            self.paused_seconds+=at-self.pause_started
            self.pause_started=None
            self.manual_waiting=False
            self.step_event.set()

    def run_job(self,job_id,mission,manual=False,post_id=None,selection=None):
        def checkpoint():
            with self.lock:
                if self.job["job_id"]!=job_id or self.job["status"]=="STOP_REQUESTED":
                    raise JobStopped
                if self.timing()["execution_seconds"]>=CYCLE_LIMIT:
                    raise JobDeadline("The cycle exceeded its local time budget.")
                if not self.enabled():
                    self.transition("STOP_REQUESTED",self.job["stage"],"emergency_stop")
                    raise JobStopped

        def trace(stage,detail):
            if not manual:
                return
            import json
            encoded=json.dumps(detail,ensure_ascii=False)
            if SECRET.search(encoded) or PRIVATE.search(encoded):
                detail={"withheld":"private_information_pattern"}
            record={"job_id":job_id,"stage":stage,"at":utc(),"detail":detail}
            with self.lock:
                self.publish_ledger.append("manual_trace",record)
                self.manual_trace.append(record)

        def progress(stage):
            checkpoint()
            with self.lock:
                if self.job["status"]=="STOP_REQUESTED":
                    raise JobStopped
                if manual:
                    self.step_event.clear()
                    self.transition(PAUSED,stage)
                    self.pause_started=monotonic()
                    self.manual_waiting=True
                else:
                    self.transition("RUNNING",stage)
            if manual:
                while not self.step_event.wait(0.2):
                    checkpoint()
                checkpoint()

        def allowed():
            checkpoint()
            return True

        class TimedRuntime:
            def __init__(inner,runtime):
                inner.runtime=runtime
                inner.calls=runtime.calls
            def __call__(inner,*args):
                checkpoint()
                at=monotonic()
                role,payload,schema=args
                try:
                    from contextlib import nullcontext
                    with getattr(inner.runtime,"lock",nullcontext()):
                        checkpoint()
                        answer=inner.runtime(*args)
                except (ValueError,RuntimeError,OSError) as exc:
                    from review_flow import operational_failure
                    trace(role,{"input":payload,"error":operational_failure(exc),"seconds":monotonic()-at})
                    raise
                trace(role,{"input":payload,"output":answer,"seconds":monotonic()-at})
                return answer

        terminal,reason="FAILED","unexpected_worker_exit"
        try:
            self.runtime.calls.clear()
            self.threads.timings.clear()
            checkpoint()
            observed=monotonic()
            if selection:
                sources=[selection["source"]]
            elif mission["strategies"]==["silence"]:
                sources=[]
            elif mission["scope"]=="saved":
                sources=self.saved_posts()
            else:
                sources=live_observations(self.api,self.threads,allowed)
            if post_id is not None:
                sources=[row for row in sources if row["id"]==post_id]
            trace("observe",{"sources":sources,"seconds":monotonic()-observed})
            report=execute(TimedRuntime(self.runtime),self.publish_ledger,sources,mission,
                           selection=selection,knowledge=self.knowledge,enabled=allowed,progress=progress,review_trace=trace if manual else None,
                           observation={"seconds":monotonic()-observed,"thread_api":list(self.threads.timings),
                                        "job_id":job_id})
            checkpoint()
            with self.lock:
                self.cycle_result=report
            if report.get("reviewer_timeouts") and not (report.get("local_replies") or report.get("educational_drafts")):
                terminal,reason="FAILED","Reviewer timed out; the cycle produced no passing candidate."
            else:
                terminal,reason="COMPLETED",None
        except JobStopped:
            terminal,reason="STOPPED",self.job.get("reason") or "emergency_stop"
        except JobDeadline as exc:
            terminal,reason="FAILED",str(exc)
        except (ReadFailure,RateLimited) as exc:
            reason=str(exc)
            with self.lock:
                if isinstance(exc,RateLimited) or getattr(exc,"http_status",None)==429:
                    self.last_public=monotonic()+900
        except Exception as exc:
            # Public diagnostics identify a failure without exposing prompt or credential content.
            reason=f"Local cycle failed ({type(exc).__name__})."
        finally:
            with self.lock:
                if self.job["status"]=="STOP_REQUESTED":
                    terminal,reason="STOPPED",self.job["reason"]
                try:
                    timing=self.timing()
                    self.transition(terminal,"terminal",reason,elapsed_seconds=timing["execution_seconds"],**timing)
                except (OSError,ValueError,sqlite3.Error):
                    self.job={**self.job,"status":"FAILED","stage":"terminal",
                              "reason":"Could not persist the terminal job state.","updated_at":utc()}
                self.busy=False
                self.manual_waiting=False
                self.job_started=None
                self.thread_stage=None

    def emergency_stop(self,token):
        with self.lock:
            if not self.session(token):
                raise ValueError("Owner session expired.")
            (self.publish_ledger.path.parent/"disabled").touch(mode=0o600)
            if self.job and self.job["status"] in ("RUNNING",PAUSED):
                self.transition("STOP_REQUESTED",self.job["stage"],"owner_stop")
            self.step_event.set()
            self.publish_ledger.append("autonomous_stop",{"version":VERSION,"at":utc()})

    def recover(self,token):
        with self.lock:
            if not self.session(token) or self.busy:
                raise ValueError("Sign in and wait for the job to finish before recovery.")
            self.publish_ledger.append("autonomous_recovery",{"version":VERSION,"at":utc()})
            (self.publish_ledger.path.parent/"disabled").unlink(missing_ok=True)
            self.inherited_stop=False

    def browser_update(self,token,job_id,server_updated_at,displayed_at=None):
        with self.lock:
            if (not self.session(token) or not self.job or self.job["job_id"]!=job_id
                or not isinstance(server_updated_at,str) or len(server_updated_at)>40):
                return
            current=self.job["updated_at"]
            if current!=server_updated_at:
                return
            key=(job_id,current)
            if self.last_browser_update==key:
                return
            try:
                browser_at=datetime.fromisoformat(displayed_at).isoformat()
            except (TypeError,ValueError):
                browser_at=None
            self.publish_ledger.append("job_view",{"job_id":job_id,"observed_state_at":current,
                "browser_reported_at":browser_at,"server_received_at":utc()})
            self.last_browser_update=key

    def state54(self,token):
        state=super().state54(token)
        with self.lock:
            job=self.job
            status=job["status"] if job else "IDLE"
            if self.busy and (not job or status in TERMINAL):
                status="RUNNING"
            elif not job and not self.busy and not self.enabled():
                status="STOPPED"
            elif not job and not self.busy and self.readiness=="ERROR":
                status="FAILED"
            timing=self.timing()
            state.update(version=VERSION,state=status,job=job,timing=timing,
                         elapsed_seconds=round(timing["execution_seconds"] or 0),
                         authentication="AUTHENTICATED" if state["authenticated"] else "SESSION_EXPIRED" if token else "SIGNED_OUT",next_eligible_seconds=max(0,int(self.last_public-monotonic())),
                         error=(job["reason"] if job and job["status"] in ("FAILED","STOPPED") else state["error"]))
            if state["authenticated"]:
                state["manual_waiting"]=self.manual_waiting
                state["manual_trace"]=list(self.manual_trace)
            if not state["authenticated"]:
                state.update(result=None,mission=None,startup=None,
                             job={k:job.get(k) for k in ("job_id","status","stage","updated_at")} if job else None)
            return state
