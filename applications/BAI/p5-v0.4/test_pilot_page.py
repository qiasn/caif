from pathlib import Path
from types import SimpleNamespace

import pytest

import server543
from server543 import UnifiedApp, ReviewLedger
from pilot545 import Pilot, TARGET
from test_545 import API, COMMENT, SOURCE, passed
from test_p54 import Runtime
from pilot_review import OUTPUT_LIMIT


def setup(tmp_path,monkeypatch):
    def historical():
        return [{"kind":"autonomous_review","utc":"2026-12-16T02:36:09.340814+00:00",
                 "payload":{"job_id":"historical","destination":TARGET,"source":{**SOURCE,"author":"codeofgrace"},
                            "review":passed()}}]
    monkeypatch.setattr(server543,"Archive",lambda _:SimpleNamespace(all=historical))
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"jobs"),None,"fixture phrase")
    app.inherited_stop=False
    api=API({"success":True,"comment":{"id":COMMENT}})
    app.publication_pilot=Pilot(ReviewLedger(tmp_path/"pilot"),api)
    app.pilot_enabled=False
    app.execution_mode="LIVE"
    return app,api


def append_candidate(app,job_id,complete=True):
    app.publish_ledger.append("job_state",{"status":"COMPLETED","job_id":job_id,"execution_mode":"LIVE"})
    review=passed()
    if not complete:
        review.update(status="SKIPPED",reason="review_blocked")
        review["versions"][-1]["theology"]={"decision":"unavailable",
                                           "operation_error":{"code":"reviewer_output_limit"}}
    app.publish_ledger.append("autonomous_cycle",{"id":job_id,"observation":{"job_id":job_id},
        "items":[{"edit_of":"historical","post_id":TARGET,"review":review}]})


def test_disabled_explanation_recovery_and_id_free_view(tmp_path,monkeypatch):
    app,api=setup(tmp_path,monkeypatch)
    append_candidate(app,"saved",False)
    token=app.login("fixture phrase")
    status=app.pilot_action(token,"status",{})
    assert status["selected"]["job_id"]=="saved" and not status["offer"]
    assert any(row["detail"]==OUTPUT_LIMIT for row in status["checklist"])
    page=Path(__file__).with_name("first-publication.html").read_text()
    assert 'id="pilot-run"' not in page and 'id="pilot-hash"' not in page
    app.expires=0
    with pytest.raises(ValueError,match="Owner session"):
        app.pilot_action(token,"status",{})
    renewed=app.login("fixture phrase")
    assert app.pilot_action(renewed,"status",{})["selected"]["job_id"]=="saved"
    assert not api.sent


def test_choose_latest_valid_and_atomic_one_click_intent(tmp_path,monkeypatch):
    app,api=setup(tmp_path,monkeypatch)
    append_candidate(app,"passing")
    append_candidate(app,"newer-incomplete",False)
    token=app.login("fixture phrase")
    assert not app.pilot_action(token,"status",{})["offer"]
    app.pilot_enabled=True
    view=app.pilot_action(token,"status",{})
    assert view["selected"]["job_id"]=="passing" and view["offer"]
    expiry=app.expires
    assert view["offer"]==app.pilot_action(token,"status",{"poll":True})["offer"]
    assert expiry==app.expires
    with pytest.raises(ValueError,match="Confirmation"):
        app.pilot_action(token,"confirm",{"offer":"stale"})
    assert not api.sent
    receipt=app.pilot_action(token,"confirm",{"offer":view["offer"]})
    assert receipt["intent_id"] and receipt["status"]=="PUBLISHED"
    with pytest.raises(ValueError,match="Confirmation"):
        app.pilot_action(token,"confirm",{"offer":view["offer"]})
    assert len(api.sent)==1
    assert app.pilot_action(token,"status",{})["publication"]["status"]=="PUBLISHED"


def test_review_click_http_session_reconnect_and_dedup(tmp_path,monkeypatch):
    import json
    from http.client import HTTPConnection
    from threading import Event, Thread

    app,api=setup(tmp_path,monkeypatch)
    append_candidate(app,"saved",False)
    entered,release=Event(),Event()

    def review(runtime,candidate,knowledge,enabled,stage):
        assert candidate["job_id"]=="saved"
        stage("theology")
        entered.set()
        assert release.wait(5)
        return passed()

    monkeypatch.setattr(server543,"recheck",review)
    with server543.server_for(app,0) as server:
        server.RequestHandlerClass=server543.Handler
        from modules542 import Registry
        server.registry=Registry()
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()

        def request(path,data=None,cookie=None):
            client=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            headers={"Origin":f"http://127.0.0.1:{server.server_port}"}
            if cookie:
                headers["Cookie"]=cookie
            try:
                client.request("GET" if data is None else "POST",path,
                               None if data is None else json.dumps(data),headers)
                response=client.getresponse()
                body=response.read()
                return response.status,body,response.getheader("Set-Cookie")
            finally:
                client.close()

        try:
            assert b'id="complete-review"' in request("/agents/first-publication")[1]
            assert b'request("retry-theology",{review_marker:' in request("/first-publication.js")[1]
            path="/pilot545/retry-theology"
            data={"review_marker":None}
            assert request(path,data)[0]==409
            _,_,cookie=request("/login",{"phrase":"fixture phrase"})
            cookie=cookie.split(";")[0]
            status=lambda:json.loads(request("/pilot545/status",{"poll":True},cookie)[1])
            assert status()["retry_blocker"] is None
            code,body,_=request(path,data,cookie)
            assert code==200
            attempt=json.loads(body)
            assert attempt["status"]=="REVIEW_RUNNING" and entered.wait(3)
            assert status()["active_review"]["attempt_id"]==attempt["attempt_id"]
            assert request(path,data,cookie)[0]==409
            release.set()
            app.external_thread.join(4)
            assert status()["active_review"] is None
            assert status()["selected"]["valid"]
            assert status()["last_review_utc"]
            assert request(path,data,cookie)[0]==409
            assert [e["kind"] for e in app.publication_pilot.ledger.all()]==[
                "pilot_review_started","pilot_review_result"]
            assert not api.sent
        finally:
            release.set()
            server.shutdown()
            thread.join()
