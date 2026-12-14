"""Single fictional subject with explicit review and bounded retention."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat
from threading import RLock

JOURNEY = json.loads(Path(__file__).with_name("journey.json").read_text())
SUBJECT = "fictional-zhiming"
FEEDBACK = {"accepted": "志明表示可以採用本週的建議。",
            "rejected": "志明表示暫不採用本週的建議。",
            "corrected": "志明指出應先考量配偶的意願，再比較工作。"}
RELEVANCE = {1: (), 2: ("budget", "location"), 3: ("budget", "location", "support"),
             4: ("budget", "location", "support", "feedback")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS journey_state (id INTEGER PRIMARY KEY CHECK(id=1), week INTEGER NOT NULL);
INSERT OR IGNORE INTO journey_state VALUES (1,0);
CREATE TABLE IF NOT EXISTS memory (
 id INTEGER PRIMARY KEY, subject TEXT NOT NULL, week INTEGER NOT NULL, event_at TEXT NOT NULL,
 topic TEXT NOT NULL, kind TEXT NOT NULL, content TEXT, status TEXT NOT NULL, source TEXT NOT NULL,
 verification TEXT NOT NULL, scope TEXT NOT NULL, retention TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, replaces INTEGER REFERENCES memory(id)
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, memory_id INTEGER REFERENCES memory(id), week INTEGER NOT NULL,
 operation TEXT NOT NULL, at TEXT NOT NULL
);
"""

def now():
    return datetime.now(timezone.utc).isoformat()


class Memory:
    def __init__(self, database=None):
        self.file = None
        if database:
            descriptor = os.open(database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError("記憶檔須為本人擁有且僅本人可讀寫的檔案。")
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                os.close(descriptor)
                raise
            self.file = descriptor
        self.lock = RLock()
        self.db = sqlite3.connect(database or ":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA secure_delete=ON")
            self.db.executescript(SCHEMA)
            # Only explicitly approved content survives a service restart.
            rows = self.db.execute("SELECT id FROM memory WHERE status='pending'").fetchall()
            for row in rows:
                self._retire(row["id"], "expired")

    @contextmanager
    def transaction(self):
        with self.lock, self.db:
            yield

    def week(self):
        return self.db.execute("SELECT week FROM journey_state").fetchone()[0]

    def _audit(self, operation, identifier=None):
        self.db.execute("INSERT INTO audit(memory_id,week,operation,at) VALUES (?,?,?,?)",
                        (identifier, self.week(), operation, now()))

    def _propose(self, week, topic, kind, content, source):
        stamp = now()
        prior = self.db.execute("SELECT id FROM memory WHERE topic=? AND status='active'", (topic,)).fetchone()
        item = self.db.execute("""INSERT INTO memory(subject,week,event_at,topic,kind,content,status,source,
            verification,scope,retention,created_at,updated_at,replaces)
            VALUES (?,?,?,?,?,?,'pending',?,?,'本機虛構故事・後續相關週次','保留到撤回或清除',?,?,?)""",
            (SUBJECT, week, JOURNEY[week-1]["date"], topic, kind, content, source,
             "代理反思，非個人事實" if kind == "reflection" else "虛構當事人陳述", stamp, stamp,
             prior["id"] if prior else None)).lastrowid
        self._audit("proposed", item)

    def advance(self, week):
        with self.transaction():
            if type(week) is not int or not 1 <= week <= 4 or week != self.week() + 1:
                raise ValueError("請依週次前進；重看請使用紀錄。")
            rows = self.db.execute("SELECT id FROM memory WHERE status='pending'").fetchall()
            for row in rows:
                self._retire(row["id"], "expired")
            self.db.execute("UPDATE journey_state SET week=?", (week,))
            selected = self.retrieve(week)
            for topic, kind, content in JOURNEY[week-1]["candidates"]:
                self._propose(week, topic, kind, content, "故事當事人")
            self._audit("week_started")
            return selected

    def reflection(self, week, action, principles, mode):
        with self.transaction():
            if self.week() != week:
                return
            codes = "、".join(principles) or "未引用"
            # Only allowlisted action labels and validated principle IDs enter this candidate.
            body = f'曾建議「{action}」；參考原則：{codes}。仍須確認：{JOURNEY[week-1]["unknown"]} 回饋狀態：尚未確認，請查看獨立回饋紀錄。下次重新核對各人的優先順序；勿假定配偶同意。'
            self._propose(week, f"review-{week}", "reflection", body, f"M {mode} 提案的結構化反思")

    def feedback(self, choice):
        with self.transaction():
            week = self.week()
            if week == 0 or choice not in FEEDBACK or (choice == "corrected" and week != 3):
                raise ValueError("本週無法記錄此項回饋。")
            topic = f"response-{week}"
            previous = self.db.execute("SELECT id FROM memory WHERE topic=? AND status='pending'", (topic,)).fetchone()
            if previous:
                self._retire(previous["id"], "superseded")
            self._propose(week, topic, "feedback", FEEDBACK[choice], "使用者選定的虛構回饋")

    def _retire(self, identifier, status):
        self.db.execute("UPDATE memory SET status=?, content=NULL, updated_at=? WHERE id=?",
                        (status, now(), identifier))
        self._audit(status, identifier)

    def review(self, identifier, operation):
        with self.transaction():
            row = self.db.execute("SELECT * FROM memory WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("找不到記憶。")
            status = row["status"]
            if operation == "revoke" and status == "active":
                self._retire(identifier, "revoked")
            elif operation in ("approve", "reject") and status == "pending" and row["week"] == self.week():
                if operation == "reject":
                    self._retire(identifier, "rejected")
                    return
                if row["replaces"] is not None:
                    current = self.db.execute("SELECT status FROM memory WHERE id=?", (row["replaces"],)).fetchone()
                    if current["status"] == "active":
                        self._retire(row["replaces"], "superseded")
                self.db.execute("UPDATE memory SET status='active', updated_at=? WHERE id=?", (now(), identifier))
                self._audit("approved", identifier)
            else:
                raise ValueError("此記憶目前無法執行這項操作。")

    def retrieve(self, week):
        # A newer explicit priority prevents older contrary context even before the
        # user approves storing the correction for future turns.
        corrected = {"location"} if week >= 3 else set()
        with self.lock:
            rows = self.db.execute("""SELECT * FROM memory
                WHERE subject=? AND status='active' AND week < ? ORDER BY week,id""", (SUBJECT, week))
            return [dict(row) for row in rows
                    if ((row["topic"] in RELEVANCE[week] or row["topic"].startswith("response-")) and
                        (row["topic"] not in corrected or row["kind"] == "correction"))
                    or (row["kind"] == "reflection" and row["week"] == week-1)]

    def state(self):
        with self.lock:
            return dict(week=self.week(), memories=[dict(r) for r in self.db.execute("SELECT * FROM memory ORDER BY id")],
                        audit=[dict(r) for r in self.db.execute("SELECT * FROM audit ORDER BY id")])

    def clear(self, reset=False):
        with self.transaction():
            for row in self.db.execute("SELECT id FROM memory WHERE status IN ('active','pending')").fetchall():
                self._retire(row["id"], "cleared")
            self._audit("reset" if reset else "clear")
            if reset:
                self.db.execute("UPDATE journey_state SET week=0")

    def close(self):
        self.db.close()
        if self.file is not None:
            os.close(self.file)
