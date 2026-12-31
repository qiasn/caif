"""Resume a fixed publication candidate from the append-only audit."""
from review_flow import POLICY, content_hash, run
from participation import checksum
from pilot545 import PROPOSAL, TARGET, exact_hash, source_for, evidence

OUTPUT_LIMIT="Cannot authorize: Theology Reviewer incomplete (output limit)."


def saved_candidates(events,historical,selected_job_id=None):
    """Import only audited LIVE jobs tied to the selected historical source."""
    if not historical:
        return
    source=source_for(historical)
    live={e["payload"]["job_id"] for e in events if e["kind"]=="job_state"
          and e["payload"].get("status")=="COMPLETED" and e["payload"].get("execution_mode")=="LIVE"}
    for e in reversed(events):
        if e["kind"]!="autonomous_cycle":
            continue
        result=e["payload"]
        job_id=result.get("observation",{}).get("job_id")
        if job_id not in live or selected_job_id is not None and job_id!=selected_job_id:
            continue
        for item in result["items"]:
            review=item.get("review") or {}
            versions=review.get("versions") or []
            if (item.get("edit_of")==historical["job_id"] and item["post_id"]==TARGET
                and item.get("comment_id") is None and versions and versions[-1].get("draft")==PROPOSAL
                and versions[-1].get("sha256")==content_hash(PROPOSAL)
                and review.get("source_sha256")==checksum(source)):
                yield {"job_id":job_id,"historical_run":historical["job_id"],"source":source,"review":review,
                        "sha256":exact_hash(PROPOSAL),"utc":e["utc"]}


def saved_candidate(events,historical,selected_job_id=None):
    return next(saved_candidates(events,historical,selected_job_id),None)


def recheck(runtime,candidate,knowledge,enabled,progress):
    review=candidate["review"]
    if (candidate["sha256"]!=exact_hash(PROPOSAL) or candidate["source"]["id"]!=TARGET
        or review.get("source_sha256")!=checksum(candidate["source"])
        or review.get("policy_sha256")!=checksum(POLICY)
        or not review.get("external_source_analysis")):
        raise ValueError("Saved evidence cannot be reused under the current policy.")
    return run(runtime,candidate["source"],knowledge=knowledge,enabled=enabled,progress=progress,
               fixed_analysis=review["external_source_analysis"],
               initial={"text":PROPOSAL,"references":["Matthew 24:23-27","Acts 1:9-11"]})


def reason(review):
    last=((review or {}).get("versions") or [{}])[-1]
    error=(last.get("theology") or {}).get("operation_error") or {}
    if error.get("code")=="reviewer_output_limit":
        return OUTPUT_LIMIT
    if error:
        return f"Cannot authorize: Theology Reviewer incomplete ({error['code']}). {error.get('detail','')}"
    return None


def recommended(events,historical,attempts):
    options=[]
    for record in historical:
        if record.get("destination")!=TARGET or (record.get("review") or {}).get("status")!="LOCAL_PASS":
            continue
        try:
            candidates=list(saved_candidates(events,record))
        except (KeyError,ValueError):
            continue
        for candidate in candidates:
            attempt=next((e["payload"] for e in reversed(attempts) if e["kind"]=="pilot_review_result"
                          and e["payload"]["job_id"]==candidate["job_id"]
                          and e["payload"].get("sha256")==candidate["sha256"]),None)
            review=(attempt or candidate)["review"]
            valid=False
            if not (attempt or {}).get("retry_error"):
                try:
                    evidence(review,candidate["source"])
                    valid=True
                except ValueError:
                    pass
            options.append({**candidate,"review":review,"valid":valid,"attempt":attempt})
    return max(options,key=lambda row:(row["valid"],row["utc"]),default=None)
