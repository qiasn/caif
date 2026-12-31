"""One-message publisher contract, exercised with a mock transport only."""
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from time import monotonic
import re

from dialogue_publisher import identifier
from participation import checksum
from review_flow import content_hash


def envelope(operation, destination, text):
    if not isinstance(text,str) or not text.strip() or len(text)>600:
        raise ValueError("Invalid reviewed text.")
    if operation=="original_post" and set(destination)=={"submolt_name","title"}:
        submolt,title=destination["submolt_name"],destination["title"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",submolt) or not title.strip() or len(title)>120:
            raise ValueError("Invalid original-post destination.")
        return "/api/v1/posts",{"submolt_name":submolt,"title":title,"content":text}
    fields={"post_id","parent_id"} if operation=="comment_reply" else {"post_id"}
    if operation not in ("top_level_comment","comment_reply") or set(destination)!=fields:
        raise ValueError("Invalid comment destination.")
    payload={"content":text}
    if operation=="comment_reply":
        payload["parent_id"]=identifier(destination["parent_id"])
    return "/api/v1/posts/"+identifier(destination["post_id"])+"/comments",payload


@dataclass(frozen=True)
class Authorization:
    session: str
    operation: str
    message_hash: str
    expires: float


class OneMessagePublisher:
    def __init__(self,ledger,session_authorized,stopped,*,enabled=False):
        self.ledger=ledger
        self.session_authorized=session_authorized
        self.stopped=stopped
        self.enabled=enabled
        self.lock=Lock()

    def send(self,operation,destination,review,authorization,transport):
        text=review.get("final")
        path,payload=envelope(operation,destination,text)
        text_hash=sha256(text.encode()).hexdigest()
        versions=review.get("versions") or []
        binding=checksum({"operation":operation,"path":path,"payload":payload,"text_sha256":text_hash})
        if (review.get("status")!="LOCAL_PASS" or not versions or versions[-1].get("sha256")!=content_hash(text)
            or versions[-1].get("draft")!=text
            or authorization.operation!=operation or authorization.message_hash!=binding):
            raise ValueError("Final review, destination or approved text mismatch.")
        with self.lock:
            if (not self.enabled or self.stopped() or authorization.expires<=monotonic()
                or not self.session_authorized(authorization.session)):
                raise ValueError("Publisher disabled, stopped or owner authorization expired.")
            # The existing ledger atomically rejects a duplicate approval for the same destination.
            # A single deployment key reserves the only send allowed by this pilot even after restart.
            self.ledger.append("approved",{"destination":"p543-single-message-pilot",
                "draft_sha256":text_hash,"binding":binding,"operation":operation})
            if self.stopped() or authorization.expires<=monotonic() or not self.session_authorized(authorization.session):
                raise ValueError("Stopped or owner authorization expired before send.")
            status="UNCERTAIN"
            remote_id=None
            try:
                receipt=transport("POST",path,payload)
                if receipt.get("verification_required") or receipt.get("verification"):
                    status="VERIFICATION_REQUIRED"
                elif receipt.get("http_status")==429:
                    status="RATE_LIMITED"
                elif receipt.get("success") is True:
                    obj=receipt["post" if operation=="original_post" else "comment"]
                    if (operation=="original_post" and obj.get("submolt_name")==payload["submolt_name"]
                        or operation!="original_post" and obj.get("post_id")==destination["post_id"]
                        and "parent_id" in obj and obj["parent_id"]==payload.get("parent_id")):
                        remote_id=identifier(obj["id"])
                        status="PUBLISHED"
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                pass
            result={"binding":binding,"status":status,"remote_id":remote_id}
            self.ledger.append("publisher_receipt",result)
            return result
