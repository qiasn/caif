"""Optional P4.3.1 adapter. Prior inference and authorization remain unchanged."""
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"p4-v0.4"))
from governance import Resource, SITUATION, USE
from governance_session import import_memory
from knowledge_server import App
from checkpoints import Checkpoint, digest, encode
from continuous_memory import event

from retrieval import Query, retrieve, VERSION


FEATURES = {"budget":("income",),"location":("relocation","family_work"),"feedback":("family_work",),
            "response-3":("family_work",),"support":("family_work","relocation"),"offers":("relocation","income"),
            "search-status":("income",),"travel-priority":("family_work","relocation"),
            "new-offer":("relocation",)}


def week_eight(source):
    source = Path(source).resolve()
    previous, prior_audit = import_memory(source,with_audit=True)
    # Work from a consistent, private SQLite copy; never write the source.
    with TemporaryDirectory() as d:
        copy = Path(d)/"memory.sqlite"
        copy.touch(mode=0o600)
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as a, closing(sqlite3.connect(copy)) as b:
            a.backup(b)
        with closing(Checkpoint(copy)) as c:
            try:
                original = c.load("LIVE")
            except ValueError:
                original = c.load("fixture")
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(original["memory"])
            db.row_factory = sqlite3.Row
            rows = db.execute("""SELECT m.*,t.effective_at,t.expires_at,t.review_at
                FROM memory m JOIN temporal t ON t.memory_id=m.id WHERE subject='fictional-zhiming'""").fetchall()
    day = event(8)["date"]
    rows = [dict(r) for r in rows if r["week"] < 8]
    q = Query("W8","fictional-zhiming","career-family",("relocation","family_work","income"),"advisory",day)
    records = [dict(id=f'MEM-{r["id"]}', subject=r["subject"], domain=q.domain if r["topic"] in FEATURES else "other",
                    topic=r["topic"], kind=r["kind"], features=FEATURES.get(r["topic"],()),
                    consent=["advisory"] if r["status"]=="active" else [],
                    text=r["content"], provenance=f'P4.2 W{r["week"]} · {r["source"]} · approved within fictional journey',
                    sequence=r["id"], effective_at=r["effective_at"], expires_at=r["expires_at"],
                    review_at=r["review_at"], status=r["status"]) for r in rows]
    # Latest verified scenario statements withhold stale assumptions even before storage approval.
    by_id = {r["id"]:r for r in records}
    for r in records:
        if r["topic"] == "new-offer" or r["topic"] == "location" and r["kind"] != "correction":
            if r["status"] == "active":
                r["status"] = "overridden_by_current_facts"
        if r["kind"] == "reflection" and r["status"] == "active":
            r["status"] = "out_of_p43_scope"
    analyses = {method:retrieve(records,q,method) for method in "AC"}
    analyses["B"] = {"ids":[r.id for r in previous],
        "selected":[dict(id=r.id,description=r.text,reason="原 P4.3 情境篩選與日期排序") for r in previous],
        "exclusions":{r["id"]:r["reason"] for r in prior_audit if r["reason"] != "eligible"}}
    resources = [Resource(identifier,"PERSONAL_MEMORY","P4.2 fictional session",r["topic"],"fictional Zhih-Ming",
                  "user statement",r["kind"],r["provenance"],"1",digest(r["text"].encode()),"verified",
                  (USE,),"local","approved",(),(SITUATION,),personal=True,text=r["text"])
                 for identifier in analyses["C"]["ids"] if (r:=by_id[identifier])]
    return resources,analyses


class SalienceApp(App):
    def __init__(self, live=False, source=None):
        super().__init__(live=live)
        self.memory,self.analyses = week_eight(source) if source else ([], {})

    def state(self):
        data = super().state()
        data["retrieval_comparison"] = self.analyses
        data["retrieval_version"] = VERSION
        data["memory_count"] = len(self.memory)
        data["application_version"] = "P4.3.1"
        data["result_storage"] = "session" if data["record"] else None
        return data
