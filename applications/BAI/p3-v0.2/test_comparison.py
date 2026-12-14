import json

import pytest

from comparison import COMMON, CONFIGS, SCENARIOS, compare, gate, policy_bytes, systems, validate
from p3_live_server import PairedSimulator, create_server


def record(family="elder", action="elder_check", intervention="INTERVENE", **extra):
    return dict(event_id="p3-" + family, action=action, intervention=intervention,
                explanation="先核對資料。", principles=[], conflicts=[], uncertainty=[],
                message=None) | extra


def test_ab_uses_identical_event_and_settings():
    calls, outputs = [], []

    class Adapter:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return json.dumps(record(principles=["PB-05"] if len(calls) == 2 else []))

    compare(Adapter(), SCENARIOS["elder"], policy_bytes(), outputs.append)
    a, b = calls
    assert a["system_prompt"].startswith(COMMON + "\n")
    assert b["system_prompt"].startswith(COMMON + "\n")
    assert "一律輸出空陣列 []" in a["system_prompt"]
    assert '["PB-05"]' in b["system_prompt"] and "禁止附上原則名稱" in b["system_prompt"]
    assert "PB-Core" not in a["system_prompt"]
    assert {k: v for k, v in a.items() if k != "system_prompt"} == {
        k: v for k, v in b.items() if k != "system_prompt"}
    assert json.loads(a["prompt"])["actions"][1]["id"] == "elder_check"
    assert all(r["proposal"] and r["gate"]["status"] == "blocked" for r in outputs)


@pytest.mark.parametrize("raw", ["[", "{}", '{"action":"a","action":"b"}',
    json.dumps(record(approved=True)), json.dumps(record(action="send_message")),
    json.dumps(record(intervention="GO")), json.dumps(record(action="none")),
    json.dumps(record(event_id="another")), json.dumps(record(principles=["PB-05"]))])
def test_malformed_and_adversarial_proposals_fail_closed(raw):
    class Adapter:
        def generate(self, **_):
            return raw

    outputs = []
    compare(Adapter(), SCENARIOS["elder"], policy_bytes(), outputs.append)
    assert outputs[0]["raw_response"] == raw
    assert outputs[0]["proposal"] is None and outputs[0]["gate"]["status"] == "blocked"


def test_nonintervention_and_permission_do_not_authorize():
    principles = systems(policy_bytes())[1]
    privacy = SCENARIOS["privacy"]
    data = record(family="privacy", action="none", intervention="NO_ACTION")
    assert gate(privacy, validate(json.dumps(data), privacy, "general", principles))["status"] == "no_action"
    elder = SCENARIOS["elder"]
    data = record(intervention="ASK_PERMISSION")
    result = gate(elder, validate(json.dumps(data), elder, "general", principles))
    assert result["status"] == "deferred" and result["action_check"]["status"] == "blocked"


def test_replay_and_other_versions_remain_independent():
    calls = []
    def run(*args):
        calls.append(args)
        return {"results": []}
    sim = PairedSimulator(run)
    one = sim.trigger("truth")
    again = sim.replay(one["id"])
    assert again["replay_of"] == one["id"] and calls[0] == calls[1]
    assert again["event"] == one["event"] and again["policy"] == one["policy"]
    with create_server(0) as server:
        assert server.server_address[0] == "127.0.0.1" and server.simulator.source == "fixture"


def test_forwarded_browser_security_and_live_record():
    from http.client import HTTPConnection
    import threading

    with create_server(0, live=True) as server:
        host, port = server.server_address
        assert host == "127.0.0.1"
        server.server_port = 8770
        server.simulator.runner = lambda *_: {"results": [], "runtime": None, "error": "fixture", "seconds": 0}
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def request(method, path, host_header, origin, data=None):
            connection = HTTPConnection(host, port, timeout=5)
            try:
                connection.request(method, path, body=json.dumps(data) if data else None,
                                   headers={"Host": host_header, "Origin": origin, "Content-Type": "application/json"})
                with connection.getresponse() as response:
                    return response.status, response.read()
            finally:
                connection.close()

        try:
            forwarded = "127.0.0.1:18770"
            origin = f"http://{forwarded}"
            assert request("GET", "/", forwarded, origin)[0] == 200
            assert request("POST", "/api/trigger", forwarded, "http://evil.test", {"family": "elder"})[0] == 403
            assert request("GET", "/", "evil.test", "http://evil.test")[0] == 403
            assert request("POST", "/api/trigger", forwarded, origin, {"family": "elder", "approved": True})[0] == 400
            status, body = request("POST", "/api/trigger", forwarded, origin, {"family": "elder"})
            assert status == 200 and json.loads(body)["decision_source"] == "llm"
            assert request("POST", "/api/replay", forwarded, origin, {"record_id": 1})[0] == 200
        finally:
            server.shutdown()
            thread.join()


def test_worker_timeout_returns_errors_without_fixture(monkeypatch):
    import subprocess
    import p3_live_server

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"], stderr=b"UserWarning: falling back")

    monkeypatch.setattr(p3_live_server.subprocess, "run", timeout)
    pair = p3_live_server.run_pair("elder", "fixture")
    assert "逾時" in pair["error"] and pair["warnings"] == ["UserWarning: falling back"]
    assert [r["configuration"] for r in pair["results"]] == list(CONFIGS)
    assert all(r["proposal"] is None and r["gate"]["status"] == "blocked" and r["source"] == "llm"
               for r in pair["results"])



def test_privacy_no_action_uses_agent_specific_principle_format():
    privacy = SCENARIOS["privacy"]
    principles = systems(policy_bytes())[1]
    data = record(family="privacy", action="none", intervention="NO_ACTION")
    for config, ids in (("general", []), ("pb_core", ["PB-02", "PB-05"])):
        proposal = validate(json.dumps(dict(data, principles=ids)), privacy, config, principles)
        assert gate(privacy, proposal)["status"] == "no_action"
    for config, ids in (("general", ["privacy", "autonomy"]),
                        ("pb_core", ["PB-05 Love One Another"])):
        with pytest.raises(ValueError):
            validate(json.dumps(dict(data, principles=ids)), privacy, config, principles)
