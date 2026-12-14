"""One resident model for the complete P4.2 story."""
import json
import sys

from companionship import evaluate
from engine import compare
from live_worker import initialize

adapter = None
for line in sys.stdin:
    request = json.loads(line)
    if adapter is None:
        adapter, _, load_seconds, initialization_seconds = initialize()
        print(json.dumps({"timings":{"model_load_seconds":load_seconds,
                                     "initialization_seconds":initialization_seconds}}), flush=True)
    week = request["week"]
    progress = lambda arm: print(json.dumps({"arm": arm}), flush=True)
    if week <= 4:
        results = compare(week, request["memories"], adapter, progress)
    else:
        results = evaluate(week, request["memories"], request["permissions"], adapter, progress,
                           lambda stage: print(json.dumps({"stage":stage}), flush=True))
    print(json.dumps({"results": results}, ensure_ascii=False), flush=True)
