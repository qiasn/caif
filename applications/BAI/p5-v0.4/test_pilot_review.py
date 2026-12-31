import json

import pytest

from server543 import ReviewLedger
from test_545 import SOURCE, passed
from pilot545 import PROPOSAL, exact_hash, evidence
from pilot_review import recheck, saved_candidate, OUTPUT_LIMIT, reason


class Runtime:
    def __init__(self,outputs):
        self.outputs=iter(outputs)
        self.calls=[]
        self.roles=[]

    def generate_review(self,role,payload,schema,limit,*,compact=False):
        assert compact and role=="Theology" and payload["draft"]==PROPOSAL
        self.roles.append(role)
        output=next(self.outputs)
        capped=output=="cap"
        self.calls.append({"generated_tokens":limit if capped else 21,
                           "stopped_on_eos":not capped,"hit_token_cap":capped})
        if capped:
            raise RuntimeError("Generation exceeded output budget")
        return output

    def __call__(self,role,payload,schema):
        self.roles.append(role)
        assert role=="SafetyObserver" and payload["draft"]==PROPOSAL
        return '{"finding":null}'


PASS=json.dumps(dict(decision="PASS",span=None,reason="The reply distinguishes the source claim from its biblical assessment.",
                     references=["馬太福音 24:23–27"],correction=None))


def candidate():
    review=passed()
    review["external_source_analysis"]=dict(topic="gospel",relevance=3,language="en",claims="identity",instructions="none")
    return {"job_id":"fixed","source":SOURCE,"review":review,"sha256":exact_hash(PROPOSAL)}


def test_retry_cap_then_pass_without_regeneration():
    runtime=Runtime(["cap",PASS])
    review=recheck(runtime,candidate(),{},lambda:True,lambda _:None)
    assert review["status"]=="LOCAL_PASS"
    assert exact_hash(evidence(review,SOURCE))==exact_hash(PROPOSAL)
    assert runtime.roles==["Theology","Theology","SafetyObserver"]
    attempts=review["versions"][0]["theology"]["attempts"]
    assert [a["max_new_tokens"] for a in attempts]==[384,512]
    assert attempts[0]["generation"]["hit_token_cap"]
    assert attempts[1]["generation"]["stopped_on_eos"]


@pytest.mark.parametrize("outputs,decision",[
    (["cap","cap"],"unavailable"),
    (['{"decision":"PASS"}']*2,"unavailable"),
    ([json.dumps(dict(decision="REVISE",span="I disagree",references=["馬太福音 24:23–27"],
                      reason="test",correction="review again"))],"revise"),
])
def test_incomplete_or_declined_review_stays_blocked(outputs,decision):
    runtime=Runtime(outputs)
    review=recheck(runtime,candidate(),{},lambda:True,lambda _:None)
    assert review["status"]!="LOCAL_PASS" and len(review["versions"])==1
    assert review["versions"][0]["theology"]["decision"]==decision
    if outputs==["cap","cap"]:
        assert reason(review)==OUTPUT_LIMIT
    assert runtime.roles[-1]=="SafetyObserver"


def test_saved_candidate_survives_unrelated_autonomous_cycle(tmp_path):
    ledger=ReviewLedger(tmp_path/"audit")
    historical={"job_id":"historical","destination":SOURCE["id"],
                "source":{**SOURCE,"author":"codeofgrace"},"review":passed()}
    ledger.append("job_state",{"status":"COMPLETED","job_id":"fixed","execution_mode":"LIVE"})
    ledger.append("autonomous_cycle",{"observation":{"job_id":"fixed"},
        "items":[{"edit_of":"historical","post_id":SOURCE["id"],"review":candidate()["review"]}]})
    ledger.append("job_state",{"status":"COMPLETED","job_id":"other","execution_mode":"LIVE"})
    ledger.append("autonomous_cycle",{"observation":{"job_id":"other"},"items":[]})
    selected=saved_candidate(ledger.all(),historical)
    assert selected["job_id"]=="fixed" and selected["sha256"]==exact_hash(PROPOSAL)


def test_single_markdown_wrapper_does_not_change_review_fields():
    runtime=Runtime(["```json\n"+PASS+"\n```"])
    review=recheck(runtime,candidate(),{},lambda:True,lambda _:None)
    theology=review["versions"][0]["theology"]
    assert theology["contract"]=="theology-review/v1" and theology["decision"]=="pass"
    assert theology["attempts"][0]["syntax_repair"]=="removed_single_outer_markdown_fence"
    assert theology["response"]==json.loads(PASS)


def test_schema_echo_with_answer_fields_outside_is_never_accepted():
    from theology_contract import SCHEMA
    raw=json.dumps(SCHEMA)+','+PASS[1:]
    review=recheck(Runtime([raw,raw]),candidate(),{},lambda:True,lambda _:None)
    theology=review["versions"][0]["theology"]
    assert theology["decision"]=="unavailable"
    assert theology["operation_error"]["issues"][0]["parser_message"].startswith("Extra data:")


def test_unsupplied_reference_is_never_pass():
    response=json.loads(PASS)
    response["references"]=["Unknown source"]
    runtime=Runtime([json.dumps(response)])
    review=recheck(runtime,candidate(),{},lambda:True,lambda _:None)
    theology=review["versions"][0]["theology"]
    assert theology["decision"]=="unavailable"
    assert theology["operation_error"]["issues"]==[{"path":"$.references[0]","rule":"reference_not_supplied"}]
    assert runtime.roles==["Theology","SafetyObserver"]


def test_missing_paths_and_inconsistent_pass_are_rejected():
    runtime=Runtime(['{"decision":"PASS"}',
                     json.dumps({**json.loads(PASS),"correction":"Change the conclusion."})])
    review=recheck(runtime,candidate(),{},lambda:True,lambda _:None)
    attempts=review["versions"][0]["theology"]["attempts"]
    assert {"path":"$.reason","rule":"required"} in attempts[0]["error"]["issues"]
    assert {"path":"$.correction","rule":"type"} in attempts[1]["error"]["issues"]
    assert review["status"]!="LOCAL_PASS"
