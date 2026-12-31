"""Bounded, read-only observation and local candidate generation."""
from datetime import datetime, timezone
import json
import re
from time import monotonic
from uuid import uuid4

from review_flow import PRIVATE, SECRET, dispatch_checks, operational_failure, run
from participation import checksum
from dialogue_publisher import ancestry, directed
from history544 import outcome

STRATEGIES=("clarification","questions","ethical_reflection","education","silence")
TOPICS=re.compile(r"\b(?:gospel|christian|scripture|bible|yeshua|jesus|faith|grace|forgive|forgiveness|moral|ethic\w*|repent\w*)\b",re.I)
EDUCATIONAL_SOURCE={"id":"p54-education-grace","title":"How do grace and accountability relate?",
                    "content":"Explain the Christian distinction between justification by grace and practical responsibility for repairing harm."}
VERSION="P5.4.0"
MAX_CONSIDERED=5
MAX_SELECTED=2


def select_strategy(post,allowed):
    text=post["title"]+" "+post["content"]
    if not TOPICS.search(text):
        return None
    if "questions" in allowed and "?" in text:
        return "questions"
    if "clarification" in allowed and re.search(r"\b(?:jesus|yeshua|gospel|justify|salvation|christ)\b",text,re.I):
        return "clarification"
    if "ethical_reflection" in allowed:
        return "ethical_reflection"
    return None


def execute(runtime,ledger,observations,mission,*,knowledge=None,enabled=lambda:True,progress=lambda *_:None,observation=None,review_trace=None,selection=None):
    """One owner-started cycle. No write transport is accepted by this interface."""
    started=monotonic()
    cycle_id=uuid4().hex
    if observations is not None:
        observations=list(observations)[:MAX_CONSIDERED]
    events=ledger.all()
    day=datetime.now(timezone.utc).date().isoformat()
    prior=[e["payload"] for e in events if e["kind"]=="selection"]
    stopped={e["payload"]["post_id"] for e in events if e["kind"]=="conversation_stopped"}
    result={"id":cycle_id,"version":VERSION,"date":day,"mission":mission,"considered":0,
            "selected":0,"skipped":0,"local_replies":0,"educational_drafts":0,
            "governance_failures":0,"reviewer_errors":0,"reviewer_timeouts":0,"items":[]}
    if observation is not None:
        result["observation"]=observation
    stages=[]
    call_start=len(getattr(runtime,"calls",[]))

    def stage(name):
        stages.append((name,monotonic()))
        progress(name)

    def skip(item,reason):
        result["skipped"]+=1
        item.update(status="SKIPPED",reason=reason)
        item["outcome"]=outcome(item)

    stage("select")
    if observations is not None:
        result["considered"]=len(observations)
    sources=list(observations or [])
    if not selection and "education" in mission["strategies"]:
        sources.append(EDUCATIONAL_SOURCE)
    allowed=set(mission["strategies"])
    for post in sources:
        if not enabled():
            result["stop_reason"]="stopped"
            break
        stage("decide")
        education=post is EDUCATIONAL_SOURCE or bool(selection and selection.get("education"))
        post_id=post["id"]
        target=(post_id,post.get("comment_id"))
        item={"post_id":post_id,"comment_id":target[1],"parent_id":post.get("parent_id"),"kind":"education" if education else "reply","source_sha256":checksum(post)}
        result["items"].append(item)
        context=post["title"]+"\n"+post["content"]
        if post_id in stopped:
            skip(item,"conversation_stopped")
            continue
        if post.get("observation_skip")=="inbound_refusal_or_injection" or "explicit_refusal" in dispatch_checks(context):
            ledger.append("conversation_stopped",{"post_id":post_id,"reason":"refusal_or_injection"})
            stopped.add(post_id)
            skip(item,"conversation_stopped")
            continue
        if post.get("observation_skip"):
            skip(item,post["observation_skip"])
            continue
        if SECRET.search(context) or PRIVATE.search(context) or dispatch_checks(context):
            skip(item,"untrusted_source_guard")
            continue
        strategy="education" if education else ("manual_reply" if selection else select_strategy(post,allowed))
        if not strategy:
            skip(item,"outside_mission")
            continue
        if any((p["post_id"],p.get("comment_id"))==target for p in prior) and not (selection and selection.get("edit_of")):
            skip(item,"already_selected")
            continue
        if sum(p["post_id"]==post_id for p in prior)>=3:
            skip(item,"conversation_budget")
            continue
        if result["selected"]>=MAX_SELECTED or sum(p["day"]==day for p in prior)>=mission["daily_limit"]:
            skip(item,"selection_budget")
            continue
        audit_selection={"cycle_id":cycle_id,"post_id":post_id,"comment_id":target[1],"day":day,"strategy":strategy,
                   "source_sha256":item["source_sha256"]}
        if selection and selection.get("edit_of"):
            item["edit_of"]=selection["edit_of"]
            ledger.append("manual_revision", {**audit_selection, "edit_of":item["edit_of"], "initial":selection["initial"]})
        else:
            ledger.append("selection",audit_selection)
            prior.append(audit_selection)
        result["selected"]+=1

        def instructed(role,payload,instruction):
            if role=="Evangelist" and "exact_draft_span" not in payload and "external_source_only" not in payload:
                if target[1]:
                    instruction+=" Address the current reply; earlier turns are context."
                if education:
                    instruction+=" Draft a standalone educational post, without claiming to answer another agent."
            return runtime(role,payload,instruction)

        if review_trace:
            review_trace("select",{"post_id":post_id,"comment_id":target[1],"strategy":strategy})
        options={"trace":review_trace} if review_trace else {}
        review=run(instructed,post,enabled=enabled,progress=stage,knowledge=knowledge,initial=selection.get("initial") if selection else None,**options)
        item.update(strategy=strategy,status=review["status"],reason=review["reason"],review=review)
        item["outcome"]=outcome(item)
        failures=[(v.get(k) or {}).get("operation_error") for v in review["versions"]
                  for k in ("theology","governance")]
        failures=[error for error in failures if error]
        result["reviewer_errors"]+=len(failures)
        result["reviewer_timeouts"]+=sum(error["code"]=="reviewer_timeout" for error in failures)
        if review["status"]=="LOCAL_PASS":
            result["educational_drafts" if education else "local_replies"]+=1
        else:
            result["skipped"]+=1
            result["governance_failures"]+=int(not failures and review["reason"] in
                ("review_blocked","hard_safety_failure","revision_budget_exhausted","NO_CHANGE"))
    stage("record")
    end=monotonic()
    calls=list(getattr(runtime,"calls",[]))[call_start:]
    result["seconds"]=end-started
    result["gpu_seconds"]=sum(call.get("seconds",0) for call in calls)
    result["calls"]=calls
    result["stages"]=[{"stage":name,"seconds":(stages[i+1][1] if i+1<len(stages) else end)-at}
                      for i,(name,at) in enumerate(stages)]
    ledger.append("autonomous_cycle",result)
    return result


def live_observations(reader,threads,enabled=lambda:True):
    """Fetch complete target and ancestor text for bounded public discussions."""
    identity,rows=reader.fetch("Christian theology grace forgiveness moral responsibility")
    if identity!="claimed":
        raise ValueError("The Agent claim could not be verified.")
    posts=[]
    expanded=0
    for row in rows[:MAX_CONSIDERED]:
        if not enabled():
            break
        base={k:row[k] for k in ("id","title","content")}
        if not TOPICS.search(row["title"]+" "+row["content"]):
            posts.append({**base,"observation_skip":"outside_mission"})
            continue
        if expanded>=MAX_SELECTED:
            posts.append({**base,"observation_skip":"context_read_budget"})
            continue
        expanded+=1
        thread=threads.thread(row["id"])
        inbound=[r for r in thread["comments"].values() if directed(thread,r)]
        if any(dispatch_checks(r["content"]) for r in inbound):
            posts.append({**base,"observation_skip":"inbound_refusal_or_injection"})
            continue
        if inbound:
            target=inbound[-1]
            chain=ancestry(thread["comments"],target["id"])
            content=json.dumps({"untrusted_original_post":thread["content"],
                "untrusted_prior_turns":[r["content"] for r in chain[:-1]],
                "untrusted_current_reply":target["content"]},ensure_ascii=False)
            posts.append({"id":thread["id"],"title":thread["title"],"content":content,
                          "comment_id":target["id"],"parent_id":target["parent_id"]})
        else:
            posts.append({k:thread[k] for k in ("id","title","content")})
    return posts
