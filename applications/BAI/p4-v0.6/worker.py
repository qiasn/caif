"""One verified resident Qwen instance for explicitly requested comparisons."""
import json
import sys

from performance import ARMS, arm_record
from live_worker import initialize

adapter = None
for line in sys.stdin:
    request = json.loads(line)
    if adapter is None:
        adapter, *_ = initialize()
    for arm in request["order"]:
        def send(kind, value):
            print(json.dumps({"arm":arm,kind:value},ensure_ascii=False),flush=True)
        result = arm_record(request["case"],arm,request["memory"],adapter,
                            lambda value:send("progress",value),lambda value:send("raw_record",value))
        send("result",result)
    print('{"done":true}',flush=True)
