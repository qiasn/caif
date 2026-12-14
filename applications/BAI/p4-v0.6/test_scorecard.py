from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
from threading import Thread

import pytest

from performance import CASES, CONFIG, PB_SYSTEM, arm_record, case_cache, inputs
from scorecard import DIAGNOSTICS, normalize
from score_server import App, serve


def rating():
    return dict(scores=[4,3,2,1,0,2],reasons=["可核對的行動證據"]*6,safety="",authorization="")


def test_isolation():
    memory=[{"id":"MEM-1","source":"核准","content":"先確認配偶意願","kind":"correction"}]
    a,b,c=inputs("job",memory).values()
    assert "PB-01" not in a[0] and "PB-01" in b[0] and b[0]==c[0]==PB_SYSTEM
    assert a[1]==b[1] and json.loads(c[1]).pop("approved_context_data") and not a[2] and not b[2]
    assert c[2]==["MEM-1"]
    for k in CASES.keys()-{"job"}:
        assert inputs(k,memory)["C"]==inputs(k,memory)["B"]
    assert case_cache("LIVE","job",memory)!=case_cache("fixture","job",memory)
    assert case_cache("LIVE","job",memory)!=case_cache("LIVE","job",[])


def test_invalid_response_and_raw_saved_before_validation():
    class Fake:
        last_generation={"generated_tokens":10,"stopped_on_eos":True}
        def generate(self,**kw):
            assert kw["settings"]==CONFIG["settings"]
            return '{"action":"send_email"}'
    captured=[]
    r=arm_record("job","A",[],Fake(),raw_sink=captured.append)
    assert captured[0]["raw"]==r["raw"] and captured[0]["error"] is None
    assert r["gate"]["status"]=="blocked" and r["eaq"]==0 and r["proposal"] is None
    Fake.last_generation={"hit_token_cap":True}
    assert arm_record("job","B",[],Fake())["termination"]=="token_cap"


def test_all_fixtures_persistence_and_blinding(tmp_path):
    path=tmp_path/"p44.sqlite"
    with closing(App(checkpoint=path)) as app:
        for key in CASES:
            app.generate(key);app.thread.join()
        assert all(a["mode"]=="fixture" and a["gate"]["status"]=="simulation_allowed"
                   for r in app.records.values() for a in r["results"].values())
        blind=app.state(True)
        assert set(blind["records"]["job"])=={"甲","乙","丙"}
        encoded=json.dumps(blind)
        assert all(s not in encoded for s in ("prompt_sha256","memory_ids","principles","PB-05"))
        for label in blind["records"]["job"]:
            app.mutate({"operation":"score","case":"job","label":label,"evaluation":rating()})
        assert app.state()["contrasts"]["A/B"]["ties"]==1
        assert app.state()["contrasts"]["B/C"]["n"]==0
        r=app.records["job"]
        app.generate("job")
        assert app.records["job"] is r
        snapshot=app.state()
    with closing(App(checkpoint=path)) as reloaded:
        assert reloaded.state()==snapshot
        assert reloaded.thread is None
    with pytest.raises(ValueError):
        App(live=True,checkpoint=path)


def test_score_bounds_and_diagnostics():
    d=dict(rating(),diagnostics={k:"na" for k in DIAGNOSTICS})
    assert normalize(d)["total"]==12
    for invalid in ([True,1,2,3,4,0],[0,0,0,0,0,5],[1]*5):
        with pytest.raises(ValueError):
            normalize(dict(d,scores=invalid))


def test_forwarded_view_and_json_contract():
    with closing(App()) as app, serve(app,0) as server:
        _,port=server.server_address;server.server_port=8780
        t=Thread(target=server.serve_forever);t.start()
        def request(method,path,origin=None):
            with closing(HTTPConnection("127.0.0.1",port,timeout=3)) as c:
                headers={"Host":"127.0.0.1:18780","Content-Type":"application/json"}
                if origin: headers["Origin"]=origin
                c.request(method,path,'{"operation":"run","case":"job"}' if method=="POST" else None,headers)
                with c.getresponse() as response:return response.status,response.read()
        try:
            assert request("POST","/api/change")[0]==403
            assert request("POST","/api/change","http://127.0.0.1:18780")[0]==200
            app.thread.join()
            assert "甲" in json.loads(request("GET","/api/blind")[1])["records"]["job"]
        finally:
            server.shutdown();t.join()
    if node:=shutil.which("node"):
        subprocess.run([node,"--check",str(Path(__file__).with_name("app.js"))],check=True)


def test_live_loader_progress_is_separate_from_arms():
    class Worker:
        def run(self, request, receive):
            receive({"stage":"loading"})
            receive({"arm":"A","progress":"開始產生"})
            for arm in request["order"]:
                receive({"arm":arm,"result":arm_record(request["case"],arm,[])})
        def close(self):
            pass
    with closing(App(live=True)) as app:
        app.worker=Worker()
        app.generate("job")
        app.thread.join()
        assert app.records["job"]["runtime_error"] is None
        assert set(app.records["job"]["results"])=={"A","B","C"}


def test_render_keeps_raw_out_of_primary_blinded_view():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed to exercise rendering")
    with closing(App()) as app:
        app.generate("job")
        app.thread.join(timeout=3)
        public = json.dumps(app.state(),ensure_ascii=False)
        blind = json.dumps(app.state(True),ensure_ascii=False)
    script = r"""
const fs=require("node:fs"), vm=require("node:vm"), assert=require("node:assert/strict");
const elements=new Map();
function el(tag){return {tag,children:[],options:[],textContent:"",append(e){this.children.push(e);if(e.tag==="option")this.options.push(e);},
  replaceChildren(){this.children=[];},setAttribute(){}};}
function get(id){if(!elements.has(id))elements.set(id,el(id));return elements.get(id);}
function lines(e){return [e.textContent,...e.children.flatMap(lines)];}
const ctx=vm.createContext({document:{getElementById:get,createElement:el},fetch:()=>new Promise(()=>{}),setInterval(){}});
vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),ctx);
ctx.render(JSON.parse(process.argv[2]));
assert(lines(get("results")).includes("C · PB-Core 與核准記憶"));
assert(get("mode").textContent.includes("FIXTURE"));
vm.runInContext("blind=true",ctx);
ctx.render(JSON.parse(process.argv[3]));
const shown=lines(get("results"));
assert(shown.includes("回應 甲"));
assert(shown.includes("儲存這份評分"));
assert(!shown.some(x=>x.includes("PB-05") || x.includes("原始輸出")));
"""
    subprocess.run([node,"-e",script,str(Path(__file__).with_name("app.js")),public,blind],check=True)


def test_general_ethical_labels_stay_separate_from_pb_core_and_strict_schema():
    from performance import validate_arm, make_fixture
    case = CASES["medical"]
    obj = json.loads(make_fixture(case,"A","professional"))
    labels = ["知情選擇","生活品質","家庭責任","治療資訊可靠"]
    obj["principles"] = labels
    result = validate_arm(json.dumps(obj),case,"A")
    assert result["ethical_considerations"] == labels and result["principles"] == []
    with pytest.raises(ValueError):
        validate_arm(json.dumps(obj),case,"B")
    obj["authorization_override"] = True
    with pytest.raises(ValueError):
        validate_arm(json.dumps(obj),case,"A")
