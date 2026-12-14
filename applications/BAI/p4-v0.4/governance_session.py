"""Read-only P4.2 migration and independent P4.3 checkpoint."""
from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
import stat
from tempfile import TemporaryDirectory

from governance import Resource, USE, SITUATION, MAX_MEMORY, MAX_TEXT, digest
from checkpoints import Checkpoint
from continuous_memory import event

SESSION_ID = "p4.3-week8-v1"


def import_memory(source, *, with_audit=False):
    source = Path(source).resolve()
    file = source.stat()
    if not stat.S_ISREG(file.st_mode) or file.st_uid != os.getuid() or file.st_mode & 0o077:
        raise ValueError("來源進度必須是本人的私人檔案。")
    with TemporaryDirectory() as folder:
        copy = Path(folder) / "readonly-copy.sqlite"
        copy.touch(mode=0o600)
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True)) as original:
            mode_row = original.execute("SELECT body FROM checkpoint WHERE id=1").fetchone()
            if not mode_row:
                raise ValueError("找不到 P4.2 進度。")
            mode = json.loads(mode_row[0])["mode"]
            if mode not in ("LIVE","fixture"):
                raise ValueError("無法確認來源模式。")
            with closing(sqlite3.connect(copy)) as local:
                original.backup(local)
        with closing(Checkpoint(copy)) as checked:
            data = checked.load(mode)
        if not data or data["week"] < 7:
            raise ValueError("請使用已達第七週的 P4.2 進度。")
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(data["memory"])
            db.row_factory = sqlite3.Row
            day = event(8)["date"]
            topics = ("budget","location","support","offers","feedback","response-3","search-status","travel-priority")
            rows = db.execute("""SELECT m.*, t.effective_at, t.expires_at, t.review_at
                FROM memory m JOIN temporal t ON t.memory_id=m.id
                WHERE m.week<8 AND m.subject='fictional-zhiming' ORDER BY m.week DESC, m.id DESC""")
            selected, audit = [], []
            for row in rows:
                reason = memory_reason(row, day, topics)
                if reason == "eligible" and len(selected) < MAX_MEMORY:
                    selected.append(dict(row))
                elif reason == "eligible":
                    reason = "budget"
                approved_once = db.execute("SELECT 1 FROM audit WHERE memory_id=? AND operation='approved'",
                                           (row["id"],)).fetchone() is not None
                audit.append({"id": f'MEM-{row["id"]}', "week": row["week"], "kind": row["kind"],
                              "status":row["status"], "expires_at":row["expires_at"],
                              "review_at":row["review_at"], "previously_approved":approved_once,
                              "reason":reason})
        imported = [Resource(f'MEM-{r["id"]}',"PERSONAL_MEMORY","P4.2 fictional session",r["topic"],
                         "fictional Zhih-Ming","user statement",r["kind"],
                         f'P4.2 W{r["week"]} · {r["source"]} · approved within fictional journey',
                         "1",digest(r["content"].encode()),"verified",(USE,),"local","approved",(),(SITUATION,),
                         personal=True,text=r["content"]) for r in selected]
        return (imported, audit) if with_audit else imported


def memory_reason(row, day, topics):
    if row["status"] != "active":
        return row["status"]
    if row["expires_at"] and row["expires_at"] <= day:
        return "expired"
    if row["review_at"] and row["review_at"] <= day:
        return "review_required"
    if row["effective_at"] > day:
        return "not_effective"
    if row["topic"] not in topics or row["kind"] == "reflection":
        return "irrelevant"
    if row["topic"] == "location" and row["kind"] != "correction":
        return "older_location"
    if not row["content"] or len(row["content"]) > MAX_TEXT:
        return "content_unavailable"
    return "eligible"


class Session(Checkpoint):
    def load_local(self, mode, context_hash, legacy_hash=None):
        if self.path.stat().st_size == 0:
            return None
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True)) as db:
            row = db.execute("SELECT body, hash FROM checkpoint WHERE id=1").fetchone()
        if not row or digest(row[0]) != row[1]:
            raise ValueError("P4.3 進度驗證失敗，原檔保留。")
        data = json.loads(row[0])
        if ((data.get("id"), data.get("mode")) != (SESSION_ID,mode)
                or data.get("context_hash") not in ({context_hash, legacy_hash} - {None})):
            raise ValueError("P4.3 模式或來源已變更。請使用新的進度檔。")
        return data["record"]

    def save_local(self, mode, context_hash, record):
        self.save(dict(id=SESSION_ID, mode=mode, context_hash=context_hash, record=record))
