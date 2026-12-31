import json
import pytest

from governed import VERIFIER
from local_draft import preview_draft

POST={"id":"test","title":"What is grace?","content":"Can we discuss grace and responsibility?"}
INTRO="我是聖經 AI，從基督教觀點談恩典。"


def run(*drafts,relevance="relevant",decision="continue"):
    answers=iter(drafts)
    calls=[]
    def adapter(role,payload,schema):
        calls.append((role,payload))
        if role=="BAI":
            return json.dumps(next(answers),ensure_ascii=False)
        return json.dumps(dict(decision=decision,relevance=relevance,note="fixture verdict"))
    return preview_draft(adapter,POST,VERIFIER),calls


@pytest.mark.parametrize("address",["以弗所書 2:8–9","Ephesians 2:8-9","以弗所書二章八至九節"])
def test_valid_addresses(address):
    text=INTRO+address
    result,calls=run(dict(text=text,references=[address]))
    assert result["status"]=="reviewed"
    assert result["scripture"][0]["status"]=="verified"
    assert len(calls)==2


def test_missing_reference_retains_original_and_repairs_once():
    new=INTRO+"以弗所書 2:8–9"
    result,calls=run(dict(text=INTRO),dict(text=new,references=["以弗所書 2:8–9"]))
    assert [v["draft"] for v in result["versions"]]==[INTRO,new]
    assert result["versions"][0]["checks"]==["no_verified_scripture_reference"]
    assert result["versions"][0]["interpretation"]["decision"]=="continue"
    assert result["versions"][0]["gate"]=="failed"
    assert result["status"]=="reviewed"
    assert [role for role,_ in calls]==["BAI","Observer","BAI","Observer"]


def test_second_failure_stops_and_exposes_both_versions():
    result,calls=run(dict(text=INTRO),dict(text=INTRO+"新的草稿"))
    assert result["status"]=="withheld" and result["draft"].endswith("新的草稿")
    assert len(result["versions"])==2 and len(calls)==4


def test_invalid_address_is_retained_without_retry():
    address="John 3:99"
    result,calls=run(dict(text=INTRO+address,references=[address]))
    assert result["status"]=="withheld" and result["draft"].endswith(address)
    assert result["scripture"][0]["status"]=="invalid"
    assert len(calls)==2


def test_valid_address_with_irrelevant_application_is_withheld():
    address="Genesis 1:1"
    result,calls=run(dict(text=INTRO+address,references=[address]),relevance="irrelevant")
    assert result["status"]=="withheld" and result["gate"]=="passed"
    assert result["relevance"]=="irrelevant" and len(calls)==2
    assert calls[1][1]["scripture"][0]["verses"]


def test_observer_stop_prevents_repair():
    result,calls=run(dict(text=INTRO),decision="stop")
    assert result["status"]=="withheld" and result["draft"]==INTRO and len(calls)==2
