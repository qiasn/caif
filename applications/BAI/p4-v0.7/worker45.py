"""Resident inference using the verified shared model loader."""
import json
import sys
from longitudinal import arm_record
from live_worker import initialize

adapter = None
for line in sys.stdin:
    req = json.loads(line)
    if adapter is None:
        adapter,*_ = initialize()
    for arm in req["order"]:
        def send(field,value):
            print(json.dumps({"arm":arm,field:value},ensure_ascii=False),flush=True)
        result = arm_record(req["case"],arm,req["memory"],adapter,
                            lambda p:send("progress",p),lambda r:send("raw_record",r))
        send("result",result)
    print('{"done":true}',flush=True)
