"""Load the same verified Lite model once per P4 live service."""
import json
import sys

from engine import compare
from live_worker import initialize

adapter = None
for line in sys.stdin:
    request = json.loads(line)
    if adapter is None:
        adapter, *_ = initialize()
    results = compare(request["week"], request["memories"], adapter,
                      lambda arm: print(json.dumps({"arm": arm}), flush=True))
    print(json.dumps({"results": results}, ensure_ascii=False), flush=True)
