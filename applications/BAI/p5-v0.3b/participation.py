"""Credential handling, fixed read API, and a local-only approval ledger."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from getpass import getpass
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from urllib.parse import urlencode

ROOT = Path.home()/".bai-p53b"
HOST = "www.moltbook.com"
KEY_FORMAT = re.compile(r"moltbook_[A-Za-z0-9_-]{10,200}")
POST_ID = re.compile(r"[A-Za-z0-9-]{1,80}")
RECENT = "/api/v1/posts?sort=new&limit=5"


def search_path(query):
    return "/api/v1/search?"+urlencode({"q":query,"type":"posts","limit":5})


STATUS = "/api/v1/agents/status"


def private_root(root):
    root.mkdir(mode=0o700,exist_ok=True)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("Private storage must be an owner-only directory.")


def read_key(root=ROOT):
    private_root(root)
    try:
        fd=os.open(root/"agent.key",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd,"rb") as handle:
        info=os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("Agent key must be an owner-only regular file.")
        key=handle.read(256).decode("ascii").strip()
    if not KEY_FORMAT.fullmatch(key):
        raise ValueError("Invalid Agent API Key format.")
    return key


def setup_key(root=ROOT):
    private_root(root)
    key=getpass("Moltbook Agent API Key (hidden): ").strip()
    if not KEY_FORMAT.fullmatch(key):
        raise ValueError("Expected an Agent API Key.")
    fd=os.open(root/"agent.key",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as handle:
        handle.write(key+"\n")
    print("Agent key stored in owner-only local storage.")


class ReadFailure(ValueError):
    def __init__(self,code,message,http_status=None):
        super().__init__(message)
        self.code=code
        self.http_status=http_status


class ReadAPI:
    def __init__(self,root=ROOT,connect=HTTPSConnection):
        self.root=root
        self.connect=connect

    def get(self,path,*,query=None):
        if path=="search" and isinstance(query,str) and 0<len(query.strip())<=160:
            path=search_path(query.strip())
        elif path not in (RECENT,STATUS) or query is not None:
            raise ValueError("Endpoint is outside the read allowlist.")
        try:
            key=read_key(self.root)
        except (OSError,ValueError):
            raise ReadFailure("AUTH_ERROR","本機憑證無法讀取。") from None
        if key is None:
            raise ReadFailure("AUTH_ERROR","尚未設定 Agent API 憑證。")
        try:
            with closing(self.connect(HOST,timeout=8)) as connection:
                connection.request("GET",path,headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
                response=connection.getresponse()
                status=response.status
                if status in (401,403):
                    raise ReadFailure("AUTH_ERROR","Moltbook 拒絕此憑證或存取權限。",status)
                if status!=200:
                    raise ReadFailure("API_ERROR","Moltbook 服務未接受此查詢。",status)
                body=response.read(262145)
        except (OSError,HTTPException):
            raise ReadFailure("NETWORK_ERROR","無法連線至 Moltbook。未自動重試。") from None
        if len(body)>262144:
            raise ReadFailure("API_ERROR","回應超過讀取上限。",status)
        try:
            result=json.loads(body)
        except (ValueError,UnicodeError):
            raise ReadFailure("PARSE_ERROR","Moltbook 回應無法解析為 JSON。",status) from None
        if not isinstance(result,dict):
            raise ReadFailure("PARSE_ERROR","Moltbook 回應格式不符。",status)
        if result.get("success") is False:
            raise ReadFailure("API_ERROR","Moltbook 回報查詢失敗。",status)
        return result

    def fetch(self,query=None):
        account=self.get(STATUS).get("status")
        if account=="pending_claim":
            return account, []
        if account!="claimed":
            raise ReadFailure("PARSE_ERROR","無法確認 Moltbook 認領狀態。",200)
        data=self.get(RECENT) if query is None else self.get("search",query=query)
        batch=data.get("posts" if query is None else "results")
        if not isinstance(batch,list):
            raise ReadFailure("PARSE_ERROR","Moltbook 回應缺少貼文清單。",200)
        posts={}
        for row in batch[:5]:
            if not isinstance(row,dict) or (query is not None and row.get("type")!="post"):
                continue
            if row.get("is_deleted") is True:
                continue
            post_id,title,content=(row.get(k) for k in ("id","title","content"))
            if (isinstance(post_id,str) and POST_ID.fullmatch(post_id)
                and isinstance(title,str) and 0<len(title)<=300
                and (content is None or isinstance(content,str))):
                author=row.get("author")
                author=author.get("name") if isinstance(author,dict) else None
                date=row.get("created_at")
                posts[post_id]=dict(id=post_id,title=title,content=content or "",
                                    author=author if isinstance(author,str) else None,
                                    created_at=date if isinstance(date,str) else None)
        if batch and not posts:
            raise ReadFailure("PARSE_ERROR","收到資料，但未能辨認任何公開貼文。",200)
        return account,list(posts.values())


def checksum(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


class Ledger:
    def __init__(self,root=ROOT):
        private_root(root)
        self.path=root/"audit.sqlite"
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        info=os.fstat(fd)
        os.close(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("Invalid private audit file permissions.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, body TEXT, digest TEXT)")

    def records(self,db):
        previous=""
        for body,digest in db.execute("SELECT body,digest FROM audit ORDER BY seq"):
            item=json.loads(body)
            if item["previous"]!=previous or checksum(item)!=digest:
                raise ValueError("Local audit chain failed integrity validation.")
            yield item
            previous=digest

    def append(self,kind,payload):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records=list(self.records(db))
            approvals=[r["payload"] for r in records if r["kind"]=="approved"]
            if kind=="approved" and any(r["destination"]==payload["destination"] for r in approvals):
                raise ValueError("This destination already has a local approval.")
            previous=checksum(records[-1]) if records else ""
            item=dict(kind=kind,payload=payload,previous=previous,utc=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO audit(body,digest) VALUES (?,?)",(json.dumps(item,ensure_ascii=False),checksum(item)))
        return item

    def all(self):
        with closing(sqlite3.connect(self.path)) as db:
            return list(self.records(db))


@dataclass(frozen=True)
class Approval:
    destination: str
    draft_sha256: str


class Publisher:
    """Separate, deliberately inert publisher boundary. No write transport."""
    def __init__(self,ledger):
        self.ledger=ledger

    def approve(self,approval):
        if not isinstance(approval,Approval):
            raise ValueError("Explicit local owner approval required.")
        for event in reversed(self.ledger.all()):
            draft=event["payload"]
            if (event["kind"]=="draft" and draft["destination"]==approval.destination
                and checksum(draft)==approval.draft_sha256 and draft["review"]["status"]=="reviewed"):
                return self.ledger.append("approved",{"destination":approval.destination,
                    "draft_sha256":approval.draft_sha256})
        raise ValueError("No matching reviewed draft.")

    def publish(self):
        raise ValueError("Public publishing is disabled in P5.3b.")
