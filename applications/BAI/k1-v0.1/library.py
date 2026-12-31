"""Private Champion intake and fail-closed governance."""
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import base64
import json
import sqlite3
import sys
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile, BadZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p4-v0.4"))
from governance import citation, digest
from checkpoints import Checkpoint, encode

USES={"local_ai_analysis","local_reference","local_ai_retrieval","local_ai_advisory_inference",
      "public_quotation","public_distribution","model_training"}
AI_USES={"local_ai_retrieval","local_ai_advisory_inference"}
CATEGORIES={"A","B","C","D","E","F"}
RELATIONS={"ILLUSTRATES","SUPPORTS_PRINCIPLE","QUALIFIES","IN_TENSION_WITH","APPLIES_TO_SITUATION","REQUIRES_CONTEXT"}
PRINCIPLES={f"PB-0{i}" for i in range(1,8)}
MAX_FILE=512*1024
MAX_TEXT=50000
FIELDS=("tags","summary","stakeholders","principles","references","tensions","actions","limitations","uncertainty")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def extract(name, raw):
    if not raw or len(raw)>MAX_FILE:
        raise ValueError("文件大小須在 512 KiB 以內。")
    suffix=Path(name).suffix.lower()
    if suffix in (".txt",".md"):
        text=raw.decode("utf-8-sig")
    elif suffix==".docx":
        try:
            with ZipFile(BytesIO(raw)) as archive:
                parts=[f for f in archive.infolist() if f.filename=="word/document.xml"]
                if len(parts)!=1 or parts[0].file_size>MAX_FILE:
                    raise ValueError("DOCX 內文超出限制或無法辨識。")
                xml=archive.read(parts[0])
                if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
                    raise ValueError("DOCX 含不支援的 XML 宣告。")
                root=ElementTree.fromstring(xml)
                ns="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                text="\n".join("".join(t.text or "" for t in p.iter(ns+"t")) for p in root.iter(ns+"p"))
        except (BadZipFile,ElementTree.ParseError,RuntimeError) as exc:
            raise ValueError("無法讀取 DOCX。") from exc
    else:
        raise ValueError("只接受 UTF-8 TXT、Markdown 或 DOCX。")
    if not text.strip() or len(text)>MAX_TEXT or "\x00" in text:
        raise ValueError("文字無法可靠提取或超出限制。")
    return text


def review_fields(data):
    keys={"category","expression","rights","basis","uses","scope","notes"}
    if set(data)!=keys or data["category"] not in CATEGORIES or data["expression"] not in (
            "original","summary","interpretation","quotation","adapted","unknown"):
        raise ValueError("請完成表達來源分類。")
    if data["rights"] not in ("confirmed","unknown","restricted") or data["scope"] not in ("local","public","unknown"):
        raise ValueError("請確認用途及範圍。")
    uses=data["uses"]
    if not isinstance(uses,list) or not set(uses)<=USES or not all(isinstance(data[k],str) and len(data[k])<=2000 for k in ("basis","notes")):
        raise ValueError("權利證據或用途格式不符。")
    if data["rights"]=="confirmed" and (not data["basis"].strip() or data["category"]=="F" or data["expression"]=="unknown"):
        raise ValueError("確認使用權須記錄明確分類與依據。")
    return {**data,"uses":sorted(set(uses))}


def allowed(row, fixture):
    uses=row.get("review",{}).get("uses",[])
    return (row["status"]=="approved" and row.get("review",{}).get("rights")=="confirmed"
            and row["review"]["scope"]=="local" and AI_USES<=set(uses)
            and row["synthetic"]==fixture and digest(encode(row["payload"]))==row["sha256"])


class Library:
    def __init__(self,path):
        self.file=Checkpoint(path)
        self.rows={}
        self.audit=[]
        self.comparisons={}
        self.comparison_history={}
        self.standing={}
        self.draft_audit=[]
        if self.file.path.stat().st_size:
            try:
                with closing(sqlite3.connect(self.file.path.as_uri()+"?mode=ro",uri=True)) as db:
                    body,checksum=db.execute("SELECT body,hash FROM checkpoint WHERE id=1").fetchone()
                if digest(body)!=checksum:
                    raise ValueError("知識庫驗證失敗。")
                data=json.loads(body)
                if data["version"]!=1:
                    raise ValueError("知識庫版本不相容。")
                self.rows,self.audit=data["rows"],data["audit"]
                self.comparisons=data.get("comparisons",{})
                self.comparison_history=data.get("comparison_history",{})
                self.standing=data.get("standing",{})
                self.draft_audit=data.get("draft_audit",[])
            except BaseException:
                self.file.close()
                raise

    def close(self): self.file.close()

    def save(self):
        self.file.save(dict(version=1,rows=self.rows,audit=self.audit,comparisons=self.comparisons,comparison_history=self.comparison_history,standing=self.standing,draft_audit=self.draft_audit))

    def log(self,id,operation):
        self.audit.append(dict(id=id,operation=operation,time=stamp()))
        self.save()

    def create(self,id,kind,payload,synthetic=False):
        if id in self.rows or not isinstance(id,str) or not 1<=len(id)<=80 or not all(c.isalnum() or c in "-_." for c in id):
            raise ValueError("請使用未重複的識別碼。")
        row=dict(id=id,kind=kind,synthetic=synthetic,payload=payload,sha256=digest(encode(payload)),
                 status="pending",approved_at=None,review={})
        self.rows[id]=row
        self.log(id,"created")
        return row

    def intake(self,id,filename,raw,metadata,synthetic=False):
        if set(metadata)!={"title","origin","source","version","date"} or not all(
                isinstance(v,str) and len(v)<=1000 for v in metadata.values()) or not all(
                metadata[k].strip() for k in ("title","origin","source","version")):
            raise ValueError("請提供標題、作者或來源、來源說明和版本。")
        filename=Path(filename).name
        text=extract(filename,raw)
        return self.create(id,"document",dict(metadata,filename=filename,
            original=base64.b64encode(raw).decode(),original_sha256=digest(raw),extract=text),synthetic)

    def segment(self,id,document,text):
        doc=self.rows[document]
        if doc["kind"]!="document" or not isinstance(text,str) or not text.strip() or len(text)>2000 or text not in doc["payload"]["extract"]:
            raise ValueError("選段須為原擷取文字，且不超過 2,000 字。")
        return self.create(id,"segment",dict(document=document,text=text),doc["synthetic"])

    def record(self,id,segments,fields):
        if not isinstance(segments,list) or not 1<=len(segments)<=5 or len(set(segments))!=len(segments):
            raise ValueError("請指定一至五個來源段落。")
        rows=[self.rows[s] for s in segments]
        if (any(r["kind"]!="segment" for r in rows) or len({r["synthetic"] for r in rows})!=1
                or len({r["payload"]["document"] for r in rows})!=1):
            raise ValueError("段落須來自同一份文件。")
        if set(fields)!=set(FIELDS) or not all(isinstance(fields[k],str) and 1<=len(fields[k].strip())<=500
                 for k in ("summary","limitations","uncertainty")):
            raise ValueError("請完成情境、限制與不確定性。")
        for k in set(FIELDS)-{"summary","limitations","uncertainty"}:
            if not isinstance(fields[k],list) or len(fields[k])>8 or any(not isinstance(x,str) or not 1<=len(x.strip())<=200 for x in fields[k]):
                raise ValueError("清單欄位格式不符。")
        if not fields["tags"] or not set(fields["principles"])<=PRINCIPLES or any(
                citation(r)["status"]!="valid_address" for r in fields["references"]):
            raise ValueError("情境標籤、PB-Core ID 或經文地址不符。")
        return self.create(id,"record",dict(fields,segments=segments,document=rows[0]["payload"]["document"],
                                            authorship="owner-entered candidate; review required"),rows[0]["synthetic"])

    def edge(self,id,record,target,relation,reason):
        row=self.rows[record]
        permitted=set(row["payload"].get("principles",[])+row["payload"].get("tags",[])+row["payload"].get("references",[]))
        other=self.rows.get(target)
        if (row["kind"]!="record" or (target not in permitted and not (
                other and other["kind"]=="record" and other["status"]=="approved"
                and other["synthetic"]==row["synthetic"])) or relation not in RELATIONS
                or not isinstance(reason,str) or not 1<=len(reason.strip())<=500):
            raise ValueError("請選擇已登錄的關係目標及理由。")
        return self.create(id,"edge",dict(record=record,target=target,relation=relation,reason=reason,
                                          provenance="owner-entered pending relationship"),row["synthetic"])

    def review(self,id,details):
        row=self.rows[id]
        if row["status"]=="revoked":
            raise ValueError("撤回的版本不可重新啟用。")
        row.update(review=review_fields(details),status="pending",approved_at=None)
        self.log(id,"rights_reviewed")

    def decide(self,id,decision):
        row=self.rows[id]
        if row["status"]=="revoked" or decision not in ("approved","rejected","revoked"):
            raise ValueError("不支援此狀態變更。")
        if decision=="approved" and (row["review"].get("rights")!="confirmed" or not row["review"].get("basis")):
            raise ValueError("必須先記錄確定的權利及依據。")
        row.update(status=decision,approved_at=stamp() if decision=="approved" else None)
        self.log(id,decision)

    def eligible(self,row,fixture):
        if row["kind"]=="record" and row.get("standing_authorization") and not fixture:
            from research import allowed as scoped_allowed
            return scoped_allowed(self,row)
        if row["kind"]!="record" or not allowed(row,fixture):
            return False
        data=row["payload"]
        doc=self.rows.get(data["document"])
        if not doc or doc["kind"]!="document" or not allowed(doc,fixture):
            return False
        try:
            if "original_path" in doc["payload"]:
                with Path(doc["payload"]["original_path"]).open("rb") as original:
                    import hashlib
                    checksum = hashlib.file_digest(original,"sha256").hexdigest()
            else:
                checksum = digest(base64.b64decode(doc["payload"]["original"],validate=True))
        except (OSError,ValueError,KeyError):
            return False
        if checksum != doc["payload"]["original_sha256"]:
            return False
        return all(part in self.rows and self.rows[part]["kind"]=="segment"
                   and self.rows[part]["payload"]["document"]==doc["id"]
                   and allowed(self.rows[part],fixture) for part in data["segments"])

    def inventory(self,fixture):
        return [{**{k:v for k,v in row.items() if k!="payload"},
                 "payload":{k:v for k,v in row["payload"].items() if k!="original"},
                 "retrieval_eligible":self.eligible(row,fixture)} for row in self.rows.values()]
