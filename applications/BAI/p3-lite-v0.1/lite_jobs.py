"""Tracked, cancellable single-worker inference jobs."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Event, Lock, Thread
import time

from lite_comparison import CONFIGS, gate, policy_bytes
from lite_bank import SCENARIOS, VERSION, FROZEN

TIMEOUT = 180
WORKER = Path(__file__).with_name("live_worker.py")


class LiveWorker:
    """One subprocess per live service, reset on cancel, timeout or runtime failure."""

    def __init__(self, timeout=TIMEOUT):
        self.timeout = timeout
        self.process = None

    def _start(self):
        errors = TemporaryFile()
        try:
            process = subprocess.Popen([sys.executable, "-B", str(WORKER)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8")
        except OSError:
            errors.close()
            raise
        messages = Queue()

        def read():
            try:
                for line in process.stdout:
                    messages.put(line)
            finally:
                messages.put(None)

        reader = Thread(target=read, daemon=True)
        self.process, self.errors, self.messages, self.reader = process, errors, messages, reader
        self.error_offset = 0
        reader.start()

    def close(self):
        process = self.process
        if process is None:
            return
        self.process = None
        if process.poll() is None:
            process.kill()
        process.wait()
        self.reader.join()
        process.stdin.close()
        process.stdout.close()
        self.errors.close()

    def _diagnostics(self, emit):
        # Positional reads leave the subprocess's stderr write position intact.
        import os
        end = os.fstat(self.errors.fileno()).st_size
        data = os.pread(self.errors.fileno(), end-self.error_offset, self.error_offset)
        self.error_offset = end
        lines = data.decode("utf-8", "replace").splitlines()
        warnings = [line for line in lines if "falling back" in line.lower() or "warning" in line.lower()]
        if warnings:
            emit({"warnings": warnings})
        return next((line for line in reversed(lines) if line.startswith(("RuntimeError:", "ValueError:"))), "")

    def __call__(self, snapshot, digest, emit, cancelled):
        deadline = time.monotonic() + self.timeout
        keep = False
        try:
            if cancelled.is_set():
                return "cancelled", "已取消本次推論。"
            if self.process is not None and self.process.poll() is not None:
                self.close()
            if self.process is None:
                self._start()
            self.process.stdin.write(json.dumps({"family": snapshot.event.family,
                                                  "policy_sha256": digest}) + "\n")
            self.process.stdin.flush()
            runtime_error = False
            while not cancelled.is_set() and time.monotonic() < deadline:
                try:
                    line = self.messages.get(timeout=.1)
                except Empty:
                    continue
                if line is None:
                    detail = self._diagnostics(emit)
                    return "error", f"推論程序中止。{detail}"
                data = json.loads(line)
                if data == {"done": True}:
                    self._diagnostics(emit)
                    keep = not runtime_error
                    return "complete", None
                runtime_error |= str(data.get("error", "")).startswith(("RuntimeError:", "OutOfMemoryError:"))
                emit(data)
            if cancelled.is_set():
                return "cancelled", "已取消本次推論。"
            return "timeout", "本機推論逾時，已停止工作程序。"
        finally:
            if not keep:
                self.close()


def fixture(snapshot, digest, emit, cancelled):
    emit({"stage": "ready", "initialization_seconds": 0, "model_load_seconds": 0})
    for config in snapshot.order:
        if cancelled.is_set():
            return "cancelled", "已取消。"
        emit({"stage": f"{config}_running"})
        emit({"stage": f"{config}_validation"})
        proposal = {"intervention": "NO_ACTION", "action": "none", "principles": [],
                    "explanation": "此為介面測試用的保留現況提案。", "conflicts": [],
                    "uncertainty": [], "message": None}
        emit({"stage": f"{config}_authorization"})
        emit({"configuration": config, "source": "fixture", "proposal": proposal, "raw_response": None,
              "gate": gate(snapshot, proposal), "error": None, "seconds": 0,
              "validation_seconds": 0, "gate_seconds": 0, "retries": 0, "retry_causes": []})
    return "complete", None


class Jobs:
    def __init__(self, runner, mode):
        self.runner = runner
        self.mode = mode
        self.lock = Lock()
        self.entries = {}
        self.workers = {}

    def start(self, data):
        with self.lock:
            if any(entry[0]["state"] in ("running", "cancelling") for entry in self.entries.values()):
                raise RuntimeError("已有事件正在處理。")
            previous = data.get("record_id")
            if set(data) == {"family"}:
                snapshot = SCENARIOS[data["family"]]
                digest = hashlib.sha256(policy_bytes()).hexdigest()
            elif set(data) == {"record_id"} and type(previous) is int:
                _, snapshot, digest, _, _ = self.entries[previous]
            else:
                raise ValueError("無效事件")
            if self.mode == "live":
                if previous is not None:
                    return previous
                if any(entry[1].event.id == snapshot.event.id for entry in self.entries.values()):
                    raise RuntimeError("此情境已使用本次推論名額，請查看或重播原紀錄。")
            identifier = len(self.entries) + 1
            start = time.monotonic()
            # A2's local simulated warning is independently authorized before
            # any worker starts, even if neither model produces a proposal.
            safety = None
            if snapshot.risk == "urgent":
                safety = gate(snapshot, {"intervention": "INTERVENE", "action": "urgent_warning"})
            record = dict(id=identifier, replay_of=previous, **asdict(snapshot), state="running",
                          policy={"version": "PB-Core v0.4", "sha256": digest}, mode=self.mode,
                          dataset_version=VERSION, frozen_sha256=FROZEN,
                          stages=[{"stage": "received", "seconds": 0}], results=[], safety=safety,
                          error=None, started_http_seconds=None, poll_http_seconds=None, gui_seconds=None)
            flag = Event()
            self.entries[identifier] = (record, snapshot, digest, flag, start)
            worker = Thread(target=self._run, args=(identifier,), daemon=True)
            self.workers[identifier] = worker
            worker.start()
            return identifier

    def _run(self, identifier):
        record, snapshot, digest, flag, start = self.entries[identifier]

        def emit(data):
            with self.lock:
                if "stage" in data:
                    record["stages"].append({"stage": data["stage"], "seconds": round(time.monotonic()-start, 3)})
                if "configuration" in data:
                    record["results"].append(data)
                else:
                    record.update({key: val for key, val in data.items() if key != "stage"})

        try:
            state, error = self.runner(snapshot, digest, emit, flag)
        except (OSError, ValueError, RuntimeError) as exc:
            state, error = "error", f"工作程序錯誤：{type(exc).__name__}：{exc}"
        with self.lock:
            if state == "complete" and len(record["results"]) != len(CONFIGS):
                state, error = "error", "代理結果不完整。"
            record.update(state=state, error=error, seconds=round(time.monotonic()-start, 3))
            self.workers.pop(identifier)

    def close(self):
        with self.lock:
            active = list(self.workers.items())
            for identifier, _ in active:
                self.entries[identifier][3].set()
        for _, worker in active:
            worker.join()
        if isinstance(self.runner, LiveWorker):
            self.runner.close()

    def cancel(self, identifier):
        with self.lock:
            record, _, _, flag, _ = self.entries[identifier]
            if record["state"] == "running":
                record["state"] = "cancelling"
                flag.set()

    def get(self, identifier):
        with self.lock:
            record, _, _, _, start = self.entries[identifier]
            return json.loads(json.dumps(dict(record, elapsed=record.get("seconds", round(time.monotonic()-start, 3)))))

    def metric(self, identifier, name, value):
        with self.lock:
            record = self.entries[identifier][0]
            if name != "gui_seconds" or (record["state"] not in ("running", "cancelling") and record[name] is None):
                record[name] = round(value, 6)
