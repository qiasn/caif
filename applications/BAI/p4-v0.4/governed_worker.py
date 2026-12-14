"""Bounded Week 8 comparison with the existing verified resident model loader."""
import json
import sys

from governance import Resource, run
from live_worker import initialize

adapter = None
for line in sys.stdin:
    items = [Resource(**data) for data in json.loads(line)]
    if adapter is None:
        adapter, *_ = initialize()
    result = run(items, adapter, lambda arm: print(json.dumps({"arm":arm}),flush=True))
    print(json.dumps({"record":result},ensure_ascii=False),flush=True)
