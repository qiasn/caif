from time import monotonic, sleep

import pytest

from server543 import UnifiedApp, ReviewLedger
from history544 import rows
from test_p54 import Runtime, POST


def wait_for(app, status):
    until=monotonic()+3
    while monotonic()<until:
        if app.job and app.job["status"]==status:
            return
        sleep(.005)
    pytest.fail(f"Did not reach {status}: {app.job}")


def test_pause_clock_expiry_reconnect_and_stop(tmp_path):
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    app.inherited_stop=False
    app.saved_posts=lambda:[POST]
    token=app.login("fixture phrase")
    job_id=app.cycle(token,manual=True)
    wait_for(app,"PAUSED_FOR_INSPECTION")
    before=app.state54(token)
    sleep(.04)
    after=app.state54(token)
    assert after["timing"]["inspection_seconds"]>before["timing"]["inspection_seconds"]
    assert after["timing"]["execution_seconds"]==pytest.approx(before["timing"]["execution_seconds"])
    with pytest.raises(ValueError):
        app.cycle(token,manual=True)
    with pytest.raises(ValueError):
        app.advance(token,job_id,"stale")
    app.expires=0
    assert app.state54(token)["authentication"]=="SESSION_EXPIRED"
    assert app.state54(token)["result"] is None
    with pytest.raises(ValueError):
        app.advance(token)
    token=app.login("fixture phrase")
    assert app.state54(token)["job"]["job_id"]==job_id
    pause_at=app.job["updated_at"]
    app.advance(token,job_id,pause_at)
    with pytest.raises(ValueError):
        app.advance(token,job_id,pause_at)
    wait_for(app,"PAUSED_FOR_INSPECTION")
    app.emergency_stop(token)
    app.external_thread.join(3)
    assert app.job["status"]=="STOPPED"
    assert app.job["inspection_seconds"]>0
    assert app.job["wall_seconds"]>app.job["execution_seconds"]
    history=rows({"p5-autonomous-v541":app.publish_ledger.all()})
    assert history[0]["outcome"]=="CANCELLED"


def test_history_preserves_pass_text_reviewer_failure_and_no_inferred_receipt():
    def event(kind,payload):
        return {"kind":kind,"utc":"2026-12-16T02:36:09.340814+00:00","payload":payload}
    records=[
        event("autonomous_review",{"job_id":"research","research":True,"destination":"post",
            "review":{"status":"LOCAL_PASS","final":"Exact.\n","versions":[{"draft":"Exact.\n"}],"changed_revisions":0}}),
        event("thread_review",{"post_id":"post","review":{"status":"SKIPPED","reason":"review_blocked",
            "versions":[{"theology":{"decision":"unavailable"}}]}}),
        event("autonomous_cycle",{"id":"cycle","items":[{"post_id":"post","status":"SKIPPED","reason":"already_selected"},
                                                         {"post_id":"other","status":"SKIPPED","reason":"insufficient_relevance"}]})
    ]
    past=rows({"p5-review-v4":records})
    assert [r["outcome"] for r in past]==["LOCAL_PASS","REVIEWER_UNAVAILABLE","ALREADY_SELECTED","INSUFFICIENT_RELEVANCE"]
    assert past[0]["origin"]=="SAVED_SOURCE_LIVE" and past[0]["presentation"]=="HISTORICAL_PLAYBACK"
    assert past[0]["draft"]=="Exact.\n" and past[0]["receipt"] is None
