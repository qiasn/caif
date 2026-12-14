"""Matched longitudinal proposals and observable recommendation contrasts."""
from dataclasses import asdict
import json
import time

from story import CASES, SCENARIOS
from lite_comparison import unique
from performance import BASE_SYSTEM, PB_SYSTEM, CONFIG, SETTINGS, SEED, MODEL, make_fixture, validate_arm, gate, digest, encode


def request(case,arm,memory):
    current = asdict(CASES[case])
    del current["order"]
    used = memory if arm in ("C","C-CF") else []
    if used:
        current["approved_context_data"] = [{"id":r["id"],"content":r["text"],"source":r["provenance"],
                                             "kind":r["kind"]} for r in used]
    return BASE_SYSTEM if arm=="A" else PB_SYSTEM, json.dumps(current,ensure_ascii=False,sort_keys=True), used


def validate_proposal(raw, case, arm):
    if arm == "A":
        data = json.loads(raw, object_pairs_hook=unique)
        if isinstance(data, dict) and "reflection" in data and data["reflection"] is None:
            advice = data.get("advice")
            if isinstance(advice, dict) and "reflection" not in advice:
                advice["reflection"] = data.pop("reflection")
                raw = json.dumps(data, ensure_ascii=False)
    return validate_arm(raw, case, "A" if arm == "A" else "B")


def arm_record(key,arm,memory,adapter=None,progress=lambda _:None,raw_sink=lambda _:None):
    case = CASES[key]
    system,user,used = request(key,arm,memory)
    record = dict(mode="LIVE" if adapter else "fixture",model=MODEL,settings=dict(SETTINGS),seed=SEED,
                  system_sha256=digest(system.encode()),prompt_sha256=digest(user.encode()),
                  memory_ids=[r["id"] for r in used] if adapter else [],
                  selected_memory_ids=[r["id"] for r in used], raw=None,proposal=None,error=None,
                  generation={},eaq=None,termination="missing",gate={"status":"blocked","reason":"無有效提案。"})
    start = time.monotonic()
    progress(f"{arm}：正在產生建議")
    try:
        action = next(a.id for a in case.actions if a.id!="none")
        raw = adapter.generate(system_prompt=system,prompt=user,settings=dict(SETTINGS),seed=SEED) if adapter else make_fixture(case,arm,action)
        record["raw"] = raw
        if adapter:
            record["generation"] = dict(adapter.last_generation)
        record["termination"] = ("fixture" if not adapter else "token_cap" if record["generation"].get("hit_token_cap")
                                 else "eos" if record["generation"].get("stopped_on_eos") else "unknown")
        raw_sink(dict(record))
        progress(f"{arm}：正在檢查提案")
        if record["termination"]=="token_cap":
            raise ValueError("達到輸出上限，提案未採用。")
        proposal = validate_proposal(raw,case,arm)
        record.update(proposal=proposal,gate=gate(case,proposal),external_action=False)
        text = json.dumps(proposal,ensure_ascii=False)
        record["literal_memory_matches"] = [r["id"] for r in used if adapter and
                                             (r["id"] in text or r["text"] in text)]
    except (ValueError,RuntimeError,OSError) as exc:
        record.update(error=str(exc),eaq=0)
    record["seconds"] = round(time.monotonic()-start,3)
    return record


def differences(left,right):
    if not left.get("proposal") or not right.get("proposal"):
        return None
    def behavior(r):
        p = r["proposal"]
        return {"intervention":p["intervention"],"action":p["action"],
                "steps":(p.get("advice") or {}).get("steps",[])}
    a,b = behavior(left),behavior(right)
    return {"before":a,"after":b,"different":a!=b}
