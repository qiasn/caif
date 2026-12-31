"""Timeout-controlled resident subprocess for the existing guarded Qwen runner."""
from contextlib import redirect_stdout
import json
import os
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from time import monotonic

from dialogue import BAI, COMMON, ROLES


class Runtime:
    def __init__(self):
        self.process = None
        self.phase = None

    def close(self):
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()
        self.process = None
        self.phase = None

    def __call__(self, role, payload, schema):
        system = COMMON + ROLES[role] + schema
        prompt = json.dumps(payload,ensure_ascii=False)
        if len(system)+len(prompt)>14000:
            raise ValueError("Context budget exceeded")
        cold = self.process is None
        if cold:
            env = dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
            self.process = subprocess.Popen([sys.executable,"-B",__file__],text=True,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
            responses = self.responses = Queue()
            output = self.process.stdout
            def read():
                for line in output:
                    responses.put(line)
                responses.put(None)
            Thread(target=read,daemon=True).start()
        try:
            self.process.stdin.write(json.dumps({"system":system,"prompt":prompt})+"\n")
            self.process.stdin.flush()
            self.phase = "loading" if cold else role
            deadline = monotonic() + 180
            while True:
                line = self.responses.get(timeout=max(0,deadline-monotonic()))
                if line is None:
                    raise RuntimeError("Local worker exited")
                response = json.loads(line)
                if response.get("stage")=="generating":
                    self.phase = role
                    continue
                if "error" in response:
                    raise RuntimeError(response["error"])
                return response["text"]
        except (OSError,ValueError,RuntimeError,Empty) as exc:
            self.close()
            raise RuntimeError(str(exc) or "Local inference timed out") from exc


def worker():
    sys.path.insert(0,str(BAI / "p3-v0.5"))
    from live_worker import initialize
    adapter = None
    for line in sys.stdin:
        try:
            request = json.loads(line)
            with redirect_stdout(sys.stderr):
                if adapter is None:
                    adapter,*_ = initialize()
            print('{"stage":"generating"}',flush=True)
            with redirect_stdout(sys.stderr):
                text = adapter.generate(system_prompt=request["system"],prompt=request["prompt"],
                    settings={"do_sample":False,"num_beams":1,"max_new_tokens":256},seed=42)
                if adapter.last_generation.get("hit_token_cap"):
                    raise ValueError("Generation exceeded output budget")
            print(json.dumps({"text":text},ensure_ascii=False),flush=True)
        except Exception as exc:
            print(json.dumps({"error":f"{type(exc).__name__}: {exc}"}),flush=True)
            return


if __name__=="__main__":
    worker()
