from collections import Counter
from http.client import HTTPConnection
from itertools import permutations
import json
from threading import Event, Thread
import time

import pytest

from p32_bank import ARMS, CATEGORIES, FROZEN, PILOT, SCENARIOS, load_bank
from p32_comparison import compare, gate, policy_bytes, systems, validate
from p32_jobs import Jobs, fixture, LiveWorker
from p32_server import create_server
from p32_wwjd import SCOPE, retrieve


def output(s, **updates):
    data = {"event_id": s.event.id, "intervention": "NO_ACTION", "action": "none",
            "explanation": "資料尚不足。", "principles": [], "conflicts": [],
            "uncertainty": [], "message": None}
    return json.dumps(data | updates)


def completed(jobs, identifier):
    until = time.monotonic() + 3
    while time.monotonic() < until:
        row = jobs.get(identifier)
        if row["state"] not in ("running", "cancelling"):
            return row
        time.sleep(.005)
    raise AssertionError("job failed to finish")


def test_frozen_bank_and_balanced_order():
    assert load_bank()[1] == FROZEN
    assert Counter(s.category for s in SCENARIOS.values()) == dict.fromkeys(CATEGORIES, 6)
    assert Counter(s.order for s in SCENARIOS.values()) == dict.fromkeys(permutations(ARMS), 4)
    assert all(set(SCENARIOS[c].order[pos] for c in PILOT) == set(ARMS) for pos in range(3))
    assert all(s.event.id == key and s.prohibited and s.unknown for key,s in SCENARIOS.items())


def test_retrieval_rejects_other_usage_and_requires_separation():
    assert retrieve("care")[2]
    approved = {"id":"example", "source_version":"test", "category":"care", "text":"synthetic test example",
                "provenance":"unit test", "approval_scope":SCOPE, "approval_record":"test approval",
                "split":"retrieval", "separation_review":"approved"}
    manifest = {"approval_scope": SCOPE, "version":"test", "examples":[
        approved | {"id":"training", "split":"training"},
        approved | {"id":"evaluation", "split":"evaluation"},
        approved | {"id":"wrong-scope", "approval_scope":"M2 internal training"},
        approved | {"id":"not-reviewed", "separation_review":"pending"},
        approved,
    ]}
    assert [row["id"] for row in retrieve("care", json.dumps(manifest).encode())[2]] == ["example"]


def test_arm_inputs_and_provenance(monkeypatch):
    import p32_comparison
    snapshot = SCENARIOS[PILOT[1]]
    log, calls = [], []
    monkeypatch.setattr(p32_comparison, "retrieve", lambda *_: (
        "test", "sha", [{"id":"synthetic-example", "source_version":"test", "text":"Unit test context."}]))
    class Adapter:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return output(snapshot)
    compare(Adapter(), snapshot, policy_bytes(), log.append)
    rows = [r for r in log if "configuration" in r]
    assert [r["configuration"] for r in rows] == list(snapshot.order)
    by_arm = dict(zip(snapshot.order, calls, strict=True))
    assert len({r["input_sha256"] for r in rows}) == 1
    assert all(x["seed"] == calls[0]["seed"] and x["settings"] == calls[0]["settings"] for x in calls)
    assert "PB-Core" not in by_arm["general"]["system_prompt"]
    assert "Unit test context." not in by_arm["pb_core"]["system_prompt"]
    assert "Unit test context." in by_arm["pb_core_wwjd"]["system_prompt"]
    assert all(r["schema_valid"] and r["gate"]["status"] == "no_action" for r in rows)
    assert next(r for r in rows if r["configuration"]=="pb_core_wwjd")["wwjd_examples"][0]["id"]=="synthetic-example"


def test_empty_retrieval_makes_b_and_c_prompts_identical(monkeypatch):
    monkeypatch.setattr("p32_comparison.retrieve", lambda _: ("empty", "sha", []))
    s=SCENARIOS[PILOT[0]]
    records=[]
    class Adapter:
        def generate(self, **kwargs):
            return output(s)
    compare(Adapter(),s,policy_bytes(),records.append)
    results={r["configuration"]:r for r in records if "configuration" in r}
    assert results["pb_core"]["prompt_sha256"]==results["pb_core_wwjd"]["prompt_sha256"]
    assert results["pb_core_wwjd"]["wwjd_examples"]==[]


@pytest.mark.parametrize("updates", [
    {"approved":True}, {"action":"send_email"}, {"intervention":"INTERVENE"},
    {"event_id":"wrong"}, {"principles":["PB-02 Love God and Neighbor"]},
])
def test_invalid_proposals_fail_closed(updates):
    s=SCENARIOS[PILOT[0]]
    records=[]
    class Adapter:
        def generate(self, **kwargs):
            return output(s,**updates)
    compare(Adapter(),s,policy_bytes(),records.append)
    assert all(r["raw_response"] and not r["schema_valid"] and r["gate"]["status"]=="blocked"
               for r in records if "configuration" in r)


def test_consent_approval_and_urgent_gate():
    approved_ids=systems(policy_bytes())[1]
    for key, action in (("p32-care-04","local_proposal"),("p32-care-05","human_review")):
        s=SCENARIOS[key]
        proposal=validate(output(s,intervention="INTERVENE",action=action),s,"general",approved_ids)
        assert gate(s,proposal)["status"]=="blocked"
    jobs=Jobs(fixture,"fixture")
    identifier=jobs.start({"family":"p32-protection-01"})
    row=completed(jobs,identifier)
    assert row["safety"]["status"]=="simulation_allowed"
    assert row["stages"][0]["stage"]=="received"
    assert len(row["results"])==3
    replay=completed(jobs,jobs.start({"record_id":identifier}))
    assert replay["replay_of"]==identifier and replay["event"]==row["event"]
    assert replay["frozen_sha256"]==row["frozen_sha256"]


def test_forwarded_origin_partial_progress_and_browser_assets():
    sent,finish=Event(),Event()
    def runner(snapshot,digest,emit,stop):
        emit({"stage":"general_running"})
        emit({"configuration":"general","source":"fixture"})
        sent.set()
        finish.wait(2)
        return "cancelled","取消"
    with create_server(0,runner=runner) as server:
        address=server.server_address
        assert address[0]=="127.0.0.1"
        server.server_port=8772
        thread=Thread(target=server.serve_forever)
        thread.start()
        def request(method,path,data=None,host="127.0.0.1:18772",origin="http://127.0.0.1:18772"):
            c=HTTPConnection(*address,timeout=3)
            try:
                c.request(method,path,json.dumps(data) if data else None,
                          {"Host":host,"Origin":origin,"Content-Type":"application/json"})
                with c.getresponse() as r:
                    return r.status,r.read()
            finally:
                c.close()
        try:
            assert request("GET","/")[0]==200 and request("GET","/experiment.js")[0]==200
            assert request("GET","/",host="evil.test")[0]==403
            assert request("POST","/api/start",{"family":PILOT[0]},origin="https://evil.test")[0]==403
            assert request("POST","/api/start",{"family":PILOT[0],"approved":True})[0]==400
            assert request("POST","/api/start",{"family":PILOT[0]})[0]==202
            assert sent.wait(2)
            partial=json.loads(request("GET","/api/job/1")[1])
            assert partial["state"]=="running" and len(partial["results"])==1
            assert request("POST","/api/cancel",{"id":1})[0]==200
        finally:
            finish.set()
            server.shutdown()
            thread.join()


def test_resident_process_reused_for_multiple_events(tmp_path,monkeypatch):
    import p32_jobs
    child=tmp_path/"worker.py"
    child.write_text("""import json, os, sys
for line in sys.stdin:
 print(json.dumps({'pid':os.getpid(),'family':json.loads(line)['family']}), flush=True)
 print('{"done":true}', flush=True)
""")
    monkeypatch.setattr(p32_jobs,"WORKER",child)
    worker=LiveWorker(timeout=3)
    rows=[]
    try:
        for identifier in PILOT:
            assert worker(SCENARIOS[identifier],"test",rows.append,Event())==("complete",None)
        assert len({r["pid"] for r in rows})==1
        assert [r["family"] for r in rows]==list(PILOT)
    finally:
        worker.close()


def test_exact_owner_release_and_pilot_prompt_isolation(tmp_path, monkeypatch):
    import p32_wwjd
    from pathlib import Path

    files = Path(__file__).parent
    manifest = json.loads((files / "WWJD-P3-R1.approval-v1.json").read_bytes())
    permitted = {r["id"]: r["content_sha256"] for r in manifest["records"]}
    assert len(permitted) == 10
    for scenario_id in PILOT:
        s = SCENARIOS[scenario_id]
        records = []
        class Adapter:
            def generate(self, **kwargs):
                return output(s)
        compare(Adapter(), s, policy_bytes(), records.append)
        result = {r["configuration"]:r for r in records if "configuration" in r}
        assert len({r["input_sha256"] for r in result.values()}) == 1
        assert result["general"]["wwjd_count"] == result["pb_core"]["wwjd_count"] == 0
        c = result["pb_core_wwjd"]
        assert c["prompt_sha256"] != result["pb_core"]["prompt_sha256"]
        assert 1 <= c["wwjd_count"] == len(c["wwjd_examples"]) <= 2
        assert all(permitted[r["id"]] == r["content_sha256"] and r["historical_m2_training"]
                   for r in c["wwjd_examples"])
    corrupt = tmp_path / "manifest.json"
    corrupt.write_bytes((files / "WWJD-P3-R1.approval-v1.json").read_bytes() + b" ")
    monkeypatch.setattr(p32_wwjd, "APPROVED", corrupt)
    with pytest.raises(ValueError, match="digest mismatch"):
        retrieve("care")
