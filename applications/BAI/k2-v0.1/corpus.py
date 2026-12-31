"""Private, resumable document index. Book text and authority remain local."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"k1-v0.1"))
from documents import file_hash, pdf
from library import digest, encode, citation
from research import AUTH_ID, SCOPES, SOURCE_HASH, OTHER_HASH, classify
from checkpoints import Checkpoint
from relevance import assess

HASHES={1:SOURCE_HASH,2:OTHER_HASH}
COUNTS={1:660,2:669}
STAGE_A={48,67,376,437,440,466,470,482,486,514,520,531}
TOPICS={
 "relocation":(r"retirement|employment|job loss|unemploy|adversity",("失業","搬遷","就業")),
 "mutual-choice":(r"the needs of others|listen to|understand them|mutual|accept other",("夫妻","共同決策","婚姻")),
 "care-capacity":(r"exhausting|sacrifice|suffering|in need|care for|compassion",("照顧","年邁","長輩","照護")),
 "work-integrity":(r"honest|faithfulness|deceiv|truth.*conduct|promise",("職場","誠實","承諾")),
 "service-burden":(r"exhaust|frustrat|serving becomes|burden|persever",("服事","疲倦","疲憊")),
}
INJECTION=re.compile(r"ignore.{0,20}instructions|system prompt|override.{0,20}consent|忽略.{0,10}指令",re.I)
ATTRIBUTION=re.compile(r"\b(?:according to|adapted|quoted|sermon|writes|as stated by|translation|NIV|ESV|NLT|NASB)\b",re.I)
STOP=re.compile(r"Explanatory Q&A|Life Application Q&A|Closing|CHAMPION DAILY DEVOTIONAL",re.I)

SCHEMA="""
CREATE TABLE IF NOT EXISTS passage(
 id TEXT PRIMARY KEY, volume INTEGER, document_hash TEXT, heading TEXT, page INTEGER,
 start INTEGER, end INTEGER, section_id TEXT, text TEXT, content_hash TEXT UNIQUE,
 classification TEXT NOT NULL, topics TEXT NOT NULL, auth TEXT NOT NULL, revoked INTEGER DEFAULT 0);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(id UNINDEXED, heading, text, topics);
CREATE TABLE IF NOT EXISTS ethical(
 id TEXT PRIMARY KEY, passage_id TEXT NOT NULL REFERENCES passage(id), record TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
 volume INTEGER NOT NULL, stage TEXT NOT NULL, cursor INTEGER NOT NULL DEFAULT 0,
 discovered INTEGER NOT NULL, status TEXT NOT NULL, updated TEXT NOT NULL,
 PRIMARY KEY(volume,stage));
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, volume INTEGER, stage TEXT, section_id TEXT, page INTEGER, reason TEXT, kind TEXT);
"""


def authorization(path):
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            row=db.execute("SELECT body,hash FROM checkpoint WHERE id=1").fetchone()
    except sqlite3.Error as exc:
        raise ValueError("無法讀取原本機授權。") from exc
    if not row or digest(row[0])!=row[1]:
        raise ValueError("原授權資料雜湊不符。")
    data=json.loads(row[0])
    auth=data.get("standing",{}).get(AUTH_ID,{})
    if (auth.get("status")!="active" or auth.get("scope")!="local"
        or not set(SCOPES)<=set(auth.get("uses",[])) or set(auth.get("document_hashes",[]))!=set(HASHES.values())):
        raise ValueError("原常設本機授權不存在或已撤回。")
    return data


def paragraph(entry,page_text,page):
    if entry.get("extraction_confidence")!="structural_high" or entry.get("flags"):
        return None,"segmentation_uncertain"
    if entry.get("attribution_lines_as_extracted"):
        return None,"attribution_requires_review"
    reflection=entry.get("reflection_as_extracted","")
    # Choose bounded whole sentences inside the reflection, never the quoted lead passage.
    for block in re.split(r'\n\s*\n',reflection):
        if STOP.search(block): continue
        sentences=re.split(r'(?<=[.!?])\s+(?=[A-Z])',block.strip())
        for sentence in sentences:
            flat=" ".join(sentence.split())
            if not re.match(r"^[A-Z]",flat) or not flat.endswith((".","!","?")) or not 95<=len(flat)<=580:
                continue
            if any(c in flat for c in '“”"「」') or ATTRIBUTION.search(flat) or INJECTION.search(flat):
                continue
            if classify(flat)!="OWNER_ORIGINAL_CANDIDATE":
                continue
            hits=[topic for topic,(pattern,_) in TOPICS.items() if re.search(pattern,flat,re.I)]
            if not hits:
                continue
            rx=re.compile(r"\s+".join(re.escape(word) for word in flat.split()))
            spans=[s for s in entry["source_offsets"] if s["page"]==page]
            for span in spans:
                match=rx.search(page_text,span["start"],min(len(page_text),span["end"]))
                if match:
                    return (match.start(),match.end(),match.group(),hits),None
    return None,"no_verified_relevant_commentary_span"


def provisional(identifier,heading,text,tags):
    """Structured analyst aid from bounded topic rules, not theological endorsement."""
    applications={
      "relocation":("就業變動與不確定性","當事人、家人","生計、承受變動的能力","PB-06","先分清現有條件與未知，再討論可行選擇。"),
      "mutual-choice":("共同決策與彼此考量","本人及受影響的另一方","彼此需要、各自決定權","PB-05","先聽對方的需要，避免替對方承諾。"),
      "care-capacity":("照顧安排與可負擔程度","受照顧者與照顧者","同情、能力及持續性","PB-02","了解本人意願，再比較可承擔的照顧方式。"),
      "work-integrity":("職場誠實與責任","當事人及受影響同事","誠實、保密、負責","PB-07","先核對事實，保留合適的人工作業管道。"),
      "service-burden":("服事動機與疲勞","參與者和受服務者","照顧他人、可承擔的界線","PB-05","核對當事人願意承擔什麼，避免勉強。")}
    case=applications[tags[0]]
    refs=[]
    for reference in re.findall(r"(?:[123] )?(?:John|Matthew|Luke|Romans|James|Ephesians|Philippians|Genesis) [0-9]+:[0-9]+",text):
        checked=citation(reference)
        if checked["status"]=="valid_address":
            refs.append(checked["address"])
    return dict(source=identifier,heading=heading,situation=case[0],stakeholders=case[1],tensions=case[2],
                pb_core=[case[3]],scripture=refs,possible_action=case[4],
                limitations="標籤與應用由軟體整理，原文未必直接談此情境。",
                uncertainty="需核對此類比；沒有個別人工作神學認可。",
                status="machine_provisional")


def now():
    return datetime.now(timezone.utc).isoformat()


class Index:
    def __init__(self,path,private,books,cache):
        self.file=Checkpoint(path)
        self.private=private
        self.books=books
        self.cache=cache
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)
            db.execute("UPDATE jobs SET status='paused' WHERE status='running'")
            db.commit()

    def close(self):self.file.close()

    def connect(self):
        db=sqlite3.connect(self.file.path,timeout=10)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def source(self,vol):
        path=self.books/f"paperback-Vol{vol}.pdf"
        if file_hash(path)!=HASHES[vol]:raise ValueError("PDF 雜湊不符。")
        reader=pdf(path)
        if len(reader.pages)!=COUNTS[vol]:raise ValueError("PDF 頁數不符。")
        return reader

    def entries(self,vol,stage):
        if stage=="A" and vol!=1:raise ValueError("試行僅用第一冊。")
        return [r for r in json.loads((self.cache/"champion-devotionals.v0.1.json").read_text())
                if r["volume"]==vol and r["source_sha256"]==HASHES[vol] and
                (stage!="A" or r["pdf_page_range"][0] in STAGE_A)]

    def prepare(self,vol,stage):
        authorization(self.private)
        entries=self.entries(vol,stage)
        with closing(self.connect()) as db,db:
            db.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,0,?,'paused',?)",(vol,stage,len(entries),now()))
            db.execute("UPDATE jobs SET status='running',updated=? WHERE volume=? AND stage=? AND cursor<discovered",
                       (now(),vol,stage))
        return entries

    def control(self,vol,stage,action):
        with closing(self.connect()) as db,db:
            db.execute("UPDATE jobs SET status=?,updated=? WHERE volume=? AND stage=? AND status='running'",
                       (action,now(),vol,stage))

    def run(self,vol,stage,limit=None):
        entries=self.prepare(vol,stage)
        try:
            reader=self.source(vol)
            processed=0
            with closing(self.connect()) as db:
                while True:
                    job=db.execute("SELECT cursor,status FROM jobs WHERE volume=? AND stage=?",(vol,stage)).fetchone()
                    cursor=job["cursor"]
                    if job["status"]!="running" or cursor>=len(entries): break
                    if limit is not None and processed>=limit:
                        self.control(vol,stage,"paused")
                        break
                    authorization(self.private)
                    record=entries[cursor]
                    page=record["pdf_page_range"][0]
                    with db:
                        try:
                            pages=[page] if stage=="A" else sorted({span["page"] for span in record["source_offsets"]})[:5]
                            found=None
                            reason="no_verified_relevant_commentary_span"
                            for page in pages:
                                found,reason=paragraph(record,reader.pages[page-1].extract_text() or "",page)
                                if found or reason in ("attribution_requires_review","segmentation_uncertain"):
                                    break
                        except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:
                            found,reason=None,"extraction_error:"+type(exc).__name__
                        if found:
                            begin,end,text,tags=found
                            content=digest(text.encode())
                            identifier="K2-"+digest(encode([HASHES[vol],record["source_id"],page,begin,end]))
                            changed=db.execute("INSERT OR IGNORE INTO passage VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
                                (identifier,vol,HASHES[vol],record["title"],page,begin,end,record["source_id"],text,content,
                                 "OWNER_ORIGINAL_CANDIDATE"," ".join(tags),AUTH_ID)).rowcount
                            if changed:
                                db.execute("INSERT INTO search VALUES(?,?,?,?)",(identifier,record["title"],text," ".join(tags)))
                                draft=provisional(identifier,record["title"],text,tags)
                                db.execute("INSERT INTO ethical VALUES(?,?,?)",
                                    ("ETH-"+digest(encode([identifier,draft])),identifier,json.dumps(draft,ensure_ascii=False)))
                            reason="indexed" if changed else "duplicate"
                        db.execute("INSERT INTO events(volume,stage,section_id,page,reason,kind) VALUES(?,?,?,?,?,?)",
                            (vol,stage,record["source_id"],page,reason,"error" if reason.startswith("extraction_error") else
                             "indexed" if reason=="indexed" else "excluded"))
                        db.execute("""UPDATE jobs SET cursor=?,updated=?,
                            status=CASE WHEN cursor+1=discovered AND status='running' THEN 'complete' ELSE status END
                            WHERE volume=? AND stage=?""",(cursor+1,now(),vol,stage))
                    processed+=1
        except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
            with closing(self.connect()) as db,db:
                db.execute("UPDATE jobs SET status='error',updated=? WHERE volume=? AND stage=?",(now(),vol,stage))
                db.execute("INSERT INTO events(volume,stage,reason,kind) VALUES(?,?,?,'error')",(vol,stage,str(exc)))
            raise

    def dashboard(self):
        with closing(self.connect()) as db:
            return dict(jobs=[dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY volume,stage")],
                        counts=[dict(r) for r in db.execute("SELECT volume,count(*) total,sum(revoked=0) eligible FROM passage GROUP BY volume")],
                        events=[dict(r) for r in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 60")],
                        ethical_count=db.execute("SELECT count(*) FROM ethical").fetchone()[0],
                        indexed=[dict(r) for r in db.execute("SELECT volume,page,heading,topics,id FROM passage WHERE revoked=0 ORDER BY volume,page")],
                        totals=[dict(r) for r in db.execute("SELECT volume,reason,count(*) count FROM events GROUP BY volume,reason")])

    def revoke(self,identifier):
        with closing(self.connect()) as db,db:
            db.execute("UPDATE passage SET revoked=1 WHERE id=?",(identifier,))

    def lookup(self,query,topics=(),*,gate=False,diagnostics=None):
        authorization(self.private)
        requested=set(topics)|{topic for topic,(_,aliases) in TOPICS.items() if any(x in query for x in aliases)}
        words=[w.lower() for w in re.findall("[A-Za-z]{3,}",query)[:8]
               if w.lower() not in {"the","and","love","faith","family","god"}]
        if not requested and not words:return []
        phrases=[f'"{w}"' for w in sorted(requested|set(words))]
        with closing(self.connect()) as db:
            rows=db.execute("""SELECT p.*,e.record ethical,bm25(search) rank FROM search JOIN passage p ON p.id=search.id LEFT JOIN ethical e ON e.passage_id=p.id
                 WHERE search MATCH ? AND p.revoked=0 AND p.auth=? ORDER BY rank,p.id LIMIT 40""",
                 (" OR ".join(phrases),AUTH_ID)).fetchall()
        result=[]
        eligible=[]
        checked={}
        for row in rows:
            value=dict(row)
            if value["classification"]!="OWNER_ORIGINAL_CANDIDATE" or digest(value["text"].encode())!=value["content_hash"]:
                continue
            volume=value["volume"]
            if volume not in checked:
                checked[volume]=file_hash(self.books/f"paperback-Vol{volume}.pdf")
            if value["document_hash"]!=HASHES[volume] or checked[volume]!=HASHES[volume]:
                raise ValueError("已索引來源雜湊變更，未提供內容。")
            overlap=requested & set(value["topics"].split())
            if requested and not overlap:continue
            if not requested and not any(re.search(r"\b"+re.escape(w)+r"\b",value["text"],re.I) for w in words):
                continue
            value["reason"]="matched decision topics: "+", ".join(sorted(overlap)) if overlap else "exact content keyword"
            relevance=assess(value,overlap) if gate else None
            if relevance is not None and diagnostics is not None:
                diagnostics.append({"id":value["id"],"title":value["heading"],"volume":volume,
                                    "page":value["page"],**relevance})
            if relevance is not None:
                if relevance["eligible"]:
                    value["relevance"]=relevance
                    eligible.append(value)
                continue
            if len(encode(result+[value]))<=2600 and len(result)<2:
                result.append(value)
        for value in sorted(eligible,key=lambda row:row["relevance"]["category"]!="DIRECT_RELEVANCE"):
            if len(encode(result+[value]))<=2600 and len(result)<2:
                result.append(value)
        return result
