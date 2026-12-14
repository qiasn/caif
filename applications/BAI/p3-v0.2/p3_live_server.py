"""Local P3.1 paired simulator. Live inference is explicitly enabled."""
import argparse
from dataclasses import asdict
from http.server import HTTPServer
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from comparison import CONFIGS, HERE, SCENARIOS, policy_bytes
from p3_server import ASSETS, Handler as BaseHandler
from simulator import FixtureEngine, Simulator

TIMEOUT = 180


def run_pair(family, policy_hash):
    start = time.monotonic()
    try:
        result = subprocess.run([sys.executable, "-B", str(HERE / "live_worker.py"), family, policy_hash],
                                capture_output=True, timeout=TIMEOUT)
        stdout, stderr = result.stdout, result.stderr
        error = None if result.returncode == 0 else f"推論程序結束，代碼 {result.returncode}"
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b"", exc.stderr or b""
        error = "推論逾時，已停止工作程序。"
    runtime = None
    proposals = {}
    for line in stdout.decode("utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if "runtime" in row:
            runtime = row["runtime"]
        elif row.get("configuration") in CONFIGS:
            proposals[row["configuration"]] = row
    diagnostics = stderr.decode("utf-8", errors="replace").splitlines()
    warnings = [line for line in diagnostics if "falling back" in line.lower() or "warning" in line.lower()]
    failure = [line for line in diagnostics if line.startswith(("RuntimeError:", "AssertionError:", "Exception:"))]
    if len(proposals) != len(CONFIGS) or runtime is None:
        error = error or "推論紀錄不完整。"
    if error and failure:
        error += " " + failure[-1]
    for name in CONFIGS:
        if name not in proposals:
            proposals[name] = {"configuration": name, "source": "llm", "raw_response": None,
                "proposal": None, "error": error, "gate": {"status": "blocked", "reason": "未取得可驗證提案。"}}
    return {"runtime": runtime, "results": [proposals[name] for name in CONFIGS],
            "error": error, "warnings": warnings, "seconds": round(time.monotonic() - start, 3)}


class PairedSimulator:
    source = "llm"

    def __init__(self, runner=run_pair):
        self.log = []
        self.inputs = []
        self.runner = runner

    def trigger(self, family):
        snapshot = SCENARIOS[family]
        policy_hash = hashlib.sha256(policy_bytes()).hexdigest()
        return self._dispatch(snapshot, policy_hash)

    def _dispatch(self, snapshot, policy_hash, replay_of=None):
        result = self.runner(snapshot.event.family, policy_hash)
        record = dict(id=len(self.log) + 1, replay_of=replay_of, decision_source=self.source,
                      **asdict(snapshot), policy={"version": "PB-Core v0.4", "sha256": policy_hash}, **result)
        self.inputs.append((snapshot, policy_hash))
        self.log.append(record)
        return record

    def replay(self, record_id):
        if type(record_id) is not int or not 1 <= record_id <= len(self.inputs):
            raise ValueError("找不到指定的紀錄。")
        return self._dispatch(*self.inputs[record_id - 1], replay_of=record_id)


class Handler(BaseHandler):
    def do_GET(self):
        if not self.permitted():
            return
        if self.path == "/api/state":
            simulator = self.server.simulator
            self.json(200, {"source": simulator.source, "model_inference": simulator.source == "llm",
                "families": [{"id": key, "title": sc.event.title} for key, sc in SCENARIOS.items()],
                "log": simulator.log})
        elif self.path in ASSETS:
            name, media = ASSETS[self.path]
            self.reply(200, (HERE / name).read_bytes(), media)
        else:
            self.json(404, {"error": "找不到頁面。"})


def create_server(port=8770, live=False):
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.simulator = PairedSimulator() if live else Simulator(FixtureEngine(), "fixture")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    with create_server(args.port, args.live) as server:
        print(f"P3.1 http://127.0.0.1:{server.server_port}/ · {server.simulator.source}", flush=True)
        server.serve_forever()
