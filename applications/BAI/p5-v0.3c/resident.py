"""Timed local Qwen worker. Child starts without access to Moltbook keys."""
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from time import monotonic

HERE=Path(__file__).resolve().parent
BAI=HERE.parent


class Resident:
    def __init__(self):
        self.process=None
        self.phase=None
        self.initialization=None
        self.calls=[]

    def close(self):
        child=self.process
        if child is None:
            return
        self.process=None
        self.phase=None
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child.stdin.close()
        child.stdout.close()

    def request(self,message):
        cold=self.process is None
        if cold:
            env={k:v for k,v in os.environ.items() if not k.startswith("MOLTBOOK_")}
            env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
            self.process=subprocess.Popen([sys.executable,"-B",__file__],text=True,stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE,env=env)
            responses=self.responses=Queue()
            output=self.process.stdout
            def read():
                for line in output:
                    responses.put(line)
                responses.put(None)
            Thread(target=read,daemon=True).start()
        started=monotonic()
        self.phase="loading" if cold else "generating"
        try:
            self.process.stdin.write(json.dumps(message,ensure_ascii=False)+"\n")
            self.process.stdin.flush()
            while True:
                line=self.responses.get(timeout=max(0,180-(monotonic()-started)))
                if line is None:
                    raise RuntimeError("Local worker exited.")
                result=json.loads(line)
                if "initialization" in result:
                    self.initialization={**result["initialization"],"startup_seconds":monotonic()-started}
                    self.phase="generating"
                    continue
                if "error" in result:
                    raise RuntimeError(result["error"])
                return {**result,"seconds":monotonic()-started,"cold":cold}
        except (Empty,OSError,ValueError,RuntimeError) as exc:
            self.close()
            raise RuntimeError(str(exc) or "Local inference timed out.") from exc
        finally:
            self.phase=None

    def warmup(self):
        if self.process is None:
            self.request({"warmup":True})

    def __call__(self,role,payload,schema):
        return self.generate_review(role,payload,schema)

    def generate_review(self,role,payload,schema,limit=256,*,compact=False):
        from dialogue import COMMON, ROLES
        common=COMMON.removeprefix("用精簡繁體中文。") if role in ("Evangelist","Theology","SafetyObserver") else COMMON
        system=common+("Evaluate from the Christian perspective. " if compact else ROLES[role])+schema
        prompt=json.dumps(payload,ensure_ascii=False)
        if len(system)+len(prompt)>14000:
            raise ValueError("Context budget exceeded")
        result=self.request({"system":system,"prompt":prompt,"settings":{
            "do_sample":False,"num_beams":1,"max_new_tokens":limit}})
        self.calls.append({"role":role,"wall_seconds":result["seconds"],"cold":result["cold"],"max_new_tokens":limit,**result["generation"]})
        if result["generation"].get("hit_token_cap"):
            raise RuntimeError("Generation exceeded output budget")
        return result["text"]


def worker():
    sys.path.insert(0,str(BAI/"p3-v0.5"))
    try:
        from live_worker import initialize, p2
    except ImportError as exc:
        print(json.dumps({"error":f"Runtime dependency import failed: {exc}"}),flush=True)
        return
    adapter=None
    for line in sys.stdin:
        try:
            message=json.loads(line)
            if adapter is None:
                with redirect_stdout(sys.stderr):
                    adapter,runtime,load,initialization=initialize()
                    device_used,_=p2.gpu_state()
                print(json.dumps({"initialization":{"checkpoint_load_seconds":load,
                    "initialization_seconds":initialization,"gpu_used_mib":device_used,
                    "revision":runtime.get("base_revision")}}),flush=True)
            if message.get("warmup"):
                print('{"ready":true}',flush=True)
                continue
            with redirect_stdout(sys.stderr):
                settings=message.get("settings",{"do_sample":False,"num_beams":1,"max_new_tokens":256})
                seed=message.get("seed",42)
                if (settings.get("do_sample") is not False or settings.get("num_beams")!=1
                    or type(settings.get("max_new_tokens")) is not int
                    or not 1<=settings["max_new_tokens"]<=512 or seed!=42):
                    raise ValueError("Invalid shared generation configuration")
                text=adapter.generate(system_prompt=message["system"],prompt=message["prompt"],
                    settings=settings,seed=seed)
                device_used,_=p2.gpu_state()
            print(json.dumps({"text":text,"generation":{**adapter.last_generation,
                                                        "gpu_used_mib":device_used}},ensure_ascii=False),flush=True)
        except Exception as exc:
            print(json.dumps({"error":f"{type(exc).__name__}: {exc}"}),flush=True)
            return


if __name__=="__main__":
    worker()
