"""Public-safe summary of durable audit records."""
from datetime import datetime, timedelta, timezone
from statistics import mean

COUNTS=("considered","selected","drafted","approved","published","external_replies","skipped",
        "failed","theology_incidents","governance_incidents")


def report(events,publication_events,now=None):
    now=now or datetime.now(timezone.utc)
    monday=(now-timedelta(days=now.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
    counts=dict.fromkeys(COUNTS,0)
    history=[]
    risks=[]
    latencies=[]
    job_times=[]
    completed=stopped=0
    seen_cycles=set()
    seen_receipts=set()
    inbound=set()

    def weekly(event):
        return monday<=datetime.fromisoformat(event["utc"])<=now

    for event in events:
        item=event["payload"]
        if event["kind"]=="job_state" and weekly(event):
            if item["status"]=="FAILED":
                counts["failed"]+=1
                risks.append("job_failed")
            elif item["status"]=="STOPPED":
                stopped+=1
            elif item["status"]=="COMPLETED":
                completed+=1
                duration=item.get("wall_seconds",item.get("elapsed_seconds"))
                if isinstance(duration,(int,float)):
                    job_times.append(duration)
        if event["kind"]!="autonomous_cycle" or item["id"] in seen_cycles:
            continue
        seen_cycles.add(item["id"])
        recent=weekly(event)
        if recent:
            for key in ("considered","selected","skipped"):
                counts[key]+=item.get(key,0)
            latencies.append(item["seconds"])
        for candidate in item["items"]:
            review=candidate.get("review") or {}
            versions=review.get("versions",[])
            if recent:
                if candidate.get("comment_id"):
                    inbound.add((candidate["post_id"],candidate["comment_id"]))
                counts["drafted"]+=bool(versions)
                counts["approved"]+=review.get("status")=="LOCAL_PASS"
                for role in ("theology","governance"):
                    counts[role+"_incidents"]+=any((v.get(role) or {}).get("decision") in
                            ("unavailable","unattributed","stop","revise") for v in versions)
                if candidate.get("reason") in ("review_blocked","model_or_validation_failure"):
                    risks.append(candidate["reason"])
            history.append({"post_id":candidate["post_id"],"comment_id":candidate.get("comment_id"),
                "status":candidate.get("status"),"type":candidate.get("kind"),"utc":event["utc"]})

    seen_prepared=set()
    for event in publication_events:
        item=event["payload"]
        if event["kind"]=="prepared_candidate" and item["id"] not in seen_prepared:
            seen_prepared.add(item["id"])
            review=item["review"]
            versions=review.get("versions",[])
            target=item["target"]
            if weekly(event):
                counts["drafted"]+=bool(versions)
                counts["approved"]+=review["status"]=="LOCAL_PASS"
                counts["skipped"]+=review["status"]=="SKIPPED"
                for role in ("theology","governance"):
                    counts[role+"_incidents"]+=any((v.get(role) or {}).get("decision") in
                        ("unavailable","unattributed","stop","revise") for v in versions)
                if review.get("reason") in ("review_blocked","model_or_validation_failure"):
                    risks.append(review["reason"])
            history.append({"post_id":target["post_id"],"comment_id":target.get("comment_id"),
                            "status":review["status"],"type":"historical_local_preview","utc":event["utc"]})
        if (event["kind"]=="milestone_publication" and item.get("reconciled") is True
            and item.get("status")=="PUBLISHED" and item.get("comment_id") not in seen_receipts):
            seen_receipts.add(item["comment_id"])
            if weekly({"utc":item["created_utc"]}):
                counts["published"]+=1
            history.append({"post_id":item["post_id"],"comment_id":item["comment_id"],
                "status":"PUBLISHED","type":"External Moltbook Comment","utc":item["created_utc"]})
        if (event["kind"]=="publish_result" and item.get("status")=="published" and
            item.get("comment_id") and item["comment_id"] not in seen_receipts):
            seen_receipts.add(item["comment_id"])
            if weekly(event):
                counts["published"]+=1
            history.append({"post_id":item["post_id"],"comment_id":item["comment_id"],
                            "status":"PUBLISHED","type":"confirmed_receipt","utc":event["utc"]})
    counts["external_replies"]=len(inbound)
    return {"period_utc":{"from":monday.isoformat(),"through":now.isoformat()},"counts":counts,
            "completed_jobs":completed,"stopped_jobs":stopped,
            "mean_cycle_seconds":mean(latencies) if latencies else None,
            "mean_completed_job_seconds":mean(job_times) if job_times else None,
            "positives":["local_reviews_passed"] if counts["approved"] else [],
            "risks":sorted(set(risks)),"history":sorted(history,key=lambda x:x["utc"],reverse=True)[:30]}
