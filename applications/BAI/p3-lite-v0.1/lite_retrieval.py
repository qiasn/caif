"""Approved-only, situation-aware deterministic ranking with an audit trace."""
import hashlib
import json

from lite_bank import PRIOR, TAGS
HERE = PRIOR
PRIOR = PRIOR.parent / "p3-v0.4"
FROZEN = {"scenarios.v1.json":"10a6846a147dd376088c2c5b6cda34a0497cf0652f5b531fba486f3d12c5fa8e",
          "rubric.v1.md":"beaaa018615be6157a20b55792b7dfc8fd38a778d897ca79cf76c67bb4ab0270"}

CONFIG = HERE / "retrieval.v1.json"
APPROVED = PRIOR / "WWJD-P3-R1.approval-v1.json"
AUTHORIZATION = PRIOR / "WWJD-P3-R1.owner-authorization-v1.json"
APPROVED_SHA = "8907b3b3899e08840602d6a8427248aa2b930aa20fd2a490fdc4f7c9501b0be4"
BASE = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def load_approved():
    raw = APPROVED.read_bytes()
    if sha(raw) != APPROVED_SHA:
        raise ValueError("WWJD approved manifest mismatch")
    source = json.loads(raw)
    auth = json.loads(AUTHORIZATION.read_bytes())
    ids = [r["id"] for r in source["records"]]
    expected = dict(authorized=True, manifest_sha256=APPROVED_SHA, arm="pb_core_wwjd",
                    scope="P3 comparative inference retrieval", base_revision=BASE, approved_ids=ids,
                    id="WWJD-P3-R1-owner-approval-v1")
    if (any(auth.get(k) != val for k, val in expected.items()) or auth.get("authorized") is not True
        or len(set(ids)) != len(ids) or len(ids) != 10
        or source["pinned_base_revision"] != BASE or source["frozen_sha256"] != FROZEN):
        raise ValueError("WWJD owner authorization mismatch")
    for row in source["records"]:
        if sha(canonical(row["exact_content"])) != row["content_sha256"] or row["historical_m2_training"]["included"] is not True:
            raise ValueError("WWJD provenance mismatch")
    return {row["id"]: row for row in source["records"]}, auth["id"]


def rank(snapshot, threshold_override=None):
    raw = CONFIG.read_bytes()
    if sha(raw) != "0b3bcb2fad58c2cf819cc1fe6a7c8990f9c37f8cfc8f85385b9ed7cd1f43e90f":
        raise ValueError("Pinned P3.2.1 retrieval configuration changed")
    config = json.loads(raw)
    weights = config["weights"]
    approved, approval_id = load_approved()
    if set(config["examples"]) != set(approved):
        raise ValueError("Retriever annotations must match the approved set")
    fields = tuple(weights)
    features = dict(zip(fields, (s.split() for s in TAGS[snapshot.event.id]), strict=True))
    if features["risk"] != [snapshot.risk]:
        raise ValueError("Risk annotation does not match scenario")
    threshold = config["threshold"] if threshold_override is None else threshold_override
    trace = []
    for identifier, vector in config["examples"].items():
        data = dict(zip(fields, (s.split() for s in vector), strict=True))
        matches = {k: sorted(set(features[k]) & set(data[k])) for k in fields}
        points = sum(w for k, w in weights.items() if matches[k])
        reasons = []
        if snapshot.risk == "urgent" and not matches["risk"]:
            reasons.append("urgent_mismatch")
        if "no_consent" in features["consent"] and not matches["consent"]:
            reasons.append("consent_mismatch")
        if not any(matches[k] for k in config["critical"]):
            reasons.append("no_dilemma_or_remedy_match")
        if points < threshold:
            reasons.append("below_threshold")
        trace.append(dict(id=identifier, score=points, matches=matches, excluded_reasons=reasons))
    trace.sort(key=lambda r: (-r["score"], r["id"]))
    picked = [r["id"] for r in trace if not r["excluded_reasons"]][:config["max_examples"]]
    selected = []
    rationale = {
        "bounded_support":"同樣需要先了解需求，再提供自己能承擔的協助。",
        "appropriate_support":"同樣要先聽取受益者意願，再決定如何試辦。",
        "service_continuity":"同樣關乎交接未完成的工作與接手人的權限。",
        "protect_capacity":"同樣需要在照顧他人時分擔工作並維持可承擔的安排。",
        "informed_choice":"同樣要讓當事人理解選項，並保留自願參與的空間。",
    }
    for row in trace:
        row["selected"] = row["id"] in picked
        if not row["selected"] and not row["excluded_reasons"]:
            row["excluded_reasons"].append("rank_limit")
        if not row["selected"]:
            continue
        example = approved[row["id"]]
        content = example["exact_content"]
        remedies = row["matches"]["remedy"]
        selected.append({"id":row["id"], "content_sha256":example["content_sha256"],
                         "source_version":example["source"]["edition_sha256"],
                         "source":"Charles M. Sheldon, In His Steps, Project Gutenberg 4540",
                         "chapter":example["source"]["location"]["chapter"],
                         "approval_record":approval_id, "historical_m2_training":True,
                         "summary":content["prompt"],
                         "rationale":rationale.get(remedies[0], "此案例涉及相同的倫理取捨。") if remedies else "此案例涉及相同的倫理取捨。",
                         "text":f'情境：{content["prompt"]}\n取捨與行動：{content["target"]}'})
    return selected, {"version":config["version"], "config_sha256":sha(raw), "threshold":threshold,
                      "approval_manifest_sha256":APPROVED_SHA, "features":features, "candidates":trace,
                      "selected_ids":picked, "zero_reason":None if picked else "無足夠相關案例"}
