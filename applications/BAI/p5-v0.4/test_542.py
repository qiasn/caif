from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
import json
from threading import Thread
from time import monotonic, sleep

from modules542 import Registry, Module, KnowledgeApp, KnowledgeHandler, LongitudinalApp, LongitudinalHandler
from server542 import Handler, UnifiedApp, ReviewLedger, server_for
from access import admin_token
from test_p54 import Runtime,POST, MISSION


def test_same_listener_real_p45_qanda_and_k2_admin(tmp_path):
    k1=tmp_path/"champion.sqlite"
    key=admin_token(k1)
    p45=LongitudinalApp(checkpoint=tmp_path/"p45.sqlite")
    k2=KnowledgeApp(tmp_path/"k2",k1,tmp_path,tmp_path)
    registry=Registry()
    registry.add(Module("/christian/ask",LongitudinalHandler,p45))
    registry.add(Module("/christian/admin",KnowledgeHandler,k2,"/admin"))
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    with server_for(app,0) as server:
        server.RequestHandlerClass=Handler
        server.registry=registry
        thread=Thread(target=server.serve_forever)
        thread.start()
        host=f"127.0.0.1:{server.server_port}"
        def call(method,path,body=None,headers=None):
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                client.request(method,path,json.dumps(body) if body else None,
                               {"Origin":"http://"+host,"Content-Type":"application/json",**(headers or {})})
                response=client.getresponse()
                return response.status,response.read()
        try:
            status,page=call("GET","/")
            assert status==200 and b"/christian/ask" in page and b"18781" not in page
            assert b"/christian/ask/app.js" in call("GET","/christian/ask")[1]
            assert b"/christian/ask/api/change" in call("GET","/christian/ask/app.js")[1]
            assert call("POST","/christian/ask/api/change",{"operation":"run","case":"w20"})[0]==200
            p45.thread.join(3)
            assert p45.records["w20"]["status"]=="complete"
            assert all(row["proposal"] for row in p45.records["w20"]["results"].values())
            assert call("GET","/christian/admin")[0]==200
            assert b"/christian/admin/api/admin" in call("GET","/christian/admin/admin.js")[1]
            assert call("GET","/christian/admin/api/admin")[0]==403
            assert call("GET","/christian/admin/api/admin",headers={"Origin":"http://unrelated.invalid","X-K1-Admin":key})[0]==403
            assert call("GET","/christian/admin/api/admin",headers={"X-K1-Admin":key})[0]==200
            assert call("POST","/christian/admin/api/index",{"operation":"index"})[0]==403
            assert call("GET","/christian/admin/advisor")[0]==200
            for path in ("/agents/history","/agents/admin","/admin","/report"):
                assert call("GET",path)[0]==200
            for path in ("/seeker/ask","/seeker/admin"):
                assert call("GET",path)[0]==503
            assert call("POST","/publisher-send",{"text":"fixture"})[0]==404
        finally:
            server.shutdown()
            thread.join()
            registry.close()


def test_manual_and_automatic_share_review_and_manual_stop(tmp_path):
    def create(name):
        app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/name),None,"fixture phrase")
        app.inherited_stop=False
        app.saved_posts=lambda:[POST]
        token=app.login("fixture phrase")
        app.mission_once(token,MISSION)
        return app,token
    auto,token=create("auto")
    auto.cycle(token)
    auto.external_thread.join(3)
    manual,token=create("manual")
    manual.cycle(token,manual=True,post_id=POST["id"])
    deadline=monotonic()+6
    while manual.busy and monotonic()<deadline:
        if manual.state54(token)["manual_waiting"]:
            manual.advance(token)
        else:
            sleep(.005)
    manual.external_thread.join(1)
    assert manual.job["status"]==auto.job["status"]=="COMPLETED"
    assert manual.cycle_result["items"][0]["review"]==auto.cycle_result["items"][0]["review"]
    trace=manual.state54(token)["manual_trace"]
    stages=[row["stage"] for row in trace]
    assert "observe" in stages and "select" in stages and "deterministic" in stages
    assert all(row["detail"]["seconds"]>=0 for row in trace if row["stage"]=="Theology")
    assert "manual_trace" not in manual.state54(None)
    stopping,token=create("stop")
    stopping.cycle(token,manual=True)
    deadline=monotonic()+3
    while not stopping.manual_waiting and monotonic()<deadline:
        sleep(.005)
    assert stopping.manual_waiting
    stopping.emergency_stop(token)
    stopping.external_thread.join(2)
    assert stopping.job["status"]=="STOPPED" and not stopping.runtime.calls
