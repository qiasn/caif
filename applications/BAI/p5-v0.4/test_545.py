from threading import RLock

import pytest

from server543 import ReviewLedger
from history544 import rows
from participation import checksum
from pilot545 import Pilot, PROPOSAL, TARGET, POST, exact_hash, source_for
from review_flow import POLICY, content_hash, citations, VERIFIER

COMMENT="bc192a6d-673d-45e9-80cc-95d413badaf7"
SOURCE={"id":TARGET,"title":"A claim","content":"As Yeshua walked among humanity long ago, He has now returned as Lord RayEl."}


def passed():
    return {"final":PROPOSAL,"status":"LOCAL_PASS","source_sha256":checksum(SOURCE),
            "policy":POLICY["version"],"policy_sha256":checksum(POLICY),
            "versions":[{"draft":PROPOSAL,"sha256":content_hash(PROPOSAL),"checks":[],"scripture_findings":[],
                         "theology":{"decision":"pass","contract":"theology-review/v1","response":{
                             "decision":"PASS","reason":"The draft properly attributes the claim.",
                             "references":["馬太福音 24:23–27"],"span":None,"correction":None}},"governance":{"decision":"pass"},
                         "scripture":[{"status":"verified"}]}]}


class API:
    def __init__(self,reply):
        self.reply=reply
        self.sent=[]

    def request(self,method,path,text=None):
        if path==POST:
            return 200,{"post":{**SOURCE,"author":{"name":"codeofgrace"}}},"mock"
        if path=="/api/v1/agents/me":
            return 200,{"agent":{"name":"CAIF-BAI"}},"mock"
        if method=="POST":
            self.sent.append((path,text))
            if self.reply=="timeout":
                raise TimeoutError()
            return 201,self.reply,"mock"
        return 200,{"comments":[{"id":COMMENT,"content":PROPOSAL,"author":{"name":"CAIF-BAI"}}]},"mock"


@pytest.mark.parametrize(("response","status"),[
    ("timeout","RECEIPT_UNKNOWN"),
    ({"success":True,"comment":{"id":COMMENT,"verification_status":"pending"}},"PENDING_VERIFICATION"),
    ({"success":True},"RECEIPT_UNKNOWN"),
    ({"success":True,"comment":{"id":COMMENT}},"PUBLISHED"),
])
def test_single_send_receipts_and_read_only_history(tmp_path,response,status):
    api=API(response)
    ledger=ReviewLedger(tmp_path/"pilot")
    pilot=Pilot(ledger,api)
    args=dict(source=SOURCE,review=passed(),target=TARGET,draft_hash=exact_hash(PROPOSAL),
              authorized=lambda:True,run_id="job",session_lock=RLock())
    result=pilot.send(**args)
    assert result["status"]==status
    with pytest.raises(ValueError,match="already"):
        Pilot(ledger,api).send(**args)
    assert api.sent==[(POST+"/comments",PROPOSAL)]
    candidate={"kind":"autonomous_cycle","utc":"2026-12-18T01:01:01+00:00",
               "payload":{"id":"cycle","observation":{"job_id":"job"},
                          "items":[{"post_id":TARGET,"review":passed()}]}}
    history=rows({"p5-autonomous-v541":[candidate],"p5-publication-v545":ledger.all()})
    assert history[0]["status"]=="LOCAL_PASS" and history[0]["receipt"]["status"]==status


@pytest.mark.parametrize("defect",["target","hash","expired","stop","failed","unavailable","policy","source"])
def test_guard_rejects_before_post(tmp_path,defect):
    api=API({})
    pilot=Pilot(ReviewLedger(tmp_path/"pilot"),api)
    decisions=iter((True,False))
    args=dict(source=SOURCE,review=passed(),target=TARGET,draft_hash=exact_hash(PROPOSAL),
              authorized=lambda:True,run_id="job",session_lock=RLock())
    if defect=="target":
        args["target"]=COMMENT
    elif defect=="hash":
        args["draft_hash"]="wrong"
    elif defect=="expired":
        args["authorized"]=lambda:False
    elif defect=="stop":
        args["authorized"]=lambda:next(decisions)
    elif defect=="policy":
        args["review"]["policy"]="stale"
    elif defect=="source":
        args["source"]={**SOURCE,"content":"changed"}
    else:
        args["review"]["versions"][0]["theology"]["decision"]=defect
    with pytest.raises(ValueError):
        pilot.send(**args)
    assert not api.sent


def test_exact_historical_source_and_real_scripture_verifier():
    item={"source":{**SOURCE,"author":"codeofgrace"},"destination":TARGET,"review":passed()}
    assert source_for(item)==SOURCE
    found=citations(VERIFIER,PROPOSAL,[])
    assert len(found)==2
    assert all(row["status"]=="verified" and row["quotation_status"]=="not_quoted" for row in found)
