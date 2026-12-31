"""Bounded first-excerpt workflow. The approved PDF stays on the local machine."""
from copy import deepcopy
from pathlib import Path

from documents import file_hash, pdf
from library import AI_USES, digest, encode, review_fields, stamp

SOURCE_HASH="6e4f65e2b2a2c7c1c72b8d1ce286429a2427e25e6ec867d568f0a7fb62cf2a98"
DOCUMENT="K1-"+SOURCE_HASH
TITLE="Love is the Driving Force for Serving People"
PAGE=440
USES=AI_USES|{"local_ai_analysis"}


def extract_first(doc):
    p=Path(doc["payload"]["original_path"])
    if doc["payload"].get("original_sha256")!=SOURCE_HASH or file_hash(p)!=SOURCE_HASH:
        raise ValueError("第一冊來源雜湊與核對資料不符。")
    r=pdf(p)
    text=r.pages[PAGE-1].extract_text()
    if TITLE not in text:
        raise ValueError("第 440 頁標題不符。")
    start=text.index("To truly love our neighbor",text.index(TITLE))
    end=text.index("After His resurrection",start)
    value=text[start:end].strip()
    if not value or len(value)>850 or any(c in value for c in "“”"):
        raise ValueError("評論選段邊界不能安全核對。")
    return value


def known_review(doc):
    review=doc.get("review",{})
    if (doc["status"] not in ("pending","approved") or review.get("rights")!="confirmed"
          or not review.get("basis") or review.get("scope")!="local" or not USES<=set(review.get("uses",[]))
          or digest(encode(doc["payload"]))!=doc["sha256"]):
        raise ValueError("需要先確認既有的文件本地用途及權利。")
    return review


def approve_selection(lib, record_id, basis, confirmed):
    if confirmed is not True or not isinstance(basis,str) or not basis.strip():
        raise ValueError("請先確認選段權利與三項決定。")
    doc=lib.rows[DOCUMENT]
    known_review(doc)
    record=lib.rows[record_id]
    payload=record["payload"]
    if (record["kind"]!="record" or record["status"]!="pending" or record["synthetic"]
            or payload["document"]!=DOCUMENT or len(payload["segments"])!=1):
        raise ValueError("這項草稿不能在此流程批准。")
    segment=lib.rows[payload["segments"][0]]
    if (segment["status"]!="pending" or segment["payload"]["document"]!=DOCUMENT
            or not segment.get("one_time_analysis") or segment["payload"]["text"]!=extract_first(doc)
            or any(digest(encode(r["payload"]))!=r["sha256"] for r in (segment,record))):
        raise ValueError("選段或草稿來源已變更。")
    review=review_fields(dict(category="A",expression="original",rights="confirmed",basis=basis,
                              uses=sorted(USES),scope="local",notes="本人確認僅限此選段"))
    derived=review_fields(dict(category="C",expression="interpretation",rights="confirmed",basis=basis,
                               uses=sorted(AI_USES),scope="local",notes="本人審核此倫理知識草稿"))
    previous=deepcopy((lib.rows,lib.audit))
    timestamp=stamp()
    try:
        for row,decision in ((doc,doc["review"]),(segment,review),(record,derived)):
            row.update(status="approved",approved_at=row.get("approved_at") or timestamp,review=decision)
            lib.audit.append(dict(id=row["id"],operation="consolidated_approved",time=timestamp,
                                  document_sha256=SOURCE_HASH,record_id=record_id,
                                  scope=decision["scope"],uses=decision["uses"],provenance="owner confirmation"))
        lib.save()  # Single SQLite checkpoint transaction, no partial per-row writes.
    except BaseException:
        lib.rows,lib.audit=previous
        raise
