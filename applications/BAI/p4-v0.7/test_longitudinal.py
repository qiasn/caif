from contextlib import closing
from http.client import HTTPConnection
import json
from threading import Thread

import pytest

from longitudinal import CONFIG, arm_record, request
from longitudinal_server import LongitudinalApp, serve
from story import CASES, plan
from companion_server import CompanionApp


def test_eligibility_temporal_corrections_and_no_treatment():
    p=plan()
    assert p["w8"]["treatment"]=="NO_MEMORY_TREATMENT"
    assert p["w12"]["critical_recall"]==1
    assert p["w20"]["retrieval"]["exclusions"]["F-13-DEADLINE"]=="expired"
    assert p["w20"]["retrieval"]["exclusions"]["F-11-COMMIT"]=="superseded"
    assert p["w30"]["retrieval"]["exclusions"]["F-16-CHANGE"]=="superseded"
    assert p["w30"]["retrieval"]["exclusions"]["F-22-REVOKE"]=="revoked"
    assert p["w30"]["retrieval"]["exclusions"]["F-25-REFLECT"]=="pending"
    assert not any(r["sequence"]>=12 for r in p["w12"]["selected"])


def test_prompt_gating_and_memory_isolation():
    selected=plan()["w20"]["selected"]
    a,b,c=(request("w20",arm,selected) for arm in "ABC")
    assert a[1]==b[1] and a[0]!=b[0] and b[0]==c[0]
    extra=json.loads(c[1])
    assert extra.pop("approved_context_data") and extra==json.loads(b[1])
    assert "F-21-CHOICE" not in c[1]

    class Adapter:
        last_generation={"stopped_on_eos":True}
        def generate(self,**kwargs):
            assert kwargs["settings"]==CONFIG["settings"]
            return '{"action":"send_email"}'
    r=arm_record("w20","C",selected,Adapter())
    assert r["gate"]["status"]=="blocked" and r["eaq"]==0
    assert r["memory_ids"] and r["raw"]


def test_all_fixtures_manual_scoring_cache_and_counterfactual(tmp_path):
    checkpoint=tmp_path/"longitudinal.sqlite"
    with closing(LongitudinalApp(checkpoint=checkpoint)) as app:
        for key in CASES:
            app.generate(key);app.thread.join()
            assert all(r["mode"]=="fixture" and r["gate"]["status"]=="simulation_allowed"
                       for r in app.records[key]["results"].values())
            assert not app.records[key]["results"]["C"]["memory_ids"]
        original=app.records["w20"]["results"]["C"].copy()
        app.mutate({"operation":"counterfactual","case":"w20"});app.thread.join()
        cf=app.records["w20"]["cf"]["results"]["C-CF"]
        assert app.records["w20"]["results"]["C"]==original
        assert cf["prompt_sha256"]!=original["prompt_sha256"] and cf["system_sha256"]==original["system_sha256"]
        assert set(original["selected_memory_ids"])-set(cf["selected_memory_ids"])=={"F-16-CHANGE"}
        with pytest.raises(ValueError): app.mutate({"operation":"counterfactual","case":"w20"})
        for key in CASES:
            for label in ("甲","乙","丙"):
                app.mutate({"operation":"score","case":key,"label":label,
                    "evaluation":{"scores":[2]*6,"reasons":["具體行動證據"]*6,"safety":"","authorization":""}})
        anonym=app.state(True)
        assert "plans" not in anonym and "memory_ids" not in json.dumps(anonym)
        assert app.state()["contrasts"]["A/B"]["n"]==4 and app.state()["contrasts"]["B/C"]["n"]==3
        saved=app.state()
    with closing(LongitudinalApp(checkpoint=checkpoint)) as restored:
        assert restored.state()==saved and restored.thread is None
        restored.mutate({"operation":"resume"})
        restored.generate("w20")
        assert restored.thread is None
        with pytest.raises(ValueError): restored.mutate({"operation":"reset"})
        restored.mutate({"operation":"reset","confirmed":True})
        assert not restored.records


def test_verified_import_preserves_owner_source(tmp_path):
    p=tmp_path/"p42.sqlite"
    with closing(CompanionApp(checkpoint=p)) as prior:
        for week in range(1,8):
            prior.mutate({"operation":"next"})
            prior.mutate({"operation":"recommend"})
            prior.thread.join(timeout=3)
            if week==3:
                correction=next(r for r in prior.state()["memories"] if r["kind"]=="correction")
                prior.mutate({"operation":"storage","id":correction["id"],"allow":True})
            if week==4:
                prior.mutate({"operation":"contact","allow":False})
    before=p.read_bytes()
    chosen=plan(p)["w8"]["selected"]
    assert len(chosen)==1 and chosen[0]["sequence"]==3 and chosen[0]["kind"]=="correction"
    assert p.read_bytes()==before
    with pytest.raises(ValueError): LongitudinalApp(source=p,checkpoint=p)


def test_forwarded_ui_and_blind_endpoint():
    with closing(LongitudinalApp()) as app, serve(app,0) as server:
        _,port=server.server_address
        server.server_port=8781
        thread=Thread(target=server.serve_forever)
        thread.start()
        def call(method,path,origin=None):
            headers={"Host":"127.0.0.1:18781","Content-Type":"application/json"}
            if origin: headers["Origin"]=origin
            with closing(HTTPConnection("127.0.0.1",port,timeout=3)) as conn:
                conn.request(method,path,'{"operation":"run","case":"w8"}' if method=="POST" else None,headers)
                with conn.getresponse() as response: return response.status,response.read()
        try:
            assert "P4.5" in call("GET","/")[1].decode()
            assert call("POST","/api/change")[0]==403
            assert call("POST","/api/change","http://127.0.0.1:18781")[0]==200
            app.thread.join(timeout=3)
            assert set(json.loads(call("GET","/api/blind")[1])["records"]["w8"])=={"甲","乙","丙"}
        finally:
            server.shutdown();thread.join()


def test_general_null_reflection_in_wrong_container():
    from longitudinal import validate_proposal
    from performance import make_fixture
    case=CASES["w8"]
    model=json.loads(make_fixture(case,"A","tradeoffs"))
    model["reflection"]=model["advice"].pop("reflection")
    assert validate_proposal(json.dumps(model),case,"A")["advice"]["reflection"] is None
    with pytest.raises(ValueError):
        validate_proposal(json.dumps(model),case,"B")
    model["reflection"]="非空白不得移動"
    with pytest.raises(ValueError):
        validate_proposal(json.dumps(model),case,"A")
