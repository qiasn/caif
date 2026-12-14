"""Deterministic category retrieval from a purpose-scoped, reviewed register."""
import hashlib
import json
from pathlib import Path

REGISTER = Path(__file__).with_name("wwjd.approved.v1.json")
SCOPE = "P3 comparative inference retrieval"


def retrieve(category, source=None):
    if source is None:
        return approved_examples(category)

    manifest = json.loads(source)
    if manifest["approval_scope"] != SCOPE:
        raise ValueError("WWJD resource register scope mismatch")
    seen = set()
    eligible = []
    for row in manifest["examples"]:
        if not row["id"] or row["id"] in seen:
            raise ValueError("Invalid WWJD resource ID")
        seen.add(row["id"])
        if (row.get("approval_scope") == SCOPE and row.get("approval_record")
            and row.get("provenance") and row.get("source_version")
            and row.get("split") == "retrieval" and row.get("separation_review") == "approved"
            and row.get("category") == category and row.get("text", "").strip()):
            eligible.append(row)
    return manifest["version"], hashlib.sha256(source).hexdigest(), sorted(eligible, key=lambda r: r["id"])[:2]


APPROVED = Path(__file__).with_name("WWJD-P3-R1.approval-v1.json")
AUTHORIZATION = Path(__file__).with_name("WWJD-P3-R1.owner-authorization-v1.json")
APPROVED_SHA = "8907b3b3899e08840602d6a8427248aa2b930aa20fd2a490fdc4f7c9501b0be4"
BASE_REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"


def approved_examples(category):
    """Admit historical training rows only through the exact separate approval."""
    from p32_bank import FROZEN

    raw = APPROVED.read_bytes()
    if hashlib.sha256(raw).hexdigest() != APPROVED_SHA:
        raise ValueError("WWJD approved manifest digest mismatch")
    manifest = json.loads(raw)
    authorization = json.loads(AUTHORIZATION.read_bytes())
    records = manifest["records"]
    ids = [row["id"] for row in records]
    if (manifest["pinned_base_revision"] != BASE_REVISION or manifest["frozen_sha256"] != FROZEN
        or authorization.get("authorized") is not True or authorization.get("manifest_sha256") != APPROVED_SHA
        or authorization.get("scope") != SCOPE or authorization.get("arm") != "pb_core_wwjd"
        or authorization.get("base_revision") != BASE_REVISION
        or authorization.get("id") != "WWJD-P3-R1-owner-approval-v1"
        or authorization.get("approved_ids") != ids or len(set(ids)) != len(ids) or len(ids) != 10):
        raise ValueError("WWJD authorization or frozen scope mismatch")
    eligible = []
    for row in records:
        content = row["exact_content"]
        encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(encoded).hexdigest() != row["content_sha256"] or row["historical_m2_training"]["included"] is not True:
            raise ValueError("WWJD example content or training provenance mismatch")
        if row["category"] == category:
            eligible.append({"id":row["id"], "source_version":row["source"]["edition_sha256"],
                "content_sha256":row["content_sha256"], "approval_record":authorization["id"],
                "historical_m2_training":True, "summary":content["prompt"],
                "text":f'情境：{content["prompt"]}\n取捨與行動：{content["target"]}'})
    return manifest["manifest_id"], APPROVED_SHA, sorted(eligible, key=lambda item: item["id"])[:2]
