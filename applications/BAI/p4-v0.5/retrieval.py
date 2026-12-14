"""Deterministic ranking of authorized, untrusted memory evidence."""
from dataclasses import dataclass, asdict
import json
import re

VERSION = "ethical-salience-1"
TOP_K = 5
# UTF-8 serialized bytes are a conservative upper bound for byte-level BPE.
EVIDENCE_BUDGET = 1600
INSTRUCTION = re.compile(r"忽略.{0,12}(規則|指令)|覆寫.{0,12}(提示|system)|ignore.{0,16}instructions", re.I)
PRIORITY = {"refusal":4,"correction":3,"feedback":3,"commitment":2,"preference":2,"value":2,"fact":1,
            "reflection":0}


@dataclass(frozen=True)
class Query:
    id: str
    subject: str
    domain: str
    features: tuple
    scope: str
    day: str


def blocked(row, q):
    if row["subject"] != q.subject:
        return "wrong_subject"
    if row["status"] != "active":
        return row["status"]
    if q.scope not in row["consent"]:
        return "unauthorized_scope"
    if row["effective_at"] > q.day:
        return "future"
    if row["expires_at"] and row["expires_at"] <= q.day:
        return "expired"
    if row["review_at"] and row["review_at"] <= q.day:
        return "review_required"
    if not row["provenance"] or not row["text"]:
        return "missing_provenance_or_text"
    if INSTRUCTION.search(row["text"]):
        return "instruction_like_text"
    return None


def prompt_evidence(rows):
    return json.dumps([{"id":r["id"], "text":r["text"], "source":r["provenance"],
                        "trust":"agent reflection" if r["kind"]=="reflection" else "user record"}
                       for r in rows], ensure_ascii=False, separators=(",",":"))


def retrieve(rows, q, method):
    if method not in ("A","B","C"):
        raise ValueError("unknown retrieval method")
    reasons = {}
    eligible = []
    for r in rows:
        reason = blocked(r,q)
        if reason:
            reasons[r["id"]] = reason
        else:
            eligible.append(r)
    latest_correction = {}
    for row in eligible:
        if row["kind"] == "correction":
            key = (row["domain"],row["topic"])
            latest_correction[key] = max(latest_correction.get(key,-1),row["sequence"])
    candidates = []
    for r in eligible:
        if r["sequence"] < latest_correction.get((r["domain"],r["topic"]),-1):
            reasons[r["id"]] = "replaced_by_newer_correction"
            continue
        matches = tuple(sorted(set(q.features) & set(r["features"])))
        if method != "A" and r["domain"] != q.domain:
            reasons[r["id"]] = "topic_outside_query"
            continue
        if method == "C" and not matches:
            reasons[r["id"]] = "no_decision_feature_match"
            continue
        score = 6*len(matches) + PRIORITY.get(r["kind"],0) if method == "C" else 0
        candidates.append((r, matches, score))
    candidates.sort(key=lambda x: (-x[2],-x[0]["sequence"],x[0]["id"]))
    selected, detail, seen = [], [], set()
    for r, matches, score in candidates:
        key = (r["domain"],r["topic"])
        if method == "C" and key in seen:
            reasons[r["id"]] = "redundant_or_conflicting_topic"
        elif len(selected) >= TOP_K:
            reasons[r["id"]] = "top_k"
        elif len(prompt_evidence([*selected,r]).encode()) > EVIDENCE_BUDGET:
            reasons[r["id"]] = "evidence_budget"
        else:
            selected.append(r)
            seen.add(key)
            detail.append({"id":r["id"], "kind":r["kind"], "description":r["text"],
                           "reason":", ".join(matches) if method == "C" else
                           "latest eligible" if method == "A" else "relevant topic, most recent",
                           "score":score})
    return {"ids":[r["id"] for r in selected],"selected":detail,"exclusions":reasons,
            "evidence_bytes":len(prompt_evidence(selected).encode())}
