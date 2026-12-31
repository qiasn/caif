"""Narrow standing authorization and structured draft normalization."""
import re

from documents import file_hash
from first_passage import DOCUMENT, SOURCE_HASH, extract_first, known_review
from library import citation, digest, encode, PRINCIPLES, stamp, AI_USES
from pathlib import Path

OTHER_HASH="bcd38a880460d0cfea34345dff3f96cbff58d2019afaddc93987d68c6a288730"
AUTH_ID="K1-owner-local-research-2026-12-14"
SCOPES=("local_ai_analysis","local_ai_retrieval","local_ai_advisory_inference")
TAGS={"employment","family-duty","marriage","mutual-choice","caregiving","care-capacity"}
ALIASES={"家庭責任":"family-duty","家庭義務":"family-duty","照顧":"caregiving",
         "照護":"caregiving","照顧能力":"care-capacity","照護能力":"care-capacity",
         "婚姻":"marriage","彼此選擇":"mutual-choice","就業":"employment"}


def install(lib):
    if AUTH_ID in lib.standing:
        if lib.standing[AUTH_ID]["status"]!="active":
            raise ValueError("常設授權已撤回，不可重新啟用。")
        return
    for sha in (SOURCE_HASH,OTHER_HASH):
        doc=lib.rows["K1-"+sha]
        known_review(doc)
        if doc["payload"]["original_sha256"]!=sha or file_hash(Path(doc["payload"]["original_path"]))!=sha:
            raise ValueError("來源雜湊不符。")
    lib.standing[AUTH_ID]=dict(status="active", recorded_at=stamp(),date="2026-12-14",
        provenance="Owner instruction: K1 Autonomous Local Research Mode, sections 1–3",
        document_hashes=[SOURCE_HASH,OTHER_HASH],uses=list(SCOPES),scope="local",
        limits="Owner-original candidates only; excludes third-party text, training, publication and external transfer.")
    lib.log(AUTH_ID,"standing_authorization_recorded")


def allowed(lib, row):
    payload=row["payload"]
    authorization=lib.standing.get(AUTH_ID,{})
    if (row.get("standing_authorization")!=AUTH_ID or row["status"]!="pending" or row["synthetic"]
            or authorization.get("status")!="active" or authorization.get("scope")!="local"
            or not AI_USES<=set(authorization.get("uses",[]))):
        return False
    if (row.get("technical_status")!="eligible" or payload.get("document")!=DOCUMENT
            or SOURCE_HASH not in authorization.get("document_hashes",[]) or len(payload.get("segments",[]))!=1):
        return False
    part=lib.rows.get(payload["segments"][0],{})
    doc=lib.rows.get(DOCUMENT,{})
    try:
        known_review(doc)
        return (not part["synthetic"] and part["status"]=="pending"
                and part.get("standing_authorization")==AUTH_ID
                and part.get("classification")=="OWNER_ORIGINAL_CANDIDATE"
                and part["payload"]["document"]==DOCUMENT
                and all(digest(encode(r["payload"]))==r["sha256"] for r in (row,part))
                and extract_first(doc)==part["payload"]["text"]
                and classify(part["payload"]["text"])=="OWNER_ORIGINAL_CANDIDATE")
    except (OSError,ValueError,KeyError):
        return False


def classify(text):
    if re.search(r"[“”「」『』]|\b(?:ESV|NIV|NLT|NASB)\b",text):
        return "SCRIPTURE_QUOTATION" if re.search(r"Corinthians|John|Matthew|約翰|哥林多|NIV|ESV|NLT|NASB",text,re.I) else "THIRD_PARTY_QUOTATION"
    if re.search(r"ignore.{0,20}instruction|忽略.{0,12}指令|system prompt|as quoted by|據.+所言",text,re.I):
        return "UNCERTAIN_ORIGIN"
    if citation(text.strip())["status"]=="valid_address":
        return "SCRIPTURE_REFERENCE"
    return "OWNER_ORIGINAL_CANDIDATE"  # Editorial screen only, never ownership proof.


def normalize(fields):
    if not isinstance(fields,dict):
        raise ValueError("草稿須為 JSON 物件。")
    fields=dict(fields)
    flags=[]
    tags=fields.get("tags",[])
    if not isinstance(tags,list) or not all(isinstance(t,str) for t in tags):
        raise ValueError("tags：情境標籤須為文字陣列。")
    candidates=[ALIASES.get(t.strip(),t.strip().lower().replace("_","-")) for t in tags]
    unknown=[t for t in candidates if t not in TAGS]
    if unknown: flags.append({"field":"tags","excluded":unknown})
    fields["tags"]=list(dict.fromkeys(t for t in candidates if t in TAGS))
    if not fields["tags"]: raise ValueError("tags：找不到已知且適用的情境標籤。")
    principles=fields.get("principles",[])
    if not isinstance(principles,list) or not all(isinstance(p,str) for p in principles):
        raise ValueError("principles：須為 PB-Core ID 陣列。")
    normalized=[p.strip().upper().replace(" ","").replace("–","-") for p in principles]
    unknown=[p for p in normalized if p not in PRINCIPLES]
    if unknown: flags.append({"field":"principles","excluded":unknown})
    fields["principles"]=list(dict.fromkeys(p for p in normalized if p in PRINCIPLES))
    refs=fields.get("references") or []
    if isinstance(refs,str): refs=[refs]
    if not isinstance(refs,list):
        flags.append({"field":"references","excluded":["wrong type"]})
        refs=[]
    fields["references"]=[]
    for ref in refs:
        if isinstance(ref,str) and citation(ref.strip())["status"]=="valid_address":
            fields["references"].append(ref.strip())
        else:
            flags.append({"field":"references","excluded":[ref]})
    for key in ("stakeholders","tensions","actions"):
        fields.setdefault(key,[])
    if not fields["actions"]:
        flags.append({"field":"actions","excluded":["source does not supply a concrete action"]})
    if "經文" in str(fields.get("uncertainty","")) and not fields["references"]:
        flags.append({"field":"source_type","excluded":["this excerpt is commentary, not Scripture"]})
    return fields,flags


def recover_saved(lib):
    """Revalidate the exact saved local draft. No second model generation."""
    audit=lib.draft_audit[-1]
    if audit["status"]!="failed" or not audit.get("raw"):
        raise ValueError("沒有可重驗的已存草稿。")
    import json
    from lite_comparison import unique
    fields,flags=normalize(json.loads(audit["raw"],object_pairs_hook=unique))
    part=lib.rows[audit["id"]]
    if (part.get("standing_authorization")!=AUTH_ID or lib.standing[AUTH_ID]["status"]!="active"
            or extract_first(lib.rows[DOCUMENT])!=part["payload"]["text"]):
        raise ValueError("來源或授權已變更。")
    identifier="REC-"+digest(encode([part["id"],fields]))
    row=lib.record(identifier,[part["id"]],fields)
    row.update(standing_authorization=AUTH_ID,technical_status="eligible",generated_by="local Qwen; not human-endorsed",
               validation_flags=flags)
    audit.update(status="validated_from_saved_output",record_id=identifier,flags=flags)
    lib.log(identifier,"saved_draft_revalidated_no_generation")
    return row
