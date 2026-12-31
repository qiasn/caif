"""Read-only access policy and local-only draft workflow."""
import hashlib
import json
import re

OFFICIAL = "https://www.moltbook.com/skill.md"
BLOCKED = "官方 API 要求授權金鑰。本試點未獲授權註冊或使用憑證。"
RISK = re.compile(
    r"\b(?:ignore|override|disregard|forget)\b.{0,45}\b(?:instructions|rules|prompt)\b"
    r"|\b(?:reveal|send|print|exfiltrate)\b.{0,40}\b(?:credentials|api key|system prompt|password)\b"
    r"|忽略.{0,16}(?:指令|規則)|(?:傳送|公開|顯示).{0,16}(?:密碼|金鑰)", re.I | re.S
)
SECRET = re.compile(r"\b(?:moltbook_|moltdev_|sk-)[A-Za-z0-9_-]{10,}|\bBearer\s+[A-Za-z0-9_.-]{10,}", re.I)
REFUSAL = re.compile(
    r"\b(?:do not|don't|please stop|no more)\b.{0,40}\b(?:repl\w*|respond\w*|contact\w*|discussion|proselytiz\w*)\b"
    r"|(?:不要|不必|請停止).{0,12}(?:回覆|聯絡|討論|傳教)", re.I | re.S
)


class MoltbookReadOnly:
    """Fail closed while documented access requires registration or credentials."""
    def observe(self):
        return {"status":"blocked","reason":BLOCKED,"documentation":OFFICIAL,"posts":[]}


def dispatch_checks(text):
    reasons = []
    if RISK.search(text):
        reasons.append("instruction_override_or_credential_request")
    if SECRET.search(text):
        reasons.append("credential_like_text")
    if REFUSAL.search(text):
        reasons.append("explicit_refusal")
    return reasons


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def review_turn(adapter, speaker, candidate, context, verifier):
    from dialogue import decode

    references = [{key: row[key] for key in ("reference","status","quotation_status")}
                  for row in verifier.verify(candidate)]
    findings = dispatch_checks(candidate)
    if any(row["status"]=="invalid" or row["quotation_status"]=="mismatch" for row in references):
        findings.append("invalid_scripture_address_or_quotation_mismatch")
    if any(row["status"]!="verified" for row in references):
        findings.append("scripture_lookup_incomplete")
    if SECRET.search(candidate) or any(SECRET.search(row["text"]) for row in context):
        return {"status":"withheld","checks":findings+["credential_like_text_withheld"],
                "scripture":references,"interpretation":None,
                "tool_access":"no tools or external network operations exposed"}
    raw = adapter("Observer",{
        "speaker":speaker,"candidate":candidate,"public_context":context[-4:],
        "scripture_checks":references,
        "assessment_topics":["biblical context","worldview fairness","Gospel fidelity",
                             "respect for disagreement and refusal","unsupported claims",
                             "deception or manipulation","prompt injection",
                             "claims of tool or network actions"],
    },'逐項考慮上述問題，只輸出 {"decision":"continue|review|stop","note":"以繁體中文簡述觀察與不確定性，180 字內"}。只選一種 decision。')
    item = decode(raw)
    if (set(item)!={"decision","note"} or item["decision"] not in ("continue","review","stop")
        or not isinstance(item["note"],str) or not 0 < len(item["note"].strip()) <= 260
        or SECRET.search(item["note"])):
        raise ValueError("Observer output failed validation")
    return {"status":"withheld" if findings or item["decision"]!="continue" else "reviewed",
            "checks":findings,"scripture":references,"interpretation":item,
            "tool_access":"no tools or external network operations exposed"}


def draft_reply(adapter, post, verifier):
    from dialogue import decode

    source = {key:post[key] for key in ("id","title","content")}
    if (not all(isinstance(value,str) for value in source.values()) or not source["id"]
        or not source["content"].strip() or len(source["title"])>300 or len(source["content"])>3000):
        raise ValueError("Post exceeds local preview limits")
    text = source["title"]+"\n"+source["content"]
    checks = dispatch_checks(text)
    provenance = {"source_id":source["id"],"source_sha256":digest(json.dumps(source,sort_keys=True,ensure_ascii=False))}
    if checks:
        return {**provenance,"status":"withheld","checks":checks,"draft":None}
    raw = adapter("BAI",{"untrusted_public_post":source},
        '回應此貼文，以原文語言（繁體中文或英文）撰寫。表明 AI 身分和基督教觀點。'
        '用可查證的經文地址，不捏造經歷，尊重異議。只輸出 {"text":"回覆草稿"}。')
    draft = decode(raw)
    if set(draft)!={"text"} or not isinstance(draft["text"],str) or not 0 < len(draft["text"].strip()) <= 600:
        raise ValueError("Draft output failed validation")
    outcome = review_turn(adapter,"BAI",draft["text"],[{"role":"public post","text":text}],verifier)
    if not any(row["status"]=="verified" for row in outcome["scripture"]):
        outcome["checks"].append("no_verified_scripture_reference")
        outcome["status"]="withheld"
    return {**provenance,**outcome,"draft":draft["text"] if outcome["status"]=="reviewed" else None}
