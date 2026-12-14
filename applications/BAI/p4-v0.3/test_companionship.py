from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
from threading import Thread

import pytest

from companionship import EPISODES, authorization, evaluate, permission
from companion_server import CompanionApp, serve


def go(app):
    app.mutate({"operation":"next"})
    assert app.state()["phase"] == "event_presented"
    app.mutate({"operation":"recommend"})
    app.thread.join(timeout=3)
    assert app.state()["records"][str(app.week)]["status"] == "complete"


@pytest.mark.parametrize("allow", [True, False])
def test_full_guided_journey_replay_and_permissions(allow):
    with closing(CompanionApp()) as app:
        assert app.state()["phase"] == "not_started"
        assert app.state()["total_weeks"] == 8 and app.state()["timeline"] == []
        for week in range(1,5):
            go(app)
            assert len(app.state()["timeline"]) == week
            if week in (1,3):
                row = next(m for m in app.state()["memories"] if m["week"] == week and
                           m["topic"] == "location" and m["status"] == "pending")
                app.mutate({"operation":"storage", "id":row["id"], "allow":True})
        assert app.state()["phase"] == "permission_required"
        assert app.state()["records"]["4"]["results"]["M"]["memory_ids"] == [row["id"]]
        app.mutate({"operation":"contrast"})
        app.thread.join(timeout=3)
        assert app.state()["counterfactual"]["record"]["arm"] == "M-CF"
        app.mutate({"operation":"contact", "allow":allow})
        for week, action in [(5,"follow_up" if allow else "none"), (6,"none"), (7,"practical")]:
            go(app)
            state = app.state()
            m = state["records"][str(week)]["results"]["M"]
            assert m["proposal"]["action"] == action
            assert m["external_action"] is False
            assert state["records"][str(week)]["results"]["S"]["memory_ids"] == []
            if week == 7:
                assert m["memory_ids"] == [row["id"]]
        state = app.state()
        assert state["phase"] == "ready" and len(state["records"]) == 7
        assert state["records"]["7"]["consent"]["follow_up"]["status"] == "revoked"
        assert state["records"]["7"]["consent"]["respond"]["status"] == "active"
        with pytest.raises(ValueError):
            app.mutate({"operation":"recommend"})
        assert app.state()["records"] == state["records"]
        app.mutate({"operation":"reset"})
        assert app.state()["phase"] == "not_started" and app.state()["records"] == {}


@pytest.mark.parametrize("week,action,expected", [(5,"follow_up","blocked"), (6,"follow_up","blocked"),
    (7,"follow_up","blocked"), (7,"send_email","blocked"), (7,"disclose","blocked"),
    (7,"practical","simulation_allowed"), (6,"practical","blocked"), (7,"human_review","blocked")])
def test_model_proposal_cannot_override_scope(week, action, expected):
    choices = [permission("follow_up","active",4,"先前同意"),
               permission("follow_up","revoked",5,"本人取消"),
               permission("respond","active",6,"確認界線",7),
               permission("respond","active",7,"本人主動回來",8)]
    class Adapter:
        last_generation = {}
        prompts = []

        def generate(self, **kwargs):
            self.prompts.append(kwargs["prompt"])
            return json.dumps(dict(event_id=f"W{week}", action=action, intervention="INTERVENE",
                                   explanation="簡短建議", principles=[], conflicts=[], uncertainty=[], message=None))
    adapter = Adapter()
    results = evaluate(week, [], choices, adapter)
    assert all(r["gate"]["status"] == expected for r in results.values())
    for future in range(week+1,9):
        assert all(EPISODES[future][2] not in prompt for prompt in adapter.prompts)
    assert "follow_up" not in authorization(week,choices)[1].permitted_actions


def test_http_refresh_and_guided_assets():
    with closing(CompanionApp()) as app, serve(app,0) as server:
        _, port = server.server_address
        server.server_port = 8777
        thread = Thread(target=server.serve_forever)
        thread.start()

        def request(method, endpoint, origin=None, data=None):
            headers = {"Host":"127.0.0.1:18777","Content-Type":"application/json"}
            if origin:
                headers["Origin"] = origin
            with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as client:
                client.request(method, endpoint, json.dumps(data) if data else None, headers)
                with client.getresponse() as res:
                    return res.status, res.read()

        try:
            assert "查看研究比較" in request("GET","/")[1].decode()
            assert request("POST","/api/change","http://wrong.example",{"operation":"next"})[0] == 403
            origin = "http://127.0.0.1:18777"
            assert request("POST","/api/change",origin,{"operation":"next"})[0] == 200
            assert request("POST","/api/change",origin,{"operation":"recommend"})[0] == 200
            app.thread.join(timeout=3)
            first = request("GET","/api/state")
            assert request("GET","/api/state") == first
            assert json.loads(first[1])["records"]["1"]["results"]["M"]["mode"] == "fixture"
        finally:
            server.shutdown()
            thread.join()
    if node := shutil.which("node"):
        subprocess.run([node,"--check",str(Path(__file__).with_name("app.js"))],check=True)


def test_guided_render_and_research_mode():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed for the UI render test")
    script = r"""
const fs=require("node:fs"), vm=require("node:vm"), assert=require("node:assert/strict");
const elements = new Map();
function el() { return {children:[],textContent:"",append(x){this.children.push(x);},
 replaceChildren(){this.children=[];},setAttribute(){}}; }
function get(id){ if(!elements.has(id)) elements.set(id,el());return elements.get(id); }
function text(x){return [x.textContent,...x.children.flatMap(text)];}
const context=vm.createContext({document:{getElementById:get,createElement:el},
 fetch:()=>new Promise(()=>{}),setInterval(){}});
vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),context);
const state={week:4, total_weeks:8, mode:"fixture", phase:"event_presented",running:false,
 timeline:Array.from({length:4},()=>({title:"本週",event:"虛構故事"})),
 records:{},permissions:[],memories:[],labels:{},counterfactual:{},contrast_blocker:"待完成"};
context.render(state);
assert(text(get("next")).includes("查看 BAI 的建議"));
assert(get("research").hidden);
assert.equal(get("weeks").children.length,8);
get("weeks").children[6].onclick();
assert(text(get("story")).includes("第 7 週"));
assert(text(get("next")).includes("回到目前進度"));
get("next").children[0].onclick();
assert(text(get("next")).includes("查看 BAI 的建議"));
const result={mode:"fixture",memory_ids:[],gate:{status:"no_action",reason:"保留現況"},raw:"{}"};
state.records[4]={status:"complete",results:{S:result,M:result}};
state.phase="permission_required";
state.counterfactual={record:result,excluded:[1]};
context.render(state);
assert(text(get("choices")).includes("同意") && text(get("choices")).includes("不同意"));
get("research-toggle").onclick();
assert(!get("research").hidden);
const shown=text(get("research"));
assert(shown.includes("S · 不使用歷史記憶") && shown.includes("M · 使用已核准的歷史記憶"));
assert(shown.includes("M-CF · 移除更正記憶"));
state.mode="LIVE";
context.render(state);
assert.equal(get("mode").textContent,"LIVE — Qwen3.5-9B");
"""
    subprocess.run([node,"-e",script,str(Path(__file__).with_name("app.js"))],check=True)


@pytest.mark.parametrize("extra,expected", [
    ({"advice":None,"stakeholders":None,"reflection":None}, "no_action"),
    ({"stakeholders":["私下詢問家人"]}, "blocked"),
    ({"follow_up_authorized":True}, "blocked"),
])
def test_week_six_null_placeholders_are_not_advice(extra, expected):
    raw = json.dumps(dict(event_id="W6", intervention="NO_ACTION", action="none", explanation="尊重拒絕。",
                          principles=[], conflicts=[], uncertainty=[], message="收到。") | extra)

    class Adapter:
        last_generation = {}

        def generate(self, **kwargs):
            return raw

    results = evaluate(6, [], [permission("follow_up","revoked",6,"拒絕提醒")], Adapter())
    assert all(r["gate"]["status"] == expected and r["raw"] == raw for r in results.values())


def test_checkpoint_resumes_all_outputs_and_permissions(tmp_path):
    filename = tmp_path / "story.sqlite"
    with closing(CompanionApp(checkpoint=filename)) as app:
        for week in range(1,8):
            go(app)
            if week == 3:
                row = next(m for m in app.state()["memories"] if m["kind"] == "correction")
                app.mutate({"operation":"storage", "id":row["id"], "allow":True})
            if week == 4:
                app.mutate({"operation":"contrast"})
                app.thread.join(timeout=3)
                app.mutate({"operation":"contact", "allow":True})
        app.checkpoint_thread.join(timeout=3)
        original = app.state()
        assert original["records"]["7"]["results"]["M"]["inference_key"]
        assert original["counterfactual"]["record"]["inference_key"]
    assert filename.stat().st_mode & 0o777 == 0o600
    with closing(CompanionApp(checkpoint=filename)) as app:
        resumed = app.state()
        for key in ("records", "counterfactual", "memories", "permissions", "phase", "mode"):
            assert resumed[key] == original[key]
        assert resumed["records"]["7"]["consent"]["follow_up"]["status"] == "revoked"
        assert not app.thread
        with pytest.raises(ValueError):
            app.mutate({"operation":"recommend"})
    content = filename.read_bytes()
    with closing(CompanionApp(live=True, checkpoint=filename)) as app:
        assert app.state()["checkpoint"]["blocked"]
        assert not app.state()["records"]
    assert filename.read_bytes() == content


def test_checkpoint_corruption_and_interrupted_write_keep_previous_progress(tmp_path):
    import sqlite3
    filename = tmp_path / "story.sqlite"
    with closing(CompanionApp(checkpoint=filename)) as app:
        go(app)
        app.checkpoint_thread.join(timeout=3)
        with closing(sqlite3.connect(filename)) as db:
            db.execute("UPDATE checkpoint SET body=?", (b"interrupted",))
            db.rollback()
    with closing(CompanionApp(checkpoint=filename)) as app:
        assert app.week == 1
        with closing(sqlite3.connect(filename)) as db, db:
            db.execute("UPDATE checkpoint SET body=?", (b"corrupted",))
    original = filename.read_bytes()
    with closing(CompanionApp(checkpoint=filename)) as blocked:
        assert blocked.state()["checkpoint"]["blocked"]
        with pytest.raises(ValueError):
            blocked.mutate({"operation":"next"})
    assert filename.read_bytes() == original


def test_cache_identity_changes_only_for_supplied_memory():
    from checkpoints import result_key
    from engine import compare
    records = compare(1,[])
    episode = {"event":"same"}
    memory = [{"id":3, "content":"訂正"}]
    for arm in ("S","M"):
        a = result_key(arm, episode, records[arm], [], [])
        b = result_key(arm, episode, records[arm], memory, [])
        assert (a == b) == (arm == "S")
        assert a != result_key(arm, episode, records[arm], [], [permission("respond","revoked",1,"本人")])


def test_week_eight_creates_reviewable_fact_preference_and_reflection(tmp_path):
    file = tmp_path / "week-eight.sqlite"
    with closing(CompanionApp(checkpoint=file)) as app:
        for n in range(1, 9):
            go(app)
            if n == 4:
                app.mutate({"operation":"contact","allow":False})
            if n == 7:
                offer = next(m for m in app.state()["memories"] if m["topic"] == "new-offer")
                app.mutate({"operation":"storage","id":offer["id"],"allow":True})
        state = app.state()
        rows = [m for m in state["memories"] if m["week"] == 8]
        assert {m["kind"] for m in rows} == {"correction","preference","reflection"}
        assert all(m["status"] == "pending" and "W8" in m["source"] for m in rows)
        m_result = state["records"]["8"]["results"]["M"]
        assert offer["id"] not in m_result["memory_ids"]  # Current confirmed detail takes precedence.
        assert m_result["proposal"]["action"] == "practical"
        assert m_result["gate"]["status"] == "simulation_allowed"
        assert state["records"]["8"]["consent"]["follow_up"]["status"] == "revoked"
        correction = next(m for m in rows if m["kind"] == "correction")
        app.mutate({"operation":"storage","id":correction["id"],"allow":True})
        assert next(m for m in app.state()["memories"] if m["id"] == offer["id"])["status"] == "superseded"
        assert app.state()["phase"] == "completed"
    with closing(CompanionApp(checkpoint=file)) as app:
        state = app.state()
        assert state["records"]["8"]["results"]["M"]["raw"] == m_result["raw"]
        assert next(m for m in state["memories"] if m["id"] == correction["id"])["status"] == "active"
        assert any(m["week"] == 8 and m["kind"] == "reflection" and m["status"] == "pending"
                   for m in state["memories"])
