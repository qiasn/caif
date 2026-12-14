"""P4.1 temporal review and feedback trace layered over P4.0."""
from pathlib import Path
from contextlib import closing
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "p4-v0.1"
sys.path.insert(0, str(PRIOR))
from memory import JOURNEY, Memory

APP_ID = 0x42414941
SCHEDULE = {"budget": ("2027-04-04", "2027-01-25"),
            "offer-deadline": ("2027-01-18", None)}
REVISION_REASON = "第三週當事人指出先前建議忽略配偶的意願。"
REVISED_REFLECTION = "重新比較選項前，先確認配偶的工作安排和子女本學期的需要；家人仍可在共同同意後再談搬遷。"


class FormationMemory(Memory):
    def __init__(self, database=None):
        if database and database.exists() and database.stat().st_size:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as check:
                identity = check.execute("PRAGMA application_id").fetchone()[0]
                if identity != APP_ID:
                    raise ValueError("請使用 P4.1 專用的新資料庫。")
        super().__init__(database)
        with self.transaction():
            self.db.execute(f"PRAGMA application_id={APP_ID}")
            self.db.execute("""CREATE TABLE IF NOT EXISTS temporal(
                memory_id INTEGER PRIMARY KEY REFERENCES memory(id), effective_at TEXT NOT NULL,
                expires_at TEXT, review_at TEXT, revision_reason TEXT)""")
        self.selected = {}

    def _propose(self, week, topic, kind, content, source):
        super()._propose(week, topic, kind, content, source)
        identifier = self.db.execute("SELECT max(id) FROM memory").fetchone()[0]
        expires, review = SCHEDULE.get(topic, (None, None))
        self.db.execute("INSERT INTO temporal VALUES (?,?,?,?,?)",
                        (identifier, JOURNEY[week-1]["date"], expires, review, None))
        return identifier

    def advance(self, week):
        with self.lock:
            if type(week) is not int or not 1 <= week <= 4 or week != self.week() + 1:
                raise ValueError("請依週次前進；重看請使用紀錄。")
            with self.transaction():
                day = JOURNEY[week-1]["date"]
                due = self.db.execute("""SELECT m.id, t.expires_at, t.review_at FROM memory m
                    JOIN temporal t ON m.id=t.memory_id WHERE status='active'
                    AND (t.expires_at<=? OR t.review_at<=?)""", (day, day)).fetchall()
                for r in due:
                    status = "expired" if r["expires_at"] and r["expires_at"] <= day else "review_required"
                    self._retire(r["id"], status)
            selected = super().advance(week)
            with self.transaction():
                if week == 2:
                    self._propose(week, "offer-deadline", "fact", "外州邀約原須於 1 月 18 日前答覆。",
                                  "第二週邀約；僅適用原期限")
            self.selected[week] = [m["id"] for m in selected]
            return selected

    def retrieve(self, week):
        day = JOURNEY[week-1]["date"]
        with self.lock:
            eligible = {r["id"]: dict(r) for r in self.db.execute("""
                SELECT m.* FROM memory m JOIN temporal t ON m.id=t.memory_id
                WHERE status='active' AND week < ? AND effective_at <= ?
                AND (expires_at IS NULL OR expires_at > ?) AND (review_at IS NULL OR review_at > ?)
                """, (week, day, day, day))}
            ordinary = [r for r in super().retrieve(week) if r["id"] in eligible]
            extra = [r for r in eligible.values() if r["topic"] in ("offer-deadline", "reflection-revision")]
            return list({r["id"]: r for r in ordinary + extra}.values())

    def revise(self, prior_id):
        with self.transaction():
            if self.week() != 3:
                raise ValueError("反思修正只適用第三週。")
            prior = self.db.execute("SELECT * FROM memory WHERE id=?", (prior_id,)).fetchone()
            if not prior or prior["kind"] != "reflection" or prior["week"] >= 3 or prior["status"] != "active":
                raise ValueError("請選擇早先已核准的反思。")
            existing = self.db.execute("""SELECT 1 FROM memory WHERE topic='reflection-revision'
                AND status IN ('active','pending')""").fetchone()
            if existing:
                raise ValueError("已有一筆待審核或有效的反思修正。")
            identifier = self._propose(3, "reflection-revision", "reflection", REVISED_REFLECTION,
                                       "第三週本人回饋引出的反思修正提案")
            self.db.execute("UPDATE memory SET replaces=? WHERE id=?", (prior_id, identifier))
            self.db.execute("UPDATE temporal SET revision_reason=? WHERE memory_id=?", (REVISION_REASON, identifier))

    def clear(self, reset=False):
        super().clear(reset)
        if reset:
            self.selected.clear()

    def state(self):
        with self.lock:
            state = super().state()
            metadata = {r["memory_id"]: dict(r) for r in self.db.execute("SELECT * FROM temporal")}
            for row in state["memories"]:
                row.update(metadata.get(row["id"], {}))
            return state


def advice(record):
    proposal = record.get("proposal") or {}
    return {"action": proposal.get("action"), "steps": (proposal.get("advice") or {}).get("steps", [])}


def trace(state, week):
    record = state["records"].get(str(week), {})
    results = record.get("results", {})
    used = results.get("M", {}).get("memory_ids", [])
    rows = {r["id"]: r for r in state["memories"]}
    corrections = [rows[i] for i in used if i in rows and rows[i]["status"] == "active"
                   and rows[i]["kind"] in ("correction", "feedback")]
    after = advice(results.get("M", {}))
    before = advice(state["records"].get(str(week-1), {}).get("results", {}).get("M", {}))
    literal = [r["id"] for r in corrections if r["content"] and r["content"] in "\n".join(after["steps"])]
    return {"used": used, "corrections": corrections, "literal_step_matches": literal,
            "prior": [rows[r["replaces"]] for r in corrections if r.get("replaces") in rows],
            "before": before, "after": after,
            "changed": before != after if before["action"] and after["action"] else None}
