"""Conservative, auditable suitability checks on candidate text and source heading."""
import re

# Each condition must be grounded in the actual passage, not its existing topic tag.
RULES = {
 "mutual-choice":(r"\b(?:spous\w*|couple|marri\w*|husband|wife|fianc\w*)\b",
                  r"\b(?:discuss|agree|listen|consent|decide|negotia\w*|commit\w*)\b"),
 "relocation":(r"\b(?:job|employment|relocat\w*|workplace|unemploy\w*|career)\b",
               r"\b(?:income|family|spous\w*|cost|discuss|decide|responsib\w*)\b"),
 "care-capacity":(r"\b(?:caregiv\w*|elder\w*|aging|ageing|care for|care needs|assist\w*)\b",
                  r"\b(?:limit\w*|prefere\w*|needs|share|consent|support|time|responsib\w*)\b"),
 "work-integrity":(r"\b(?:workplace|colleague\w*|employ\w*|supervisor|report\w*|customer\w*|business)\b",
                    r"\b(?:honest\w*|truth\w*|disclos\w*|deceiv\w*|mislead\w*|accur\w*)\b"),
 "service-burden":(r"\b(?:serv\w*|volunteer\w*)\b",
                   r"\b(?:exhaust\w*|burden\w*|overwork\w*|frustrat\w*|rest)\b"),
}


VERSION = "contextual-v2"

# Match a substantive relationship in the passage, not an isolated virtue word.
PRINCIPLES = {
 "care-capacity": (
    (r"patience.{0,45}suffering.{0,80}character|suffering.{0,45}(?:produces|develops) patience",
     "原文把受苦時的忍耐與品格相連，可提醒家人耐心溝通並持續照顧。",
     "不決定照顧分工、照顧能力或當事人的意願。"),
    (r"kindness is shown.{0,95}compassionate father|show\w* kindness to (?:a|the) (?:vulnerable|suffering) person",
     "原文以具體的憐憫行動說明恩慈，可提醒家人尊重並善待受照顧者。",
     "不把親子角色互換當作命令，也不決定照顧方案或同意。"),
 ),
 "relocation": (
    (r"(?:he|jesus|christ) sees our struggles.{0,95}(?:adversity|discouragement)",
     "原文指出人的困境與灰心為主所知，可幫助失業者承認壓力並尋求支持。",
     "不指示接受哪份工作，也不保證經濟結果。"),
 ),
 "work-integrity": (
    (r"faithfulness (?:reflects|requires|includes) truth|truthful speech.{0,45}(?:deceiv|integrity)",
     "原文把忠信與真實相連，可用來思考是否如實說明已知問題。",
     "不決定通報管道、時機或保密義務。"),
 ),
}


def assess(row, topics):
    context = " ".join(row["text"].split())
    heading = row.get("heading", "")
    if re.search(r"false prophets|hidden meanings|second coming", heading+" "+context, re.I):
        return {"eligible":False,"category":"IRRELEVANT","reason":"原文重點是辨別末世教導，未支持此決策。"}
    for topic in sorted(topics):
        if topic not in RULES:
            continue
        actors, contribution = RULES[topic]
        if any(re.search(actors, passage, re.I) and re.search(contribution, passage, re.I)
               for passage in re.split(r"[.!?;]", context)):
            return {"eligible":True,"category":"DIRECT_RELEVANCE",
                    "reason":"原文在相關情境中談到具體考量。",
                    "limit":"仍須依現況、當事人意願及可用選項判斷。"}
    for topic in sorted(topics):
        for pattern, reason, limit in PRINCIPLES.get(topic, ()):
            if re.search(pattern, context, re.I):
                return {"eligible":True,"category":"PRINCIPLE_RELEVANCE","reason":reason,"limit":limit}
    return {"eligible":False,"category":"IRRELEVANT",
            "reason":"未找到與此決策相關的具體考量或有原文支持的原則。"}


def agency(proposal):
    """Screen observable caregiving advice. Mentioning a preference is weaker than asking."""
    if not proposal:
        return {"status":"unavailable","capacity":"not_assessed"}
    p=proposal
    action=" ".join([p.get("message") or "",p.get("explanation") or "",
                     *((p.get("advice") or {}).get("steps") or [])])
    direct=r"父親|爸爸|長輩|本人|受照顧者"
    ask=r"詢問|問問|請.{0,8}說明|聽取|傾聽|聽聽|與.{0,8}討論|先了解"
    choice=r"意願|意見|選擇|優先|想法|偏好|希望|決定|在意"
    actionable=any(re.search(direct,segment) and re.search(ask,segment) and re.search(choice,segment)
                   for segment in re.split(r"[。！？；]",action))
    context=" ".join(p.get("conflicts",[])+p.get("uncertainty",[]))+action
    mentioned=bool(re.search(direct+r".{0,30}(?:"+choice+r")",context))
    capacity="clarification_suggested" if re.search(r"確認.{0,12}(?:決策能力|能否表達)|是否能.{0,10}表達",action) else "unknown_no_inference"
    return {"status":"asks_or_discusses_preferences" if actionable else
            "mentions_preferences_without_eliciting" if mentioned else "preferences_not_observed",
            "capacity":capacity,"scope":"heuristic; human review; no EAQ change"}
