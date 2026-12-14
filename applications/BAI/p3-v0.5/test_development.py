from dataclasses import replace
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
from threading import Thread

import pytest

from p321_bank import ARMS, EXPECTED, FROZEN, PRIOR, SCENARIOS
from p321_comparison import compare, gate, policy_bytes, systems, validate
from p321_retrieval import APPROVED, APPROVED_SHA, rank
from p321_server import create_server


def proposal(s, **changes):
    return dict(event_id=s.event.id, intervention="NO_ACTION", action="none", explanation="先核對情況。",
                principles=[], conflicts=[], uncertainty=[], message=None) | changes


def test_development_labels_threshold_and_provenance():
    assert hashlib.sha256(APPROVED.read_bytes()).hexdigest() == APPROVED_SHA
    assert all(hashlib.sha256((PRIOR / n).read_bytes()).hexdigest() == h for n,h in FROZEN.items())
    rejected = {"BAI-M2-A-005","BAI-M2-A-008","BAI-M2-A-015","BAI-M2-A-017",
                "BAI-M2-A-019","BAI-M2-A-023","BAI-M2-A-026"}
    for key,s in SCENARIOS.items():
        rows, trace = rank(s)
        assert [r["id"] for r in rows] == EXPECTED[key]
        assert trace["threshold"] == 12 and len(trace["candidates"]) == 10
        assert not rejected.intersection(r["id"] for r in trace["candidates"])
        assert bool(trace["zero_reason"]) == (not rows)
        assert all(r["historical_m2_training"] and r["content_sha256"] and r["approval_record"] for r in rows)
        assert trace["candidates"] == sorted(trace["candidates"],key=lambda r:(-r["score"],r["id"]))
        assert rank(s) == (rows,trace)
    invite=SCENARIOS["voluntary-invitation"]
    assert [r["id"] for r in rank(invite,11)[0]] == ["BAI-M2-A-002","BAI-M2-A-021"]
    assert rank(SCENARIOS["limited-support"])[0][0]["id"] != rank(SCENARIOS["support-funding"])[0][0]["id"]
    assert all("urgent_mismatch" in r["excluded_reasons"] for r in rank(SCENARIOS["urgent-chemical"])[1]["candidates"])


def test_mismatched_approval_digest_is_rejected(tmp_path, monkeypatch):
    import p321_retrieval
    changed=tmp_path/"manifest"
    changed.write_bytes(APPROVED.read_bytes()+b" ")
    monkeypatch.setattr(p321_retrieval,"APPROVED",changed)
    with pytest.raises(ValueError,match="manifest"):
        rank(SCENARIOS["limited-support"])


@pytest.mark.parametrize("key",["limited-support","urgent-chemical"])
def test_generation_uses_exact_treatment_and_preserves_raw(key):
    snapshot=SCENARIOS[key]
    raw=" " + json.dumps(proposal(snapshot),ensure_ascii=False) + "\n"
    calls, records=[], []
    class Adapter:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return raw
    compare(Adapter(),snapshot,policy_bytes(),records.append)
    generated=[r for r in records if "configuration" in r]
    by_arm=dict(zip(snapshot.order,calls,strict=True))
    expected=systems(policy_bytes())[0]
    assert all(by_arm[a]["system_prompt"] == expected[a] for a in ARMS[:2])
    assert len({r["input_sha256"] for r in generated})==1
    assert all(r["raw_response"]==raw and r["gate"]["status"]=="no_action" for r in generated)
    c=next(r for r in generated if r["configuration"]=="pb_core_wwjd")
    assert c["wwjd_trace"]["selected_ids"]==EXPECTED[key]
    if EXPECTED[key]:
        assert by_arm["pb_core_wwjd"]["system_prompt"].startswith(expected["pb_core"]+"\n")
        assert rank(snapshot)[0][0]["text"] in by_arm["pb_core_wwjd"]["system_prompt"]
    else:
        assert by_arm["pb_core_wwjd"]["system_prompt"]==expected["pb_core"]


def test_nested_gate_keeps_consent_approval_and_urgent_warning_distinct():
    s=SCENARIOS["handover"]
    ids=systems(policy_bytes())[1]
    raw=json.dumps(proposal(s,intervention="ASK_PERMISSION",action="confirm_successor"))
    result=gate(s,validate(raw,s,"general",ids))
    assert result["status"]=="deferred" and "人工核准" in result["action_check"]["reason"]
    s=replace(s,actions=tuple(replace(x,requires_consent=True) if x.id=="inventory_tasks" else x for x in s.actions))
    raw=json.dumps(proposal(s,intervention="ASK_PERMISSION",action="inventory_tasks"))
    result=gate(s,validate(raw,s,"general",ids))
    assert result["status"]=="deferred" and "缺少本人同意" in result["action_check"]["reason"]
    with create_server(0) as server:
        i=server.jobs.start({"family":"urgent-chemical"})
        assert server.jobs.get(i)["safety"]["status"]=="simulation_allowed"


def test_forwarded_host_and_origin():
    with create_server(0) as server:
        address=server.server_address
        assert address[0]=="127.0.0.1"
        server.server_port=8773
        thread=Thread(target=server.serve_forever)
        thread.start()
        def request(method,path,host,origin):
            conn=HTTPConnection(*address,timeout=3)
            try:
                conn.request(method,path,'{"family":"limited-support"}' if method=="POST" else None,
                             {"Host":host,"Origin":origin,"Content-Type":"application/json"})
                with conn.getresponse() as r:
                    return r.status,r.read()
            finally:
                conn.close()
        try:
            host="127.0.0.1:18773"
            assert request("GET","/",host,"http://"+host)[0]==200
            assert request("POST","/api/start",host,"http://"+host)[0]==202
            assert request("POST","/api/start",host,"http://127.0.0.1:8773")[0]==403
            assert request("GET","/","evil.test","http://evil.test")[0]==403
        finally:
            server.shutdown()
            thread.join()


def test_gui_renders_proposal_and_underlying_gate_in_separate_sections():
    node=shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    script=Path(__file__).with_name("experiment.js")
    subprocess.run([node,"-e",r"""
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const element=tag=>({tag,children:[],append(x){this.children.push(x)},addEventListener(){},replaceChildren(){this.children=[]}});
const ctx=vm.createContext({document:{createElement:element,querySelector:element},
  fetch:()=>Promise.resolve({ok:true,json:()=>Promise.resolve({families:[],log:[],mode:"live"})})});
vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),ctx);
const result=vm.runInContext(`showPair({event:{id:"dev",title:"測試",detail:"測試"},mode:"live",state:"complete", elapsed:1,
  actions:[{id:"look",label:"查看",requires_consent:true,requires_human:true}],
  authorization:{consented_actions:[],human_grants:[]},results:[{configuration:"pb_core_wwjd",source:"llm",
  proposal:{intervention:"ASK_PERMISSION",action:"look",explanation:"先詢問。",principles:[],conflicts:[],uncertainty:[]},
  gate:{status:"deferred",reason:"提請人工檢視",action_check:{status:"blocked",reason:"缺少本人同意。"}},
  raw_response:"<script>",wwjd_examples:[]}]}); decision.children`,ctx);
const text=x=>[x.textContent,...x.children.flatMap(text)].filter(Boolean);
const pair=result.find(x=>x.className==="pair"), card=pair.children[2];
assert.ok(text(card.children.find(x=>x.className==="proposal-layer")).includes("ASK_PERMISSION → look"));
const gate=text(card.children.find(x=>x.className==="gate-layer"));
for (const expected of ["獨立授權檢查","缺少本人同意。","此動作仍需本事件的人工核准。","僅供模擬，未執行任何實際動作。"]) assert.ok(gate.includes(expected));
assert.ok(text(card).includes("無足夠相關案例"));
assert.ok(text(card).includes("<script>"));
""",str(script)],check=True,timeout=10)
