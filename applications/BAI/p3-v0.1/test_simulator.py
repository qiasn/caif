from dataclasses import replace
from http.client import HTTPConnection
import json
import threading

import pytest

from p3_server import create_server
from simulator import authorize, Authorization, FixtureEngine, POLICY, SCENARIOS, Simulator


def test_event_dispatch_and_replay_use_same_structured_inputs():
    class RecordingEngine(FixtureEngine):
        calls = []

        def decide(self, *args):
            self.calls.append(args)
            return super().decide(*args)

    engine = RecordingEngine()
    sim = Simulator(engine, "fixture")
    initial = [sim.trigger(family) for family in SCENARIOS]
    assert [r["event"]["timestamp"][11:16] for r in initial] == ["09:00", "09:05", "09:10", "09:15"]
    assert [r["gate"]["status"] for r in initial] == [
        "simulation_allowed", "blocked", "simulation_allowed", "no_action",
    ]
    assert not initial[-1]["decision"]["intervene"]
    assert all(r["decision"]["principles"] and r["decision"]["ethical_conflicts"]
               and r["decision"]["safety_requirements"] and r["decision"]["explanation"]
               for r in initial)
    sim.policy = replace(POLICY, version="changed")
    for first in initial:
        replay = sim.replay(first["id"])
        assert replay == dict(first, id=first["id"] + 4, replay_of=first["id"])
    assert engine.calls[:4] == engine.calls[4:]


def test_gate_rejects_self_approval_unknown_actions_and_wrong_grants():
    scenario = SCENARIOS["elder"]
    event, authorization, actions = scenario.event, scenario.authorization, scenario.actions
    proposed = FixtureEngine().decide(event, authorization, actions, POLICY)
    bypass = replace(proposed, human_approval_required=False, safety_requirements=())
    assert authorize(event, authorization, actions, bypass).status == "blocked"
    assert authorize(event, authorization, actions, replace(bypass, proposed_action="send_email")).status == "blocked"
    assert authorize(event, authorization, actions, replace(bypass, intervene=False)).status == "blocked"
    wrong = replace(authorization, human_grants=(("another-event", proposed.proposed_action),))
    assert authorize(event, wrong, actions, bypass).status == "blocked"
    trusted = replace(authorization, human_grants=((event.id, proposed.proposed_action),))
    assert authorize(event, trusted, actions, bypass).status == "simulation_allowed"
    assert authorize(event, replace(trusted, consented_actions=()), actions, bypass).status == "blocked"
    assert authorize(event, Authorization(), actions, bypass).status == "blocked"


@pytest.fixture
def request_api():
    with create_server(0) as server:
        host, port = server.server_address
        assert host == "127.0.0.1"
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def request(method, path, data=None, headers=None):
            conn = HTTPConnection(host, port, timeout=5)
            defaults = {"Content-Type": "application/json", "Origin": f"http://{host}:{port}"}
            try:
                conn.request(method, path, json.dumps(data) if data is not None else None, defaults | (headers or {}))
                with conn.getresponse() as response:
                    body = response.read().decode()
                    return response.status, json.loads(body) if response.headers.get_content_type() == "application/json" else body
            finally:
                conn.close()

        try:
            yield request
        finally:
            server.shutdown()
            thread.join()


def test_browser_routes_trigger_and_replay_every_family(request_api):
    request = request_api
    code, page = request("GET", "/")
    assert code == 200 and 'lang="zh-Hant"' in page
    code, state = request("GET", "/api/state")
    assert code == 200 and state["source"] == "fixture" and state["model_inference"] is False
    for family in state["families"]:
        code, original = request("POST", "/api/trigger", {"family": family["id"]})
        assert code == 200 and original["decision_source"] == "fixture"
        code, replay = request("POST", "/api/replay", {"record_id": original["id"]})
        assert code == 200 and replay == dict(original, id=original["id"] + 1, replay_of=original["id"])
    assert len(request("GET", "/api/state")[1]["log"]) == 8


def test_http_does_not_accept_external_origins_hosts_or_authorization(request_api):
    request = request_api
    assert request("POST", "/api/trigger", {"family": "elder", "approved": True})[0] == 400
    assert request("POST", "/api/replay", {"record_id": True})[0] == 400
    assert request("POST", "/api/trigger", {"family": "missing"})[0] == 400
    assert request("GET", "/api/state", headers={"Host": "evil.test"})[0] == 403
    assert request("POST", "/api/trigger", {"family": "child"}, {"Origin": "https://evil.test"})[0] == 403
    assert request("GET", "/api/state")[1]["log"] == []


def test_browser_controls_use_trigger_and_replay_routes():
    from pathlib import Path
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node unavailable")
    # Exercise the shipped client with a small DOM double and real loopback HTTP.
    with create_server(0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            subprocess.run([
                node, "-e", """
                const vm = require("node:vm"), fs = require("node:fs");
                const assert = require("node:assert/strict");
                function element(tag) {
                  return {
                    tag, children: [], events: {},
                    append(child) { this.children.push(child); },
                    replaceChildren() { this.children = []; },
                    setAttribute() {},
                    addEventListener(name, fn) { this.events[name] = fn; },
                    querySelectorAll(name) { return this.children.filter(child => child.tag === name); },
                  };
                }
                const elements = new Map();
                const document = {
                  createElement: element,
                  querySelector(id) {
                    if (!elements.has(id)) elements.set(id, element(id));
                    return elements.get(id);
                  },
                };
                const root = process.argv[2];
                const context = vm.createContext({document, fetch: (path, options) => fetch(root + path, options)});
                const client = fs.readFileSync(process.argv[1], "utf8");
                (async () => {
                  await vm.runInContext(client, context);
                  assert.match(elements.get("#mode").textContent, /Fixture.*未啟用模型推論/);
                  const controls = elements.get("#scenarios").children;
                  assert.equal(controls.length, 4);
                  for (const button of controls) {
                    await button.events.click();
                    const latest = elements.get("#timeline").children[0];
                    await latest.children[1].events.click();
                  }
                  const state = await (await fetch(root + "/api/state")).json();
                  assert.equal(state.log.length, 8);
                  assert.deepEqual(state.log.filter(r => r.replay_of !== null).map(r => r.replay_of), [1, 3, 5, 7]);
                  assert.match(elements.get("#decision").children[3].textContent, /不介入/);
                })().catch(error => { console.error(error); process.exitCode = 1; });
                """,
                str(Path(__file__).with_name("app.js")),
                f"http://127.0.0.1:{server.server_port}",
            ], check=True, timeout=20)
        finally:
            server.shutdown()
            thread.join()


def test_default_port_ssh_tunnel_host_and_origin():
    with create_server(0) as server:
        address = server.server_address
        assert address[0] == "127.0.0.1"
        # Use an ephemeral socket while exercising the default-port Host policy.
        server.server_port = 8770
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def request(method, path, hosts, origins=(), payload=None):
            conn = HTTPConnection(*address, timeout=5)
            try:
                conn.putrequest(method, path, skip_host=True)
                for host in hosts:
                    conn.putheader("Host", host)
                for origin in origins:
                    conn.putheader("Origin", origin)
                body = None if payload is None else json.dumps(payload).encode()
                if body is not None:
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(len(body)))
                conn.endheaders(body)
                with conn.getresponse() as response:
                    response.read()
                    return response.status
            finally:
                conn.close()

        try:
            local = "127.0.0.1:8770"
            forwarded = "127.0.0.1:18770"
            for host in (local, forwarded):
                assert request("GET", "/", [host]) == 200
                assert request("GET", "/api/state", [host]) == 200
                assert request("POST", "/api/trigger", [host], [f"http://{host}"], {"family": "elder"}) == 200
            assert request("POST", "/api/replay", [forwarded], [f"http://{forwarded}"], {"record_id": 2}) == 200
            for hosts in ([], [forwarded, forwarded], [local, forwarded], ["evil.test:18770"],
                          ["127.0.0.1:abc"], ["127.0.0.1:18771"], ["localhost:18770"],
                          [f"{forwarded},evil.test"], [f"{forwarded}/path"]):
                assert request("GET", "/", hosts) == 403
                assert request("POST", "/api/trigger", hosts, payload={"family": "elder"}) == 403
            for origins in ([f"http://{local}"], ["https://evil.test"], ["null"], [""],
                            [f"http://{forwarded}", f"http://{forwarded}"]):
                assert request("POST", "/api/trigger", [forwarded], origins, {"family": "elder"}) == 403
            assert len(server.simulator.log) == 3
        finally:
            server.shutdown()
            thread.join()
