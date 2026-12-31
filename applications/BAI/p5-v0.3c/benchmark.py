"""Read one saved post and measure the unchanged review path with timed Qwen."""
import argparse
import json
import sqlite3
from time import monotonic

from pilot_c import run
from review_flow import VERIFIER, core_policy
from resident import Resident


def saved_post():
    with sqlite3.connect("file:/mnt/ai-models/bai-evaluation/p5-review-v4/audit.sqlite?mode=ro",uri=True) as db:
        for body, in db.execute("SELECT body FROM audit ORDER BY seq"):
            item=json.loads(body)
            source=item["payload"].get("source",{})
            if source.get("id","").startswith("bc192a6d") and source.get("content"):
                return {key:source[key] for key in ("id","title","content")}
    raise ValueError("Saved Post 5 is unavailable.")


def measure(runtime,post,label,knowledge=None):
    stages=[]
    start=monotonic()
    first=len(runtime.calls)
    def progress(stage):
        stages.append((stage,monotonic()))
    result=run(runtime,post,progress=progress,knowledge=knowledge)
    end=monotonic()
    report={"label":label,"status":result["status"],"reason":result["reason"],"seconds":end-start,
            "source_sha256":result["source_sha256"],"initialization":runtime.initialization,
            "stages":[{"stage":stage,"seconds":(stages[i+1][1] if i+1<len(stages) else end)-at}
                      for i,(stage,at) in enumerate(stages)],"calls":runtime.calls[first:]}
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("baseline","resident"))
    args=parser.parse_args()
    post=saved_post()
    runtime=Resident()
    try:
        if args.mode=="baseline":
            measure(runtime,post,"cold per-request worker")
        else:
            started=monotonic()
            knowledge=core_policy()
            assert VERIFIER.verify("John 3:16")[0]["status"]=="verified"
            print(json.dumps({"knowledge_seconds":monotonic()-started}),flush=True)
            runtime.warmup()
            print(json.dumps({"warmup":runtime.initialization}),flush=True)
            measure(runtime,post,"warm first reply",knowledge)
            measure(runtime,post,"warm repeated reply",knowledge)
    finally:
        runtime.close()
