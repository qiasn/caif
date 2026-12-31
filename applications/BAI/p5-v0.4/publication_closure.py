"""Append-only closure for the verified first Moltbook comment."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from participation import checksum
from pilot545 import TARGET, POST, evidence, exact_hash


def closed_publication(events):
    record=next((e["payload"] for e in reversed(events) if e["kind"]=="milestone_publication"),None)
    return record


def close_publication(ledger,transport,candidate,*,profile_url=None):
    events=ledger.all()
    existing=closed_publication(events)
    if existing:
        return existing
    receipt=next(e for e in reversed(events) if e["kind"]=="publication_receipt")
    confirmed=receipt["payload"]
    if (confirmed.get("status")!="PUBLISHED" or confirmed.get("public_visibility_verified") is not True
        or confirmed.get("api_success") is not True or confirmed.get("post_id")!=TARGET):
        raise ValueError("A verified public receipt is required.")
    bindings=("destination","post_id","draft_sha256","run_id","intent_id")
    binding={k:confirmed[k] for k in bindings}
    auth,intent=(next(e for e in events if e["kind"]==kind
                       and all(e["payload"].get(k)==v for k,v in binding.items()))
                 for kind in ("approved","publication_intent"))
    if not datetime.fromisoformat(auth["utc"])<=datetime.fromisoformat(intent["utc"])<=datetime.fromisoformat(receipt["utc"]):
        raise ValueError("Publication events are out of order.")
    review=candidate["review"]
    text=evidence(review,candidate["source"])
    attempt=candidate["attempt"]
    if candidate["job_id"]!=binding["run_id"] or exact_hash(text)!=binding["draft_sha256"]:
        raise ValueError("Candidate does not match the receipt.")
    status,data,read_hash=transport.request("GET",POST+"/comments?sort=new&limit=100")
    match=[c for c in data.get("comments",[]) if c.get("id")==confirmed["comment_id"]
           and c.get("post_id")==TARGET and c.get("content")==text
           and c.get("parent_id") is None and c.get("depth")==0 and not c.get("is_deleted")
           and not c.get("is_spam") and (c.get("author") or {}).get("name","").casefold()=="caif-bai"]
    if status!=200 or len(match)!=1:
        raise ValueError("Public comment could not be reconciled.")
    comment=match[0]
    created=datetime.fromisoformat(comment["created_at"])
    if created.tzinfo is None:
        raise ValueError("Moltbook creation timestamp has no timezone.")
    created=created.astimezone(timezone.utc).isoformat()
    final=review["versions"][-1]
    payload={**binding,"status":"PUBLISHED","reconciled":True,"comment_id":confirmed["comment_id"],
             "created_utc":created,"first_public_visibility_utc":confirmed["verified_utc"],
             "read_checked_utc":datetime.now(timezone.utc).isoformat(),"read_http_status":status,
             "read_response_sha256":read_hash,"platform_verification_status":comment.get("verification_status"),
             "target_title":candidate["source"]["title"],"target_author":"codeofgrace","text":text,
             "profile_url":profile_url,"comment_url":None,"receipt":confirmed,
             "authorization_utc":auth["utc"],"intent_utc":intent["utc"],
             "historical_run":candidate["historical_run"],"review_attempt_id":attempt["attempt_id"],
             "theology":final["theology"]["response"],"governance":final["governance"],
             "scripture":final["scripture"],"deterministic_checks":final["checks"],
             "policy":review["policy"],"policy_sha256":review["policy_sha256"]}
    with closing(sqlite3.connect(ledger.path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        events=list(ledger.records(db))
        existing=closed_publication(events)
        if existing:
            return existing
        item={"kind":"milestone_publication","payload":payload,"previous":checksum(events[-1]),
              "utc":datetime.now(timezone.utc).isoformat()}
        db.execute("INSERT INTO audit(body,digest) VALUES (?,?)",(json.dumps(item,ensure_ascii=False),checksum(item)))
    return payload
