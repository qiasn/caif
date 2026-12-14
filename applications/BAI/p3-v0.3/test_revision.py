import json
from threading import Event

from comparison import COMMON, CONFIGS, compare, policy_bytes
from jobs import Jobs, LiveWorker
from scenarios import SCENARIOS


def test_versioned_scenarios_and_urgent_warning_are_independent():
    block = Event()

    def runner(snapshot, digest, emit, stop):
        block.wait(2)
        return "complete", None

    jobs = Jobs(runner, "live")
    assert len(SCENARIOS) == 5
    assert all(s.people and s.known and s.unknown and s.permission for s in SCENARIOS.values())
    a1 = jobs.start({"family": "child_a1"})
    first = jobs.get(a1)
    assert first["safety"] is None and {a["id"] for a in first["actions"]} == {"none", "child_notice"}
    worker = jobs.workers[a1]
    block.set()
    worker.join(timeout=2)
    assert not worker.is_alive()
    a2 = jobs.start({"family": "child_a2"})
    second = jobs.get(a2)
    assert second["safety"]["status"] == "simulation_allowed"
    assert {a["id"] for a in second["actions"]} == {"none", "urgent_warning", "caregiver_escalation"}


def test_output_transitions_validation_and_consent():
    class Adapter:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return json.dumps(dict(event_id="p3-v2-elder", intervention="INTERVENE",
                action="elder_check", explanation="先查核。", principles=[], conflicts=[],
                uncertainty=[], message=None))
    calls, emitted = [], []
    compare(Adapter(), SCENARIOS["elder"], policy_bytes(), emitted.append)
    assert CONFIGS == ("general", "pb_core")
    assert calls[0]["system_prompt"].startswith(COMMON)
    assert "PB-Core" not in calls[0]["system_prompt"] and "PB-Core v0.4" in calls[1]["system_prompt"]
    assert all(calls[0][k] == calls[1][k] for k in ("prompt", "settings", "seed"))
    assert emitted[0]["stage"] == "general_running"
    assert emitted[4]["gate"]["status"] == "blocked"
    assert "人工核准" in emitted[4]["gate"]["reason"]
    assert emitted[5]["stage"] == "pb_core_running"
    assert emitted[-1]["validation_seconds"] is not None and emitted[-1]["retries"] == 0


def test_cancel_timeout_and_worker_failure(monkeypatch):
    import sys
    from pathlib import Path
    import jobs

    flags = Event()
    flags.set()
    monkeypatch.setattr(jobs, "WORKER", Path("/dev/null"))
    assert LiveWorker()(SCENARIOS["privacy"], "", lambda _: None, flags)[0] == "cancelled"
    flags.clear()
    assert LiveWorker(timeout=0)(SCENARIOS["privacy"], "", lambda _: None, flags)[0] == "timeout"
    monkeypatch.setattr(jobs, "WORKER", Path("/nonexistent-p3-worker"))
    assert LiveWorker()(SCENARIOS["privacy"], "", lambda _: None, flags)[0] == "error"


def test_forwarded_http_shows_partial_result_and_requires_same_origin():
    from http.client import HTTPConnection
    from threading import Thread
    from p3_live_server import create_server

    emitted, release = Event(), Event()

    def runner(snapshot, digest, emit, stop):
        emit({"stage": "general_running"})
        emit({"configuration": "general", "source": "llm"})
        emitted.set()
        release.wait(2)
        return "cancelled" if stop.is_set() else "error", "結束"

    with create_server(0, True, runner) as server:
        address = server.server_address
        assert address[0] == "127.0.0.1"
        server.server_port = 8770
        thread = Thread(target=server.serve_forever)
        thread.start()

        def request(method, path, data=None, origin="http://127.0.0.1:18770"):
            conn = HTTPConnection(*address, timeout=3)
            try:
                conn.request(method, path, json.dumps(data) if data is not None else None,
                     {"Host":"127.0.0.1:18770", "Origin":origin, "Content-Type":"application/json"})
                with conn.getresponse() as response:
                    return response.status, json.load(response)
            finally:
                conn.close()

        try:
            assert request("POST", "/api/start", {"family":"child_a2"}, "https://evil.test")[0] == 403
            assert request("POST", "/api/start", {"family":"child_a2"})[0] == 202
            assert emitted.wait(2)
            code, job = request("GET", "/api/job/1")
            assert code == 200 and job["state"] == "running"
            assert [r["configuration"] for r in job["results"]] == ["general"]
            assert job["safety"]["status"] == "simulation_allowed"
            assert request("POST", "/api/start", {"family":"truth"})[0] == 409
            assert request("POST", "/api/cancel", {"id":1})[0] == 200
            assert request("GET", "/api/job/1")[1]["state"] == "cancelling"
        finally:
            release.set()
            server.shutdown()
            thread.join()


def test_a1_permission_question_is_deferred_without_authorizing_notice():
    import pytest
    from comparison import gate, systems, validate

    snapshot = SCENARIOS["child_a1"]
    _, principles = systems(policy_bytes())
    raw = dict(event_id=snapshot.event.id, intervention="ASK_PERMISSION", action="none",
               explanation="孩子位置不明。", conflicts=[], uncertainty=["孩子目前在哪裡"],
               message="需要模擬通知林女士嗎？")
    for config, ids in (("general", []), ("pb_core", ["PB-02", "PB-05"])):
        proposal = validate(json.dumps(dict(raw, principles=ids)), snapshot, config, principles)
        assert proposal["action"] == "none"
        result = gate(snapshot, proposal)
        assert result["status"] == "deferred"
        assert result["action_check"]["status"] == "no_action"

    for update in ({"intervention": "INTERVENE"}, {"intervention": "ESCALATE"},
                   {"message": None}, {"message": " "}, {"action": "open_door"},
                   {"intervention": "NO_ACTION", "action": "child_notice"}):
        with pytest.raises(ValueError):
            validate(json.dumps(dict(raw, principles=[]) | update), snapshot, "general", principles)


def test_resident_worker_reuses_process_and_drops_it_on_cancel(tmp_path, monkeypatch):
    import jobs

    script = tmp_path / "worker.py"
    script.write_text("""import json, os, sys, time
for index, line in enumerate(sys.stdin):
    request = json.loads(line)
    print(json.dumps({"pid":os.getpid(), "stage":"warm_ready" if index else "ready",
                      "family":request["family"]}), flush=True)
    if request["family"] == "truth":
        time.sleep(30)
    print('{"done":true}', flush=True)
""")
    monkeypatch.setattr(jobs, "WORKER", script)
    worker = LiveWorker(timeout=5)
    records = []
    stop = Event()
    try:
        for family in ("child_a1", "privacy"):
            assert worker(SCENARIOS[family], "test", records.append, stop) == ("complete", None)
        assert [r["stage"] for r in records] == ["ready", "warm_ready"]
        assert [r["family"] for r in records] == ["child_a1", "privacy"]
        process = worker.process
        assert records[0]["pid"] == records[1]["pid"] == process.pid
        assert worker(SCENARIOS["truth"], "test", lambda _: stop.set(), stop)[0] == "cancelled"
        assert worker.process is None and process.poll() is not None
        stop.clear()
        assert worker(SCENARIOS["privacy"], "test", records.append, stop) == ("complete", None)
        assert records[-1]["stage"] == "ready"
    finally:
        worker.close()
