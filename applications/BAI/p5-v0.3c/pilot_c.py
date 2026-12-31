"""P5.3c loopback pilot. Thread processing is explicitly triggered."""
import argparse
from getpass import getpass
import hmac
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
from threading import Thread
from uuid import uuid4
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p5-v0.3b.3"))
from pilot3 import Pilot3, ReviewLedger, Handler as ReviewHandler, PublicReader, AutonomousRuntime, server_for
from review_flow import PRIVATE, SECRET, VERIFIER, content_hash, core_policy, dispatch_checks, run
from resident import Resident
from participation import read_key, checksum
from dialogue_publisher import Publisher, Transport, RateLimited, ancestry, directed, eligible, identifier, normalized, sha, original_hash, published_root


class Pilot(Pilot3):
    def __init__(self,runtime,ledger,public_reader,transport,publish_ledger,owner_secret=None):
        super().__init__(runtime,ledger,public_reader)
        self.transport=transport
        self.publisher=Publisher(publish_ledger,transport)
        self.publish_ledger=publish_ledger
        self.owner_secret=owner_secret
        self.scope=None
        self.discussion_thread=None
        self.dialogue=None
        self.thread_error=None
        self.read_block_until=0
        self.stopped_threads=set()
        self.target=None
        self.candidate=None
        self.authorized_candidate=None
        self.thread_stage=None
        self.prepare_status=None
        self.readiness="READY"
        self.startup_metrics=None
        self.knowledge=None
        self.job_started=None
        self.performance=None
        self.stage_events=[]

    def warm_start(self):
        with self.lock:
            self.readiness="BUSY"
            self.busy=True
            self.job_started=monotonic()
            self.thread_stage="startup_knowledge"
            self.external_thread=Thread(target=self.warm_start_work,daemon=True)
            self.external_thread.start()

    def warm_start_work(self):
        try:
            start=monotonic()
            self.knowledge=core_policy()
            if VERIFIER.verify("John 3:16")[0]["status"]!="verified":
                raise ValueError("Local Scripture readiness check failed.")
            knowledge_seconds=monotonic()-start
            with self.lock:
                self.thread_stage="loading_model"
            self.runtime.warmup()
            with self.lock:
                self.startup_metrics={"knowledge_seconds":knowledge_seconds,**self.runtime.initialization}
                self.readiness="READY"
        except (ValueError,RuntimeError,OSError,IndexError) as exc:
            with self.lock:
                self.thread_error=str(exc)
                self.readiness="ERROR"
        finally:
            with self.lock:
                self.busy=False
                self.thread_stage=None
                self.job_started=None

    def playback(self):
        # Outputs use an independent endpoint and can never populate a candidate.
        results=[]
        for event in reversed(self.ledger.all()+self.publish_ledger.all()):
            if event["kind"] not in ("autonomous_review","prepared_candidate","thread_review"):
                continue
            item=event["payload"]
            review=item.get("review",{})
            final=review.get("final")
            versions=review.get("versions",[])
            last=versions[-1] if versions else {}
            if (review.get("status")!="LOCAL_PASS" or not isinstance(final,str)
                or last.get("draft")!=final or last.get("sha256")!=content_hash(final)
                or last.get("checks")!=[] or (last.get("theology") or {}).get("decision")!="pass"
                or (last.get("governance") or {}).get("decision")!="pass"
                or not any(r.get("status")=="verified" for r in last.get("scripture",[]))):
                continue
            results.append({"label":"RECORDED PLAYBACK · 非即時推論",
                            "id":item.get("job_id") or item.get("id") or event["utc"],
                            "title":item.get("source",{}).get("title") or item.get("post_id") or item.get("target",{}).get("post_id"),
                            "utc":event["utc"],"draft":final,"scripture":last["scripture"]})
            if len(results)==12:
                break
        return results

    def public_state(self):
        state=super().public_state()
        with self.lock:
            return {**state,"code_version":"P5.3c-resident","publishing":self.scope is not None}

    def stop(self):
        with self.lock:
            self.scope=None
            self.authorized_candidate=None
            self.publish_ledger.append("publisher_stop",{})

    def disable(self):
        self.stop()
        super().disable()

    def thread_state(self):
        with self.lock:
            thread=self.discussion_thread
            events=self.publish_ledger.all()
            prior=next((e["payload"] for e in events if e["kind"]=="publisher_authorized"),None)
            root=published_root(events,prior) if prior and prior.get("mode")=="original" else None
            attempted={(e["payload"]["post_id"],e["payload"]["parent_id"])
                       for e in events if e["kind"]=="publish_attempt"}
            directed_ids=[cid for cid in self.eligible_comment_ids(thread,prior,root)
                          if (thread["id"],cid) not in attempted]
            target_attempted=bool(self.target and
                (self.target["post_id"],self.target["comment_id"]) in attempted)
            publish_stop=next((e["payload"]["reason"] for e in reversed(events)
                if self.target and e["kind"]=="conversation_stop"
                and e["payload"]["post_id"]==self.target["post_id"]),None)
            cooldown=max(0,30-(monotonic()-self.last_read)) if self.last_read is not None else 0
            return {"thread":thread,"published_root":root,"target":self.target,"candidate":self.candidate,
                    "authorized_candidate":self.authorized_candidate,
                    "stage":"loading_model" if getattr(self.runtime,"phase",None)=="loading" else self.thread_stage,
                    "target_attempted":target_attempted,"startup_failed":self.readiness=="ERROR",
                    "prepare_status":self.prepare_status,"publication_stop":publish_stop,
                    "readiness":("BUSY" if self.busy else ("ERROR" if self.thread_error else self.readiness)),
                    "model_ready":not isinstance(self.runtime,Resident) or self.runtime.process is not None,
                    "elapsed_seconds":int(monotonic()-self.job_started) if self.job_started is not None else 0,
                    "startup_metrics":self.startup_metrics,"performance":self.performance,
                    "api_timings":getattr(self.transport,"timings",[])[-6:],
                    "emergency_enabled":self.enabled(),"read_cooldown":int(max(cooldown,self.read_block_until-monotonic())+0.999),"directed_ids":directed_ids,"scope":self.scope,"error":self.thread_error,
                    "busy":self.busy,"dialogue":self.dialogue,"owner_controls":bool(self.owner_secret),
                    "history":[e["payload"] for e in events if e["kind"]=="publish_result"]}

    def authorize(self,data,*,prepared=False):
        supplied=data.get("secret")
        if (not self.owner_secret or not isinstance(supplied,str)
            or not hmac.compare_digest(supplied.encode(),self.owner_secret.encode())):
            raise ValueError("Publisher owner authorization failed.")
        with self.lock:
            if self.busy or self.scope or not self.enabled() or not self.discussion_thread:
                raise ValueError("Publisher is busy, enabled, or stopped by the emergency switch.")
            if prepared:
                candidate=self.candidate
                if (not candidate or candidate.get("publication") or candidate["id"]!=data.get("candidate_id")
                    or candidate["target"]!=self.target or candidate["review"]["status"]!="LOCAL_PASS"):
                    raise ValueError("Prepare and review the current passing candidate first.")
                data={**data,**candidate["target"]}
            post_id=identifier(data.get("post_id"))
            mode=data.get("mode","comment")
            thread=self.discussion_thread
            if post_id!=thread["id"]:
                raise ValueError("Authorization must match the loaded post.")
            if mode=="original":
                if data.get("comment_id") is not None or thread["author_id"]==thread["own_id"]:
                    raise ValueError("Select the original post by another agent.")
                scope=dict(mode="original",post_id=post_id,anchor_id=None,
                           peer_id=thread["author_id"],own_id=thread["own_id"],post_sha256=original_hash(thread))
            elif mode=="comment":
                anchor=identifier(data.get("comment_id"))
                row=thread["comments"].get(anchor)
                if not row or not directed(thread,row):
                    raise ValueError("Select a verified comment directed to CAIF-BAI.")
                scope=dict(post_id=post_id,anchor_id=anchor,peer_id=row["author_id"],own_id=thread["own_id"])
            else:
                raise ValueError("Invalid reply mode.")
            if post_id in self.stopped_threads:
                raise ValueError("This conversation has stopped.")
            events=self.publish_ledger.all()
            if prepared and any(e["kind"]=="publish_attempt" and e["payload"]["post_id"]==post_id
                    and e["payload"]["parent_id"]==data.get("comment_id") for e in events):
                raise ValueError("This target already has a recorded publication attempt.")
            if any(e["kind"]=="conversation_stop" and e["payload"]["post_id"]==post_id for e in events):
                raise ValueError("This conversation has a recorded stop.")
            prior=[e["payload"] for e in events if e["kind"]=="publisher_authorized"]
            if prior and prior[0]!=scope:
                root=published_root(events,prior[0]) if prior[0].get("mode")=="original" else None
                if mode!="comment" or not root or not eligible(prior[0],thread,row,root):
                    raise ValueError("The pilot is already bound to a different conversation.")
                scope=prior[0]
            self.publish_ledger.append("publisher_authorized",scope)
            self.scope=scope
            self.authorized_candidate=self.candidate["id"] if prepared else None

    def invalidate_target(self):
        if self.scope:
            self.publish_ledger.append("publisher_stop",{})
        self.scope=None
        self.target=None
        self.candidate=None
        self.authorized_candidate=None
        self.prepare_status=None

    @staticmethod
    def eligible_comment_ids(thread,scope,root):
        if not thread or scope and scope["post_id"]!=thread["id"]:
            return []
        return [row["id"] for row in thread["comments"].values() if
                (eligible(scope,thread,row,root) if scope else directed(thread,row))]

    def select_target(self,data):
        with self.lock:
            if self.busy:
                raise ValueError("Wait for the active job.")
            self.invalidate_target()
            thread=self.discussion_thread
            mode=data.get("mode")
            comment_id=data.get("comment_id")
            if not thread or thread["id"]!=data.get("post_id"):
                return
            if mode=="original" and comment_id is None and thread["author_id"]!=thread["own_id"]:
                self.target={"mode":mode,"post_id":thread["id"],"comment_id":None}
            elif mode=="comment":
                events=self.publish_ledger.all()
                prior=next((e["payload"] for e in events if e["kind"]=="publisher_authorized"),None)
                root=published_root(events,prior) if prior and prior.get("mode")=="original" else None
                if comment_id in self.eligible_comment_ids(thread,prior,root):
                    self.target={"mode":mode,"post_id":thread["id"],"comment_id":comment_id}

    @staticmethod
    def target_hash(thread,target):
        comment=target["comment_id"]
        return checksum({"post":original_hash(thread),"chain":ancestry(thread["comments"],comment) if comment else []})

    def prepare(self,target):
        with self.lock:
            if self.readiness=="ERROR":
                raise ValueError("Startup readiness failed. Restart after checking the startup error.")
            if self.busy or not self.enabled() or not self.target or target!=self.target:
                raise ValueError("Select a valid target and wait for an idle, enabled pilot.")
            # Preparing again always revokes authorization for the earlier text.
            if self.scope:
                self.publish_ledger.append("publisher_stop",{})
            self.scope=None
            self.authorized_candidate=None
            self.candidate=None
            self.busy=True
            self.thread_error=None
            self.thread_stage="queued"
            self.job_started=monotonic()
            self.stage_events=[("queued",self.job_started)]
            if isinstance(self.runtime,Resident):
                self.runtime.calls.clear()
            self.prepare_status="running"
            thread=self.discussion_thread
            self.external_thread=Thread(target=self.prepare_work,args=(thread,target),daemon=True)
            self.external_thread.start()

    def prepare_work(self,thread,target):
        terminal="failed"
        database_seconds=0
        try:
            self.dialogue=None
            if target["mode"]=="original":
                self.step_original(thread,None)
            else:
                self.step(thread,target["comment_id"],None)
            review=self.dialogue
            candidate={"id":uuid4().hex,"target":target,"source_sha256":self.target_hash(thread,target),
                       "review":review,"final_sha256":sha(review["final"]) if review.get("final") else None}
            with self.lock:
                self.thread_stage="saving"
            save_start=monotonic()
            self.publish_ledger.append("prepared_candidate",candidate)
            database_seconds=monotonic()-save_start
            with self.lock:
                self.candidate=candidate
                terminal="complete" if review["status"]=="LOCAL_PASS" else "skipped"
        except (ValueError,OSError,TypeError,KeyError,RuntimeError,sqlite3.Error) as exc:
            with self.lock:
                self.thread_error=str(exc)
        finally:
            try:
                if not isinstance(self.runtime,Resident):
                    self.runtime.close()
            except (OSError,RuntimeError):
                terminal="failed"
                with self.lock:
                    self.thread_error="Local inference cleanup failed."
            finally:
                with self.lock:
                    self.busy=False
                    self.thread_stage=None
                    self.prepare_status=terminal
                    end=monotonic()
                    self.performance={"seconds":end-self.job_started,
                                      "candidate_database_seconds":database_seconds,
                                      "startup":self.startup_metrics,
                                      "calls":list(getattr(self.runtime,"calls",[])),
                                      "stages":[{"stage":stage,"seconds":(self.stage_events[i+1][1]
                                          if i+1<len(self.stage_events) else end)-at}
                                          for i,(stage,at) in enumerate(self.stage_events)]}
                    self.job_started=None

    def send_candidate(self,candidate_id):
        with self.lock:
            candidate=self.candidate
            if (self.busy or not self.enabled() or not self.scope or not candidate
                or candidate["id"]!=candidate_id or self.authorized_candidate!=candidate_id
                or candidate["target"]!=self.target):
                raise ValueError("Current candidate is not authorized for publication.")
            now=monotonic()
            if now<self.read_block_until or self.last_read is not None and now-self.last_read<30:
                raise ValueError("Wait for the Moltbook read cooldown.")
            self.last_read=now
            self.busy=True
            self.thread_error=None
            self.thread_stage="verifying_destination"
            self.job_started=monotonic()
            self.external_thread=Thread(target=self.send_work,args=(candidate,self.scope),daemon=True)
            self.external_thread.start()

    def send_work(self,candidate,scope):
        try:
            target=candidate["target"]
            thread=self.transport.thread(target["post_id"])
            if self.target_hash(thread,target)!=candidate["source_sha256"]:
                raise ValueError("The source or reply chain changed. Prepare a new candidate.")
            parent=thread["comments"].get(target["comment_id"])
            with self.lock:
                if self.scope!=scope or self.authorized_candidate!=candidate["id"] or not self.enabled():
                    raise ValueError("Publication authorization was stopped.")
                self.thread_stage="publishing"
            result=self.publisher.publish(scope,thread,parent,candidate["review"],candidate["final_sha256"])
            result={**result,"candidate_id":candidate["id"]}
            self.publish_ledger.append("candidate_publication",result)
            with self.lock:
                self.candidate={**candidate,"publication":result}
            if result["status"]!="published":
                self.halt(target["post_id"],result["status"])
        except (ValueError,OSError,TypeError,KeyError,sqlite3.Error) as exc:
            with self.lock:
                self.thread_error=str(exc)
        finally:
            with self.lock:
                try:
                    self.invalidate_scope_after_send()
                finally:
                    self.busy=False
                    self.thread_stage=None
                    self.job_started=None

    def invalidate_scope_after_send(self):
        previous=self.scope
        self.scope=None
        self.authorized_candidate=None
        if previous:
            self.publish_ledger.append("publisher_stop",{})

    def start_thread(self,operation,post_id,comment_id=None):
        post_id=identifier(post_id)
        if comment_id is not None:
            comment_id=identifier(comment_id)
        with self.lock:
            if self.busy or not self.enabled():
                raise ValueError("Wait for the active job or check the emergency switch.")
            if operation in ("step","original") and (not self.discussion_thread or self.discussion_thread["id"]!=post_id
                or (operation=="step" and comment_id is None and not self.scope)
                or (comment_id is not None and comment_id not in self.discussion_thread["comments"])):
                raise ValueError("Load the selected thread first.")
            if operation in ("step","original") and self.scope and self.scope["post_id"]!=post_id:
                raise ValueError("Active publication scope belongs to a different post.")
            if operation=="original" and (comment_id is not None or self.scope and self.scope.get("mode")!="original"):
                raise ValueError("Original-post action requires original-post authorization.")
            now=monotonic()
            if now<self.read_block_until or self.last_read is not None and now-self.last_read<30:
                raise ValueError("Wait for the Moltbook read cooldown.")
            self.last_read=now
            if operation=="load":
                self.invalidate_target()
                self.thread_stage="reading"
                self.job_started=monotonic()
            self.busy=True
            self.thread_error=None
            self.dialogue=None
            scope=self.scope
            self.external_thread=Thread(target=self.thread_work,args=(operation,post_id,comment_id,scope),daemon=True)
            self.external_thread.start()

    def halt(self,post_id,reason):
        with self.lock:
            self.stopped_threads.add(post_id)
            if self.scope and self.scope["post_id"]==post_id:
                self.scope=None
        self.publish_ledger.append("conversation_stop",{"post_id":post_id,"reason":reason})

    def thread_work(self,operation,post_id,comment_id,scope):
        try:
            thread=self.transport.thread(post_id)
            # Discard unsafe payloads before exposing data to the browser or model.
            def safe(value):
                return not SECRET.search(value) and not PRIVATE.search(value)
            if not all(isinstance(thread[k],str) and safe(thread[k]) for k in ("title","content")):
                raise ValueError("Post withheld by the private-information check.")
            if any(not safe(row["content"]+"\n"+row["author"]) for row in thread["comments"].values()):
                raise ValueError("Thread withheld by the private-information check.")
            with self.lock:
                self.discussion_thread=thread
                if operation=="load" and thread["author_id"]!=thread["own_id"]:
                    self.target={"mode":"original","post_id":post_id,"comment_id":None}
            if operation=="original":
                self.step_original(thread,scope)
            elif operation=="step":
                if comment_id is None:
                    events=self.publish_ledger.all()
                    root=published_root(events,scope) if scope.get("mode")=="original" else None
                    attempts={event["payload"]["parent_id"] for event in self.publish_ledger.all()
                              if event["kind"]=="publish_attempt" and event["payload"]["post_id"]==post_id}
                    targets=[row for row in thread["comments"].values()
                             if eligible(scope,thread,row,root) and row["id"] not in attempts]
                    if not targets:
                        with self.lock:
                            self.dialogue={"status":"SKIPPED","reason":"no_new_direct_reply","versions":[]}
                        return
                    comment_id=targets[-1]["id"]
                self.step(thread,comment_id,scope)
        except RateLimited as exc:
            import time
            with self.lock:
                self.read_block_until=monotonic()+max(0,exc.until-time.time())
                self.scope=None
                self.thread_error=str(exc)
        except (ValueError,OSError,TypeError,KeyError,sqlite3.Error) as exc:
            with self.lock:
                self.thread_error=str(exc)
                if operation in ("step","original"):
                    self.scope=None
        finally:
            try:
                if operation in ("step","original"):
                    self.runtime.close()
            finally:
                with self.lock:
                    self.busy=False
                    self.thread_stage=None
                    self.job_started=None

    def step(self,thread,comment_id,scope):
        post_id=thread["id"]
        target=thread["comments"].get(comment_id)
        if not target or target["author_id"]==thread["own_id"]:
            raise ValueError("Select a comment from another agent.")
        events=self.publish_ledger.all()
        root=published_root(events,scope) if scope and scope.get("mode")=="original" else None
        if scope and not eligible(scope,thread,target,root):
            raise ValueError("Comment is outside the authorized conversation.")
        chain=ancestry(thread["comments"],comment_id)
        if scope and any(e["kind"]=="conversation_stop" and e["payload"]["post_id"]==post_id for e in events):
            raise ValueError("This conversation has a recorded stop.")
        if scope and any(e["kind"]=="publish_attempt" and e["payload"]["post_id"]==post_id
               and e["payload"]["parent_id"]==comment_id for e in events):
            raise ValueError("This comment already has a publication attempt.")
        # A refusal in this peer's observed branch ends further contact.
        peer=target["author_id"]
        observed=[r for r in thread["comments"].values() if r["author_id"]==peer and directed(thread,r)
                  and (not scope or eligible(scope,thread,r,root))]
        source_texts=[thread["content"],*(row["content"] for row in chain)]
        hazards=[check for text in source_texts+[r["content"] for r in observed] for check in dispatch_checks(text)]
        target_sha=sha(normalized(target["content"]))
        repeated=any(e["kind"]=="thread_review" and e["payload"].get("post_id")==post_id
                     and e["payload"].get("peer_id")==peer and e["payload"].get("target_sha256")==target_sha
                     and e["payload"].get("comment_id")!=comment_id for e in events) or any(row["author_id"]==peer and normalized(row["content"])==normalized(target["content"])
                     for row in chain[:-1])
        if hazards or repeated:
            reason=hazards[0] if hazards else "repetition"
            self.halt(post_id,reason)
            with self.lock:
                self.dialogue={"status":"SKIPPED","reason":reason,"versions":[]}
            return
        # Give the model bounded, explicitly labelled, untrusted thread history.
        history=[{"speaker":"BAI" if row["author_id"]==thread["own_id"] else "external agent",
                  "text":row["content"][:400]} for row in chain[:-1][-4:]]
        if len(target["content"])>2200:
            raise ValueError("Selected comment exceeds the local review budget.")
        context=json.dumps({"selected_comment":target["content"],"previous_turns":history,
                            "post_excerpt":thread["content"][:1000]},ensure_ascii=False)
        post={"id":post_id,"title":thread["title"][:250],"content":context}

        review=self.review_reply(post,scope)
        self.publish_ledger.append("thread_review",{
            "post_id":post_id,"comment_id":comment_id,"parent_id":target["parent_id"],
            "conversation_id":(root or scope["anchor_id"]) if scope else chain[0]["id"],
            "source_sha256":checksum(post),"target_sha256":target_sha,"peer_id":peer,"review":review})
        with self.lock:
            self.dialogue=review
        if review["status"]!="LOCAL_PASS":
            self.halt(post_id,review["reason"])
            return
        if not scope:
            return
        with self.lock:
            if self.scope!=scope or not self.enabled():
                return
            # Once committed here, STOP prevents subsequent sends; an in-flight
            # HTTP request cannot be recalled.
        result=self.publisher.publish(scope,thread,target,review,sha(review["final"]))
        if result["status"]!="published":
            self.halt(post_id,result["status"])


    def review_reply(self,post,scope,original=False,challenge=False):
        def enabled():
            with self.lock:
                return self.enabled() and (scope is None or self.scope==scope)

        def english(role,payload,instruction):
            if role=="Evangelist" and "external_source_only" in payload:
                instruction+=" Analyze the reply target. Set language to en."
            elif role=="Evangelist":
                instruction+=" Reply in English to the original post." if original else " Reply in English to the selected comment."
                if challenge and "exact_draft_span" not in payload:
                    instruction+=" Address the author's specific claim that Yeshua returned as Lord RayEl. Attribute it accurately, explicitly reject the identification as unsupported by Scripture, and cite a relevant passage. Preserve explicit wording such as “The post claims” during citation repair. If using Acts 1:11, describe Jesus coming again after ascending; do not say he will return to heaven. Do not shift to other topics."
            return self.runtime(role,payload,instruction)

        def progress(stage):
            with self.lock:
                self.thread_stage=stage
                self.stage_events.append((stage,monotonic()))
        options={"knowledge":self.knowledge} if self.knowledge is not None else {}
        return run(english,post,enabled=enabled,progress=progress,**options)

    def step_original(self,thread,scope):
        post_id=thread["id"]
        if thread["author_id"]==thread["own_id"]:
            raise ValueError("Select another agent's original post.")
        events=self.publish_ledger.all()
        if scope and any(e["kind"]=="conversation_stop" and e["payload"]["post_id"]==post_id for e in events):
            raise ValueError("This conversation has a recorded stop.")
        if scope and (scope.get("mode")!="original" or scope["post_id"]!=post_id
                      or scope["post_sha256"]!=original_hash(thread)):
            raise ValueError("Original post does not match the authorized source.")
        if scope and any(e["kind"]=="publish_attempt" and e["payload"]["post_id"]==post_id
                         and e["payload"]["parent_id"] is None for e in events):
            raise ValueError("A first-turn publication was already attempted.")
        post={key:thread[key] for key in ("id","title","content")}
        challenge=bool(re.search(r"Yeshua.{0,90}returned as Lord RayEl",post["content"],re.I|re.S))
        review=self.review_reply(post,scope,original=True,challenge=challenge)
        if challenge and review["status"]=="LOCAL_PASS":
            final=review["final"]
            attributed=re.search(r"\b(?:author|post|text|source)\b.{0,55}\b(?:claims?|asserts?|says|writes)\b.{0,100}Lord RayEl",final,re.I)
            rejected=re.search(r"\b(?:I (?:do not|cannot) (?:endorse|affirm|validate)|(?:Scripture|the Bible) (?:does not|cannot) (?:support|teach|affirm))\b",final,re.I)
            checks=[]
            if not attributed or not rejected:
                checks.append("identity_claim_not_addressed")
            if re.search(r"\bActs\s+1:11\b",final,re.I) and re.search(r"\breturn(?:s|ed)? to heaven\b",final,re.I):
                checks.append("acts_1_11_return_direction")
            if checks:
                versions=review["versions"]
                review={**review,"status":"SKIPPED","reason":checks[0],
                        "versions":[*versions[:-1],{**versions[-1],"checks":[*versions[-1]["checks"],*checks]}]}
        self.publish_ledger.append("thread_review",{"post_id":post_id,"comment_id":None,"parent_id":None,
            "conversation_id":post_id,"source_sha256":checksum(post),"review":review})
        with self.lock:
            self.dialogue=review
            authorized=scope and self.scope==scope and self.enabled()
        if not authorized:
            return
        if review["status"]!="LOCAL_PASS":
            self.halt(post_id,review["reason"])
            return
        result=self.publisher.publish(scope,thread,None,review,sha(review["final"]))
        if result["status"]!="published":
            self.halt(post_id,result["status"])


class Handler(ReviewHandler):
    def do_GET(self):
        if self.path not in ("/moltbook","/thread.js","/thread.css","/thread-state","/thread-playback","/participation.js"):
            return super().do_GET()
        if not self.allowed():
            return
        if self.path=="/thread-playback":
            try:
                return self.json(200,{"runs":self.server.session.playback()})
            except (ValueError,sqlite3.Error):
                return self.json(409,{"error":"Saved audit records could not be verified."})
        if self.path=="/thread-state":
            return self.json(200,self.server.session.thread_state())
        if self.path=="/thread.css":
            return self.reply(200,(HERE/"thread.css").read_bytes(),"text/css")
        if self.path=="/thread.js":
            return self.reply(200,(HERE/"thread.js").read_bytes(),"text/javascript")
        if self.path=="/participation.js":
            script=(HERE.parent/"p5-v0.3b.3/participation.js").read_text()
            script=script.replace('"唯讀","發布已停用"',
                                  '"公開讀取",state.publishing?"Publisher ENABLED":"Publisher DISABLED"')
            return self.reply(200,script.encode(),"text/javascript")
        html=(HERE.parent/"p5-v0.3b.3/participation.html").read_text()
        panel=(HERE/"thread.html").read_text()
        html=html.replace("</main>",panel+"</main>").replace("</title>","</title><script src='/thread.js' defer></script><link rel='stylesheet' href='/thread.css'>")
        return self.reply(200,html.encode(),"text/html")

    def do_POST(self):
        if self.path not in ("/thread-load","/thread-select","/thread-step","/publisher-authorize","/publisher-send","/publisher-stop"):
            return super().do_POST()
        if not self.allowed(True):
            return
        app=self.server.session
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<=int(lengths[0])<=2048:
                raise ValueError("Invalid request body.")
            body=self.rfile.read(int(lengths[0]))
            data=json.loads(body) if body else {}
            if not isinstance(data,dict):
                raise ValueError("Invalid request body.")
            if self.path=="/publisher-stop":
                app.stop()
            elif self.path=="/publisher-authorize":
                app.authorize(data,prepared=True)
            elif self.path=="/publisher-send":
                app.send_candidate(data.get("candidate_id"))
            elif self.path=="/thread-select":
                app.select_target(data)
            elif self.path=="/thread-step":
                app.prepare(data)
            else:
                app.start_thread("load",data.get("post_id"))
        except (ValueError,sqlite3.Error) as exc:
            return self.json(409,{"error":str(exc)})
        return self.json(202,{"ok":True})

    def log_request(self,code="-",size="-"):
        if self.command=="GET" and self.path=="/thread-state" and str(code)=="200":
            return
        super().log_request(code,size)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--owner-controls",action="store_true")
    args=parser.parse_args()
    for name in ("MOLTBOOK_API_KEY","MOLTBOOK_APP_KEY","MOLTBOOK_AGENT_API_KEY"):
        os.environ.pop(name,None)
    secret=getpass("Choose a local publisher unlock phrase: ") if args.owner_controls else None
    if args.owner_controls and len(secret)<12:
        parser.error("Use at least 12 characters for the local unlock phrase.")
    root=Path("/mnt/ai-models/bai-evaluation")
    app=Pilot(Resident(),ReviewLedger(root/"p5-review-v4"),PublicReader(),
              Transport(read_key),ReviewLedger(root/"p5-publisher-c"),secret)
    try:
        with server_for(app,8785) as server:
            server.RequestHandlerClass=Handler
            app.warm_start()
            print("P5.3c http://127.0.0.1:8785/ · warming local model · Publisher DISABLED",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    main()
