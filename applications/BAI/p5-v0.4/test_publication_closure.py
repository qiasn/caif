from datetime import datetime,timezone

import pytest

from server543 import ReviewLedger
from dashboard import report
from history544 import rows
from pilot545 import TARGET, POST, PROPOSAL, exact_hash
from publication_closure import close_publication, closed_publication
from test_545 import SOURCE, COMMENT, passed


class PublicReader:
    def __init__(self):
        self.calls=0

    def request(self,method,path):
        assert (method,path)==("GET",POST+"/comments?sort=new&limit=100")
        self.calls+=1
        return 200,{"comments":[{"id":COMMENT,"post_id":TARGET,"content":PROPOSAL,
            "depth":0,"created_at":datetime.now(timezone.utc).isoformat(),"verification_status":"pending",
            "author":{"name":"caif-bai"}}]},"public-read-hash"


def test_closure_is_durable_and_reports_one_external_publication(tmp_path):
    ledger=ReviewLedger(tmp_path/"ledger")
    binding={"destination":"p545:"+TARGET,"post_id":TARGET,"draft_sha256":exact_hash(PROPOSAL),
             "run_id":"job","intent_id":"one-intent"}
    ledger.append("approved",binding)
    ledger.append("publication_intent",binding)
    ledger.append("publication_receipt",{**binding,"status":"PENDING_VERIFICATION","comment_id":COMMENT})
    ledger.append("publication_receipt",{**binding,"status":"PUBLISHED","comment_id":COMMENT,
        "public_visibility_verified":True,"api_success":True,"verified_utc":datetime.now(timezone.utc).isoformat()})
    candidate={"job_id":"job","source":SOURCE,"historical_run":"archive","attempt":{"attempt_id":"review"},"review":passed()}
    api=PublicReader()
    original=ledger.all()
    result=close_publication(ledger,api,candidate)
    reopened=ReviewLedger(tmp_path/"ledger")
    assert close_publication(reopened,api,candidate)==result==closed_publication(reopened.all())
    assert api.calls==1
    assert reopened.all()[:-1]==original
    assert result["platform_verification_status"]=="pending" and result["reconciled"]
    assert report([],reopened.all()+reopened.all())["counts"]["published"]==1
    prior={"kind":"autonomous_review","utc":"2026-12-19T00:00:00+00:00",
           "payload":{"job_id":"prior","destination":TARGET,"review":passed()}}
    history=rows({"p5-review-v4":[prior],"p5-publication-v545":reopened.all()})
    assert sum(x["status"]=="PUBLISHED" for x in history)==1
    assert next(x for x in history if x["run_id"]=="prior")["status"]=="LOCAL_PASS"
    with pytest.raises(ValueError,match="already"):
        reopened.append("approved",binding)
