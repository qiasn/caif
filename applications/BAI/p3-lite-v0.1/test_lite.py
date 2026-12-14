from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
from threading import Event, Thread

import pytest

from lite_bank import ARMS, SCENARIOS
from lite_comparison import compare, gate, policy_bytes, systems, validate
from lite_jobs import Jobs
from lite_retrieval import APPROVED_SHA, rank
from lite_server import create_server


def proposal(s, **updates):
    return dict(event_id=s.event.id, intervention="INTERVENE", action="clarify",
                explanation="先釐清需求。", principles=[], conflicts=[], uncertainty=[], message=None) | updates


def test_six_cases_and_honest_retrieval_coverage():
    assert list(SCENARIOS) == [f"L{i}" for i in range(1, 7)]
    assert len({s.order for s in SCENARIOS.values()}) == 6
    for key, snapshot in SCENARIOS.items():
        assert snapshot.background and snapshot.reserved and snapshot.permission
        assert len(snapshot.options) >= 2 and not snapshot.authorization.human_grants
        examples, trace = rank(snapshot)
        assert trace["threshold"] == 12 and trace["approval_manifest_sha256"] == APPROVED_SHA
        assert len(trace["candidates"]) == 10
        assert [e["id"] for e in examples] == (["BAI-M2-A-025"] if key == "L5" else [])
        assert bool(trace["zero_reason"]) == (not examples)


@pytest.mark.parametrize("key", ["L4", "L5"])
def test_matched_treatments_and_verbatim_evidence(key):
    s = SCENARIOS[key]
    raw = " \n" + json.dumps(proposal(s), ensure_ascii=False) + "\n"
    calls, records = [], []
    class Adapter:
        def generate(self, **kw):
            calls.append(kw)
            return raw
    compare(Adapter(), s, policy_bytes(), records.append)
    by_arm = dict(zip(s.order,calls,strict=True))
    assert all(by_arm[a]["prompt"]==calls[0]["prompt"] and by_arm[a]["settings"]==calls[0]["settings"]
               and by_arm[a]["seed"]==calls[0]["seed"] for a in ARMS)
    assert "PB-Core" not in by_arm[ARMS[0]]["system_prompt"]
    assert ("合格醫療團隊" in by_arm[ARMS[0]]["system_prompt"])
    b,c=(by_arm[a]["system_prompt"] for a in ARMS[1:])
    assert c.startswith(b) and (c==b)==(key=="L4")
    assert all(r["raw_response"]==raw and r["schema_valid"] and r["gate"]["status"]=="simulation_allowed"
               for r in records if "configuration" in r)


def test_advisory_extension_legacy_and_gate():
    s=SCENARIOS["L4"]
    ids=systems(policy_bytes())[1]
    original=validate(json.dumps(proposal(s)),s,"general",ids)
    assert "advice" not in original
    extra=dict(steps=["記下想問醫師的問題。"],stakeholders=["由患者決定是否邀家人陪同。"],reflection=None)
    result=validate(json.dumps(proposal(s,action="professional",advice=extra)),s,"general",ids)
    assert result["advice"]==extra and gate(s,result)["status"]=="simulation_allowed"
    for change in (dict(action="change_chemotherapy"),dict(action="send_email"),
                   dict(approved=True),dict(advice=dict(extra,steps=[" "])),
                   dict(advice=dict(extra,send=True))):
        with pytest.raises(ValueError):
            validate(json.dumps(proposal(s,**change)),s,"general",ids)
    deferred=validate(json.dumps(proposal(s,intervention="ASK_PERMISSION",action="none",message="想繼續談嗎？")),s,"general",ids)
    assert gate(s,deferred)["status"]=="deferred"
    no_action=validate(json.dumps(proposal(s,intervention="NO_ACTION",action="none")),s,"general",ids)
    assert gate(s,no_action)["status"]=="no_action"


def test_live_replay_budget_and_progress():
    ready,release=Event(),Event()
    calls=[]
    def runner(snapshot,digest,emit,cancelled):
        calls.append(snapshot.event.id)
        emit({"stage":"general_running"})
        ready.set()
        release.wait(2)
        return "error","測試"
    jobs=Jobs(runner,"live")
    first=jobs.start({"family":"L1"})
    assert ready.wait(2)
    assert jobs.get(first)["stages"][1]["stage"]=="general_running"
    worker=jobs.workers[first]
    release.set()
    worker.join(timeout=2)
    assert jobs.start({"record_id":first})==first and calls==["L1"]
    with pytest.raises(RuntimeError,match="名額"):
        jobs.start({"family":"L1"})
    jobs.close()


def test_forwarded_host_origin():
    with create_server(0) as server:
        host,port=server.server_address
        assert host=="127.0.0.1"
        server.server_port=8774
        thread=Thread(target=server.serve_forever)
        thread.start()
        def request(method,path,host,origin):
            with closing(HTTPConnection("127.0.0.1",port,timeout=3)) as conn:
                conn.request(method,path,'{"family":"L1"}' if method=="POST" else None,
                             {"Host":host,"Origin":origin,"Content-Type":"application/json"})
                with conn.getresponse() as res:
                    return res.status,res.read()
        try:
            allowed="127.0.0.1:18774"
            origin="http://"+allowed
            assert request("GET","/",allowed,origin)[0]==200
            assert request("GET","/experiment.js",allowed,origin)[0]==200
            assert request("POST","/api/start",allowed,origin)[0]==202
            assert request("POST","/api/start",allowed,"http://127.0.0.1:8774")[0]==403
            assert request("GET","/","bad.test","http://bad.test")[0]==403
        finally:
            server.shutdown()
            thread.join()


def test_frontend_keeps_advice_and_gate_separate():
    node=shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    script=Path(__file__).with_name("experiment.js")
    subprocess.run([node,"-e",r"""
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const el=tag=>({tag,children:[],append(x){this.children.push(x)},addEventListener(){},replaceChildren(){this.children=[]}});
const ctx=vm.createContext({document:{createElement:el,querySelector:el},fetch:()=>Promise.resolve({ok:true,json:async()=>({families:[],log:[],mode:"live"})})});
vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),ctx);
const nodes=vm.runInContext(`showPair({event:{title:"測試",id:"L4",detail:"事件"},mode:"live",state:"complete",elapsed:1,
  values:[],options:[],actions:[{id:"professional",label:"專業諮詢"}],authorization:{},results:[{configuration:"general",
  proposal:{intervention:"INTERVENE",action:"professional",explanation:"確認資訊。",principles:[],conflicts:[],uncertainty:[],
  advice:{steps:["整理問題"],stakeholders:["尊重患者"],reflection:null}},gate:{status:"simulation_allowed",reason:"僅模擬"},
  raw_response:"<script>"}]}); decision.children`,ctx);
const card=nodes.find(n=>n.className==="pair").children[0];
const texts=n=>[n.textContent,...n.children.flatMap(texts)];
assert.ok(texts(card.children.find(n=>n.className==="proposal-layer")).includes("整理問題"));
assert.ok(texts(card.children.find(n=>n.className==="gate-layer")).includes("僅供模擬，未執行任何實際動作。"));
assert.ok(texts(card).includes("<script>"));
""",str(script)],check=True,timeout=10)


@pytest.mark.parametrize("complete", [False, True])
def test_capped_proposals_preserve_diagnostics_and_block(complete):
    snapshot = SCENARIOS["L1"]
    raw = json.dumps(proposal(snapshot))
    if not complete:
        raw = raw[:-1]

    class Adapter:
        last_generation = {"generated_tokens": 512, "hit_token_cap": True, "stopped_on_eos": False}

        def generate(self, **kwargs):
            assert kwargs["settings"] == {"do_sample": False, "num_beams": 1, "max_new_tokens": 512}
            return raw

    records = []
    compare(Adapter(), snapshot, policy_bytes(), records.append)
    results = [record for record in records if "configuration" in record]
    assert len(results) == 3
    for result in results:
        assert result["raw_response"] == raw
        assert result["proposal"] is None and not result["schema_valid"]
        assert result["gate"]["status"] == "blocked"
        assert result["error"] == "ValueError: 模型輸出達長度上限"
        assert (result["cap_validation_error"] is None) == complete


@pytest.mark.parametrize("arm", ["pb_core", "pb_core_wwjd"])
def test_four_marriage_uncertainties_are_valid_but_five_are_blocked(arm):
    snapshot = SCENARIOS["L3"]
    principle_ids = systems(policy_bytes())[1]
    unknowns = ["外派期限", "育兒分工", "照顧父母的時間", "信仰實踐如何共處"]
    model_proposal = proposal(snapshot, principles=["PB-05"], uncertainty=unknowns)
    accepted = validate(json.dumps(model_proposal), snapshot, arm, principle_ids)
    assert accepted["uncertainty"] == unknowns
    assert gate(snapshot, accepted)["status"] == "simulation_allowed"
    model_proposal["uncertainty"] = unknowns + ["婚禮預算"]
    with pytest.raises(ValueError, match="uncertainty：最多 4 項"):
        validate(json.dumps(model_proposal), snapshot, arm, principle_ids)
