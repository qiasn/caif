from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection
from threading import Event, Thread
from time import monotonic
import json

import pytest

from dashboard import report
from reliability import ReliableApp
from server541 import Handler, ReviewLedger, server_for


MISSION={"scope":"saved","strategies":["questions"],"daily_limit":5}


def app_for(tmp_path):
    class Runtime:
        calls=[]
    app=ReliableApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    app.inherited_stop=False
    token=app.login("fixture phrase")
    app.mission_once(token,MISSION)
    return app,token


def test_stop_requested_persists_then_acknowledges_and_reconnects(tmp_path,monkeypatch):
    app,token=app_for(tmp_path)
    entered,release=Event(),Event()
    def execute(*args,progress,**kwargs):
        progress("theology")
        entered.set()
        assert release.wait(3)
        progress("governance")
    monkeypatch.setattr("reliability.execute",execute)
    app.saved_posts=lambda:[]
    job=app.cycle(token)
    assert entered.wait(3)
    assert app.state54(token)["job"]["job_id"]==job
    app.emergency_stop(token)
    assert app.state54(token)["state"]=="STOP_REQUESTED"
    newer=app.login("fixture phrase")
    assert app.state54(newer)["job"]["job_id"]==job
    release.set()
    app.external_thread.join(3)
    assert app.state54(newer)["state"]=="STOPPED"
    states=[e["payload"] for e in app.publish_ledger.all() if e["kind"]=="job_state"]
    assert [e["status"] for e in states]==["RUNNING","RUNNING","STOP_REQUESTED","STOPPED"]
    assert all(e["updated_at"] and e["monotonic_seconds"] for e in states)
    assert not any(e["stage"]=="governance" for e in states)
    app.recover(newer)
    assert app.enabled()


@pytest.mark.parametrize(("expiration","timeout","expected"),[
    (False,False,"COMPLETED"),(True,False,"COMPLETED"),(False,True,"FAILED")
])
def test_job_completion_and_timeouts(tmp_path,monkeypatch,expiration,timeout,expected):
    app,token=app_for(tmp_path)
    app.saved_posts=lambda:[]
    if timeout:
        monkeypatch.setattr("reliability.CYCLE_LIMIT",0)
    def execute(*args,progress,**kwargs):
        if expiration:
            app.expires=0
        progress("record")
        return {"id":"cycle","considered":0}
    monkeypatch.setattr("reliability.execute",execute)
    job_id=app.cycle(token)
    app.external_thread.join(3)
    assert app.job["status"]==expected and app.job["job_id"]==job_id
    assert not app.busy


def test_restarted_server_marks_unfinished_job_failed_and_browser_ack_is_deduped(tmp_path):
    app,token=app_for(tmp_path)
    with app.lock:
        app.transition("RUNNING","draft",job_id="fixture")
    timestamp=app.job["updated_at"]
    app.browser_update(token,"fixture","stale")
    app.browser_update(token,"fixture",timestamp,timestamp)
    app.browser_update(token,"fixture",timestamp,timestamp)
    assert sum(e["kind"]=="job_view" for e in app.publish_ledger.all())==1
    restarted=ReliableApp(app.runtime,app.publish_ledger,None,"fixture phrase")
    restarted.recover_interrupted_job()
    assert restarted.job["status"]=="FAILED" and restarted.job["job_id"]=="fixture"


def test_report_counts_only_real_receipts_and_redacts_candidates():
    now=datetime(2026,12,17,12,tzinfo=timezone.utc)
    def event(kind,payload):
        return {"utc":now.isoformat(),"kind":kind,"payload":payload}
    cycle=event("autonomous_cycle",dict(id="one",considered=2,selected=1,skipped=1,seconds=3,items=[
        {"post_id":"post","comment_id":"incoming","status":"LOCAL_PASS","review":{
            "status":"LOCAL_PASS","final":"private fixture","versions":[{"draft":"private fixture"}]}}]))
    receipts=[event("publish_result",{"post_id":"post","comment_id":"unconfirmed","status":"stopped"}),
              event("publish_result",{"post_id":"post","comment_id":"receipt","status":"published"})]
    data=report([cycle,cycle],receipts+receipts,now)
    assert (data["counts"]["drafted"],data["counts"]["approved"],data["counts"]["published"])==(1,1,1)
    assert data["counts"]["external_replies"]==1
    assert "private fixture" not in json.dumps(data)


def test_portal_navigation_and_admin_routes(tmp_path):
    app,token=app_for(tmp_path)
    with server_for(app,0) as server:
        server.RequestHandlerClass=Handler
        serving=Thread(target=server.serve_forever)
        serving.start()
        try:
            for path in ("/","/admin","/report","/report-data","/admin541.js","/state54"):
                with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=5)) as c:
                    c.request("GET",path)
                    response=c.getresponse()
                    assert response.status==200
                    body=response.read().decode()
                    if path=="/":
                        assert "18781" in body and "18783/admin" in body
                        assert all(label in body for label in ("基督徒問答","基督徒管理員","慕道友問答","慕道友管理員","智能體歷史回訪","智能體管理員"))
                    if path=="/state54":
                        assert json.loads(body)["mission"] is None
        finally:
            server.shutdown()
            serving.join()


def test_one_login_during_warmup_then_recover_and_run_default(tmp_path,monkeypatch):
    class Runtime:
        calls=[]
    app=ReliableApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    app.inherited_stop=True
    app.busy=True
    app.readiness="BUSY"
    token=app.login("fixture phrase")
    assert app.state54(token)["authenticated"]
    with pytest.raises(ValueError):
        app.cycle(token)
    app.busy=False
    app.readiness="READY"
    assert app.state54(token)["state"]=="STOPPED"
    assert app.state54(token)["authenticated"]
    app.recover(token)
    app.saved_posts=lambda:[]
    seen=[]
    def execute(runtime,ledger,posts,mission,**kwargs):
        seen.append(mission)
        return {"id":"fixture","considered":0}
    monkeypatch.setattr("reliability.execute",execute)
    job_id=app.cycle(token)
    app.external_thread.join(3)
    assert app.job["job_id"]==job_id and app.job["status"]=="COMPLETED"
    assert seen[0]["scope"]=="saved"
    assert app.session(token)
