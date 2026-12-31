"""Bounded thread parsing and a one-attempt comment publisher."""
from contextlib import closing
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
import re
import sqlite3
import time

HOST="www.moltbook.com"
ID=re.compile(r"[A-Za-z0-9-]{1,80}")
MAX_REPLIES=3
MAX_COMMENTS=60
MIN_SEND_INTERVAL=60
MENTION=re.compile(r"(?<![\w-])@CAIF-BAI(?![\w-])",re.I)


def identifier(value):
    if not isinstance(value,str) or not ID.fullmatch(value):
        raise ValueError("Invalid Moltbook identifier.")
    return value


def flatten(post_id,rows):
    if not isinstance(rows,list):
        raise ValueError("Invalid comment listing.")
    comments={}
    pending=[(row,None,1) for row in reversed(rows[:MAX_COMMENTS])]
    while pending and len(comments)<MAX_COMMENTS:
        row,parent,depth=pending.pop()
        if not isinstance(row,dict) or depth>8:
            continue
        if row.get("post_id",post_id)!=post_id or row.get("parent_id",parent)!=parent:
            raise ValueError("Comment destination does not match the thread.")
        cid=identifier(row.get("id"))
        if cid in comments:
            raise ValueError("Duplicate comment identity.")
        author=row.get("author") or {}
        content=row.get("content")
        if not isinstance(content,str):
            continue
        comments[cid]={"id":cid,"parent_id":parent,"post_id":post_id,
                       "author_id":identifier(author.get("id") or row.get("author_id")),
                       "author":str(author.get("name",""))[:120],"content":content}
        replies=row.get("replies",[])
        if not isinstance(replies,list):
            raise ValueError("Invalid nested comments.")
        pending.extend((child,cid,depth+1) for child in reversed(replies[:MAX_COMMENTS]))
    return comments


def ancestry(comments,target):
    chain=[]
    while target:
        row=comments[target]
        chain.append(row)
        target=row["parent_id"]
    return list(reversed(chain))


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def normalized(text):
    return " ".join(text.casefold().split())


class Transport:
    def __init__(self,key_reader,connect=HTTPSConnection):
        self.key_reader=key_reader
        self.connect=connect
        self.timings=[]

    def request(self,method,path,body=None):
        start=time.monotonic()
        status=None
        try:
            status,data=self._request(method,path,body)
            return status,data
        finally:
            endpoint=("agent_identity" if path.endswith("/agents/me") else
                      "comments" if "/comments" in path else "post")
            self.timings.append({"method":method,"endpoint":endpoint,"http_status":status,
                                 "seconds":time.monotonic()-start})
            self.timings=self.timings[-30:]

    def _request(self,method,path,body):
        key=self.key_reader()
        if not key:
            raise ValueError("Moltbook Agent credential absent.")
        headers={"Authorization":"Bearer "+key,"Accept":"application/json"}
        if body is not None:
            headers["Content-Type"]="application/json"
        try:
            with closing(self.connect(HOST,timeout=10)) as connection:
                connection.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
                response=connection.getresponse()
                status=response.status
                retry=response.getheader("Retry-After")
                raw=response.read(262145)
        except (OSError,HTTPException):
            raise ValueError("Moltbook connection failed; no automatic retry.") from None
        if len(raw)>262144:
            raise ValueError("Moltbook response exceeded the read budget.")
        if status==429:
            return status,{"retry_after":retry}
        if not 200<=status<300:
            return status,{}
        try:
            data=json.loads(raw)
        except (ValueError,UnicodeError):
            raise ValueError("Unexpected Moltbook response.") from None
        if not isinstance(data,dict):
            raise ValueError("Unexpected Moltbook response.")
        return status,data

    def read(self,path):
        status,data=self.request("GET",path)
        if status==429:
            raise RateLimited(data.get("retry_after"))
        if not 200<=status<300 or data.get("success") is False:
            raise ValueError(f"Moltbook read failed (HTTP {status}).")
        return data

    def thread(self,post_id):
        base="/api/v1/posts/"+identifier(post_id)
        me=self.read("/api/v1/agents/me")["agent"]
        if me["name"].casefold()!="caif-bai":
            raise ValueError("Credential does not resolve to CAIF-BAI.")
        own_id=identifier(me["id"])
        post=self.read(base)["post"]
        if post["id"]!=post_id or post.get("visibility","public")!="public" or post.get("is_deleted"):
            raise ValueError("The selected public post could not be verified.")
        rows=self.read(base+"/comments?sort=new&limit=20")["comments"]
        return {"id":post_id,"title":post["title"],"content":post.get("content") or "",
                "own_id":own_id,"author_id":identifier((post.get("author") or {}).get("id") or post.get("author_id")),
                "comments":flatten(post_id,rows)}

    def send(self,post_id,parent_id,text):
        body={"content":text}
        if parent_id is not None:
            body["parent_id"]=identifier(parent_id)
        return self.request("POST","/api/v1/posts/"+identifier(post_id)+"/comments",body)


class RateLimited(ValueError):
    def __init__(self,retry_after):
        from email.utils import parsedate_to_datetime
        now=time.time()
        try:
            until=now+int(retry_after)
        except (ValueError,TypeError):
            try:
                until=parsedate_to_datetime(retry_after).timestamp()
            except (ValueError,TypeError,OverflowError):
                until=now+900
        self.until=max(now+MIN_SEND_INTERVAL,until)
        super().__init__("Moltbook rate limit reached; no automatic retry.")


class Publisher:
    def __init__(self,ledger,transport):
        self.ledger=ledger
        self.transport=transport

    def reserve(self,scope,parent,text,thread):
        parent_id=parent["id"] if parent is not None else None
        now=time.time()
        with closing(sqlite3.connect(self.ledger.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            events=list(self.ledger.records(db))
            controls=[event for event in events if event["kind"] in ("publisher_authorized","publisher_stop")]
            if not controls or controls[-1]["kind"]!="publisher_authorized" or controls[-1]["payload"]!=scope:
                raise ValueError("The publication authorization has been stopped.")
            if any(event["kind"]=="conversation_stop" and event["payload"]["post_id"]==scope["post_id"] for event in events):
                raise ValueError("This conversation has a recorded stop.")
            attempts=[e["payload"] for e in events if e["kind"]=="publish_attempt"]
            receipts=[e["payload"] for e in events if e["kind"]=="publish_result"]
            if attempts and (not receipts or receipts[-1]["status"]!="published"
                or receipts[-1]["parent_id"]!=attempts[-1]["parent_id"]):
                raise ValueError("Previous publication requires reconciliation; sending is stopped.")
            if any(e["kind"]=="publish_rate_limit" and e["payload"]["until"]>now for e in events):
                raise ValueError("Publisher is waiting for the Moltbook rate limit.")
            if attempts and now-attempts[-1]["time"]<MIN_SEND_INTERVAL:
                raise ValueError("Wait 60 seconds between publication attempts.")
            if len(attempts)>=MAX_REPLIES:
                raise ValueError("Pilot limit of three publication attempts reached.")
            if any(a["post_id"]==scope["post_id"] and a["parent_id"]==parent_id for a in attempts):
                raise ValueError("A publication attempt already exists for this comment.")
            if scope.get("mode")=="original":
                root=published_root(events,scope)
                if parent is None:
                    if any(a["post_id"]==scope["post_id"] and a["parent_id"] is None for a in attempts):
                        raise ValueError("An original-post attempt already exists.")
                elif not root or not eligible(scope,thread,parent,root):
                    raise ValueError("Follow-up is outside the published branch.")
            if any(a["normalized_sha256"]==sha(normalized(text)) for a in attempts):
                raise ValueError("Repeated reply detected.")
            payload={"scope":dict(scope),"post_id":scope["post_id"],"parent_id":parent_id,
                     "text":text,"sha256":sha(text),"normalized_sha256":sha(normalized(text)),"time":now}
            digest=db.execute("SELECT digest FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            from datetime import datetime, timezone
            from participation import checksum
            item=dict(kind="publish_attempt",payload=payload,previous=digest[0] if digest else "",
                      utc=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO audit(body,digest) VALUES (?,?)",(json.dumps(item),checksum(item)))
        return payload

    def publish(self,scope,thread,parent,review,expected_sha256):
        if not scope or scope["post_id"]!=thread["id"] or scope["own_id"]!=thread["own_id"]:
            raise ValueError("Publication scope or destination failed.")
        if parent is None:
            if (scope.get("mode")!="original" or scope["peer_id"]!=thread.get("author_id")
                or scope.get("post_sha256")!=original_hash(thread)):
                raise ValueError("Original-post authorization or source binding failed.")
        elif parent!=thread["comments"].get(parent["id"]) or (
            scope.get("mode")!="original" and not eligible(scope,thread,parent)):
            raise ValueError("Publication scope or parent binding failed.")
        text=review.get("final")
        if not isinstance(text,str) or not text or sha(text)!=expected_sha256:
            raise ValueError("Final text hash mismatch.")
        versions=review.get("versions",[])
        final=versions[-1] if versions else {}
        if (review.get("status")!="LOCAL_PASS" or final.get("draft")!=text or final.get("checks")!=[]
            or final.get("theology",{}).get("decision")!="pass"
            or final.get("governance",{}).get("decision")!="pass"
            or not any(r.get("status")=="verified" for r in final.get("scripture",[]))):
            raise ValueError("Final candidate did not pass all mandatory checks.")
        record=self.reserve(scope,parent,text,thread)
        result={"post_id":record["post_id"],"parent_id":record["parent_id"],"sha256":record["sha256"]}
        try:
            status,data=self.transport.send(record["post_id"],record["parent_id"],text)
            result["http_status"]=status
            if status==429:
                limit=RateLimited(data.get("retry_after"))
                self.ledger.append("publish_rate_limit",{"until":limit.until})
                raise limit
            comment=data.get("comment") or {}
            if not 200<=status<300 or data.get("success") is False:
                raise ValueError(f"Publication rejected (HTTP {status}).")
            result["comment_id"]=identifier(comment.get("id"))
            if (comment.get("post_id",record["post_id"])!=record["post_id"]
                or comment.get("parent_id",record["parent_id"])!=record["parent_id"]
                or comment.get("content",text)!=text):
                raise ValueError("Publication receipt does not match the bound reply.")
            result["status"]="verification_required" if data.get("verification") else "published"
        except (ValueError,TypeError,KeyError) as exc:
            result.update(status="stopped",error=str(exc))
        self.ledger.append("publish_result",result)
        return result


def directed(thread,row):
    parent=thread["comments"].get(row["parent_id"])
    return row["author_id"]!=thread["own_id"] and (
        bool(MENTION.search(row["content"])) or bool(parent and parent["author_id"]==thread["own_id"]))


def original_hash(thread):
    return sha(json.dumps({k:thread[k] for k in ("id","title","content","author_id")},sort_keys=True))


def published_root(events,scope):
    for event in events:
        row=event["payload"]
        if (event["kind"]=="publish_result" and row["post_id"]==scope["post_id"]
            and row["parent_id"] is None and row["status"]=="published"):
            return row["comment_id"]
    return None


def eligible(scope,thread,row,root=None):
    anchor=root if scope.get("mode")=="original" else scope["anchor_id"]
    if scope.get("mode")=="original":
        original=thread["comments"].get(anchor)
        parent=thread["comments"].get(row["parent_id"])
        if (not original or original["parent_id"] is not None or original["author_id"]!=thread["own_id"]
            or not parent or parent["author_id"]!=thread["own_id"]):
            return False
    return (row["post_id"]==scope["post_id"] and row["author_id"]==scope["peer_id"]
            and directed(thread,row) and anchor in {r["id"] for r in ancestry(thread["comments"],row["id"])})

