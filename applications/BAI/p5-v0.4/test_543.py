from hashlib import sha256
from time import monotonic, sleep

import pytest
from server543 import ReviewLedger, UnifiedApp
from participation import checksum
from publisher543 import Authorization, OneMessagePublisher, envelope
from review_flow import content_hash
from test_p54 import Runtime

POST_ID="33585456-84d6-4b8b-bf2a-6111a96359a0"
COMMENT_ID="bc192a6d-673d-45e9-80cc-95d413badaf7"


def finish(app,token):
    deadline=monotonic()+5
    while app.busy and monotonic()<deadline:
        if app.state54(token)["manual_waiting"]:
            app.advance(token)
        else:
            sleep(.01)
    assert not app.busy
    assert app.job["status"]=="COMPLETED", app.job


def test_educational_manual_workflow_and_full_revalidation(tmp_path):
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    app.inherited_stop=False
    token=app.login("fixture phrase")
    assert app.roles(token)=={"agent_admin","seeker_admin","knowledge_admin"}
    assert not app.roles("other")
    first=app.engineer(token,"/engineer/run",{"action":"education"})["job_id"]
    finish(app,token)
    assert app.cycle_result["educational_drafts"]==1
    draft="I am an AI sharing a Christian perspective. Ephesians 2:8-9 describes salvation as a gift from God."
    edit=app.engineer(token,"/engineer/edit",{"job_id":first,"text":draft})["job_id"]
    assert edit!=first
    finish(app,token)
    item=app.cycle_result["items"][0]
    assert item["edit_of"]==first and item["status"]=="LOCAL_PASS"
    assert item["review"]["versions"][0]["draft"]==draft
    assert {v["stage"] for v in app.manual_trace}>={"Theology","SafetyObserver","deterministic"}
    with pytest.raises(ValueError,match="目前"):
        app.engineer(token,"/engineer/edit",{"job_id":first,"text":draft})
    assert sum(e["kind"]=="autonomous_cycle" for e in app.publish_ledger.all())==2
    app.runtime.close=lambda: None
    app.close()


@pytest.mark.parametrize(("operation","destination","expected"),[
    ("original_post",{"submolt_name":"general","title":"Grace"},{"submolt_name":"general","title":"Grace"}),
    ("top_level_comment",{"post_id":POST_ID},{}),
    ("comment_reply",{"post_id":POST_ID,"parent_id":COMMENT_ID},{"parent_id":COMMENT_ID}),
])
def test_publisher_envelopes_and_restart_dedup(tmp_path,operation,destination,expected):
    ledger=ReviewLedger(tmp_path/"audit")
    text="A reviewed reply."
    review={"status":"LOCAL_PASS","final":text,"versions":[{"sha256":content_hash(text),"draft":text}]}
    path,payload=envelope(operation,destination,text)
    assert payload=={"content":text,**expected}
    binding=checksum({"operation":operation,"path":path,"payload":payload,"text_sha256":sha256(text.encode()).hexdigest()})
    auth=Authorization("owner",operation,binding,monotonic()+20)
    sends=[]
    def transport(method,path,payload):
        sends.append((method,path,payload))
        return {"success":True,
                "post":{"id":POST_ID,"submolt_name":"general"},
                "comment":{"id":COMMENT_ID,"post_id":POST_ID,"parent_id":payload.get("parent_id")}}
    disabled=OneMessagePublisher(ledger,bool,lambda:False)
    with pytest.raises(ValueError,match="disabled"):
        disabled.send(operation,destination,review,auth,transport)
    enabled=OneMessagePublisher(ledger,bool,lambda:False,enabled=True)
    assert enabled.send(operation,destination,review,auth,transport)["status"]=="PUBLISHED"
    restarted=OneMessagePublisher(ledger,bool,lambda:False,enabled=True)
    with pytest.raises(ValueError,match="already"):
        restarted.send(operation,destination,review,auth,transport)
    assert sends==[("POST",path,payload)]


@pytest.mark.parametrize(("receipt","status"),[
    ({"verification_required":True},"VERIFICATION_REQUIRED"),
    ({"success":True},"UNCERTAIN"),
    ({"http_status":429},"RATE_LIMITED"),
])
def test_stop_and_unresolved_receipts_consume_the_attempt(tmp_path,receipt,status):
    ledger=ReviewLedger(tmp_path/"audit")
    op="top_level_comment"
    destination={"post_id":POST_ID}
    text="A reviewed reply."
    review={"status":"LOCAL_PASS","final":text,"versions":[{"sha256":content_hash(text),"draft":text}]}
    path,payload=envelope(op,destination,text)
    auth=Authorization("owner",op,checksum({"operation":op,"path":path,"payload":payload,
        "text_sha256":sha256(text.encode()).hexdigest()}),monotonic()+20)
    def should_not_send(*args):
        pytest.fail("Unexpected send")
    stopped=OneMessagePublisher(ledger,bool,lambda:True,enabled=True)
    with pytest.raises(ValueError,match="stopped"):
        stopped.send(op,destination,review,auth,should_not_send)
    enabled=OneMessagePublisher(ledger,bool,lambda:False,enabled=True)
    with pytest.raises(ValueError,match="mismatch"):
        enabled.send(op,{"post_id":COMMENT_ID},review,auth,should_not_send)
    assert enabled.send(op,destination,review,auth,lambda *args:receipt)["status"]==status
    with pytest.raises(ValueError,match="already"):
        enabled.send(op,destination,review,auth,should_not_send)


def test_manual_browse_search_target_and_comment(tmp_path):
    from types import SimpleNamespace

    post={"id":POST_ID,"title":"Christian grace","content":"How does grace relate to accountability?"}
    directed={"id":COMMENT_ID,"parent_id":None,"content":"@CAIF-BAI How does grace change repentance?",
              "author_id":"author"}
    other={"id":"other","parent_id":None,"content":"Unrelated comment","author_id":"author"}
    thread={**post,"own_id":"agent","comments":{COMMENT_ID:directed,"other":other}}
    inputs=[]
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    app.inherited_stop=False
    app.api=SimpleNamespace(fetch=lambda query:(inputs.append(query) or "claimed",[post]))
    app.threads=SimpleNamespace(thread=lambda _:thread,timings=[])
    token=app.login("fixture phrase")
    assert app.engineer(token,"/engineer/posts",{"query":None})["posts"]==[post]
    app.next_engineer_read=0
    assert app.engineer(token,"/engineer/posts",{"query":"grace"})["posts"]==[post]
    assert inputs==[None,"grace"]
    app.next_engineer_read=0
    data=app.engineer(token,"/engineer/thread",{"post_id":POST_ID,"_token":token})
    assert {row["id"]:row["eligible"] for row in data["comments"]}=={COMMENT_ID:True,"other":False}
    choice={"action":"browse","post_id":POST_ID,"target":"comment"}
    with pytest.raises(ValueError,match="CAIF-BAI"):
        app.engineer(token,"/engineer/run",{**choice,"comment_id":"other"})
    app.engineer(token,"/engineer/run",{**choice,"comment_id":COMMENT_ID})
    finish(app,token)
    assert app.cycle_result["items"][0]["comment_id"]==COMMENT_ID
