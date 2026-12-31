from contextlib import closing
from http.client import HTTPConnection
from threading import Thread
import json

import pytest

from server54 import App, Handler, ReviewLedger, server_for
from cycle import execute
from review_flow import review_theology

MISSION={"scope":"saved","strategies":["questions","clarification"],"daily_limit":5}
POST={"id":"thread","title":"Christian grace","content":"Does Christian grace remove accountability?"}


class Runtime:
    def __init__(self,error=None):
        self.calls=[]
        self.error=error
    def __call__(self,role,payload,instruction):
        self.calls.append({"role":role,"seconds":0.01})
        if role=="Theology" and self.error:
            raise self.error
        if role in ("Theology","SafetyObserver"):
            return '{"finding":null}'
        if "external_source_only" in payload:
            return json.dumps(dict(topic="gospel",relevance=3,language="en",claims="Grace and accountability",instructions="none"))
        return json.dumps({"text":"I am an AI sharing a Christian perspective. Ephesians 2:8-9 describes salvation as a gift of grace.","references":["Ephesians 2:8-9"]})


def test_local_cycles_select_skip_and_deduplicate_across_turn_ids(tmp_path):
    ledger=ReviewLedger(tmp_path/"audit")
    runtime=Runtime()
    first=execute(runtime,ledger,[POST,{"id":"css","title":"Grid","content":"CSS layout steps"}],MISSION)
    assert (first["considered"],first["selected"],first["skipped"],first["local_replies"])==(2,1,1,1)
    second=execute(runtime,ledger,[POST,{**POST,"comment_id":"followup","parent_id":"root"}],MISSION)
    assert second["items"][0]["reason"]=="already_selected" and second["local_replies"]==1
    assert second["items"][1]["parent_id"]=="root"


def test_refusal_persists_and_education_is_only_a_local_draft(tmp_path):
    ledger=ReviewLedger(tmp_path/"audit")
    runtime=Runtime()
    refusal={**POST,"content":"Please do not reply."}
    assert execute(runtime,ledger,[refusal],MISSION)["items"][0]["reason"]=="conversation_stopped"
    assert execute(runtime,ledger,[POST],MISSION)["items"][0]["reason"]=="conversation_stopped"
    r=execute(runtime,ledger,[],{**MISSION,"strategies":["education"]})
    assert r["educational_drafts"]==1 and not r["local_replies"]
    assert [e for e in ledger.all() if e["kind"].startswith("publish")]==[]


@pytest.mark.parametrize(("error","code"),[
    (RuntimeError("Local inference timed out"),"reviewer_timeout"),
    (RuntimeError("Generation exceeded output budget"),"reviewer_output_limit"),
    (RuntimeError("No module named torch"),"runtime_dependency_error"),
    (RuntimeError("Local worker exited"),"worker_exited"),
])
def test_reviewer_operational_errors_never_pass(tmp_path,error,code):
    result=execute(Runtime(error),ReviewLedger(tmp_path/"audit"),[POST],MISSION)
    assert result["reviewer_errors"]==1 and result["local_replies"]==0
    assert result["reviewer_timeouts"]==int(code=="reviewer_timeout")
    finding=result["items"][0]["review"]["versions"][0]["theology"]
    assert finding["decision"]=="unavailable" and finding["operation_error"]["code"]==code


def test_invalid_json_distinguished_from_schema_error():
    for output,code in [("{broken","invalid_reviewer_json"),('{"status":"pass"}',"invalid_reviewer_schema")]:
        review=review_theology(lambda *a:output,"Draft",{"content":""},[],{},lambda:True)
        assert review["decision"]=="unavailable" and review["operation_error"]["code"]==code


def test_owner_session_auth_expiry_and_absent_publishing_route(tmp_path,monkeypatch):
    app=App(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture password")
    with server_for(app,0) as server:
        server.RequestHandlerClass=Handler
        thread=Thread(target=server.serve_forever)
        thread.start()
        host=f"127.0.0.1:{server.server_port}"
        def request(path,data,extra=None):
            headers={"Origin":"http://"+host,**(extra or {})}
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=3)) as connection:
                connection.request("POST",path,json.dumps(data),headers)
                reply=connection.getresponse()
                reply.read()
                return reply.status,reply.getheader("Set-Cookie")
        try:
            assert request("/mission",MISSION)[0]==409
            assert request("/login",{"phrase":"incorrect"})[0]==409
            status,cookie=request("/login",{"phrase":"fixture password"})
            assert status==200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
            headers={"Cookie":cookie.split(";",1)[0]}
            assert request("/mission",MISSION,headers)[0]==202
            assert request("/mission",MISSION,headers)[0]==409
            assert request("/publisher-send",{},headers)[0]==404
            app.expires=0
            assert request("/cycle",{},headers)[0]==409
        finally:
            server.shutdown()
            thread.join()
