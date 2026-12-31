"""Owner-only projections of existing audit records. No inference or writes."""
from collections import defaultdict


def outcome(item):
    review=item.get("review") or {}
    reason=item.get("reason") or review.get("reason")
    if any((version.get(role) or {}).get("decision")=="unavailable"
           for version in review.get("versions",[]) for role in ("theology","governance")):
        return "REVIEWER_UNAVAILABLE"
    if reason in ("model_or_validation_failure","local_workflow_error"):
        return "ACTUAL_FAILURE"
    return (reason or item.get("status") or review.get("status") or "UNKNOWN").upper()


def rows(archives):
    jobs={}
    receipts={}
    result=[]
    audited=defaultdict(set)
    for archive, events in archives.items():
        for event in events:
            p=event["payload"]
            if event["kind"]=="job_state":
                jobs[p["job_id"]]=p
            elif event["kind"]=="publication_receipt":
                receipts[("pilot",p["run_id"])]={**p,"utc":event["utc"]}
            elif event["kind"]=="publication_intent":
                receipts[("pilot",p["run_id"])]={**p,"status":"RECEIPT_UNKNOWN","utc":event["utc"]}
            elif event["kind"]=="candidate_publication" and p.get("status")=="published" and p.get("candidate_id"):
                receipts[p["candidate_id"]]=p

    def add(event, archive, run_id, mode, origin, target, item, fallback=None):
        review=item.get("review") or {}
        result.append({"utc":event["utc"],"archive":archive,"run_id":run_id,
                       "record_key":fallback or run_id,"mode":mode,"origin":origin,"presentation":"HISTORICAL_PLAYBACK",
                       "post_id":target.get("post_id"),"comment_id":target.get("comment_id"),
                       "target":item.get("kind") or ("comment" if target.get("comment_id") else "original_post"),
                       "source_sha256":item.get("source_sha256") or review.get("source_sha256"),
                       "status":item.get("status") or review.get("status","UNKNOWN"),
                       "outcome":outcome(item),"reason":item.get("reason") or review.get("reason"),
                       "draft":review.get("final"),"versions":review.get("versions",[]),
                       "revision_count":review.get("changed_revisions"),
                       "parent_run_id":item.get("edit_of") or item.get("parent_job_id"),
                       "receipt":receipts.get(run_id) if event["kind"]=="prepared_candidate" else receipts.get(("pilot",run_id))})

    for archive, events in archives.items():
        for event in events:
            kind=event["kind"]
            p=event["payload"]
            if kind=="autonomous_cycle":
                run_id=p.get("observation",{}).get("job_id")
                origin=jobs.get(run_id,{}).get("execution_mode")
                if origin in (None,"UNRECORDED"):
                    origin="LIVE" if p.get("gpu_seconds",0)>0 and archive.startswith("p5-autonomous") else "NO_INFERENCE"
                if origin=="LIVE" and p.get("mission",{}).get("scope")=="saved" and not jobs.get(run_id,{}).get("source_kind"):
                    origin="SAVED_SOURCE_LIVE"
                for item in p["items"]:
                    add(event,archive,run_id or p["id"],jobs.get(run_id,{}).get("mode","automatic"),origin,item,item)
                audited[archive].add(run_id)
            elif kind=="autonomous_review":
                add(event,archive,p.get("job_id"),"research_replay" if p.get("research") else "automatic",
                    "SAVED_SOURCE_LIVE" if p.get("research") else "LIVE",
                    {"post_id":p.get("destination")},p)
            elif kind in ("thread_review","prepared_candidate"):
                add(event,archive,p.get("id"),"manual","UNRECORDED",
                    p.get("target",p),p,event["utc"])
            elif kind=="pilot_review_result" and p.get("source",{}).get("id"):
                review=p.get("review") or {}
                status="FAILED" if p.get("retry_error") else review.get("status","UNKNOWN")
                add(event,archive,p["job_id"],"fixed_draft_review","LIVE",
                    {"post_id":p["source"]["id"]},{"status":status,"review":review,
                        "reason":(p.get("retry_error") or {}).get("code")},p.get("attempt_id"))
                result[-1]["receipt"]=None
            elif kind=="milestone_publication" and p.get("reconciled"):
                add({**event,"utc":p["created_utc"]},archive,p["run_id"],"owner_confirmed","External Moltbook Comment",
                    p,{**p,"status":"PUBLISHED","review":{"final":p["text"]}})
                result[-1]["receipt"]=p
            elif kind=="publish_result" and p.get("status")=="published":
                add(event,archive,None,"unrecorded","UNRECORDED",p,{**p,"status":"PUBLISHED"},event["utc"])
                result[-1]["receipt"]=p
    for archive, events in archives.items():
        for event in events:
            p=event["payload"]
            if (event["kind"]=="job_state" and p["job_id"] not in audited[archive]
                and p["status"] in ("STOPPED","FAILED")):
                add(event,archive,p["job_id"],p.get("mode","unrecorded"),p.get("execution_mode","UNRECORDED"),
                    {"post_id":p.get("selected_post_id")},{**p,"status":p["status"]})
                result[-1]["outcome"]="CANCELLED" if p["status"]=="STOPPED" else "ACTUAL_FAILURE"
    return sorted(result,key=lambda row:row["utc"],reverse=True)
