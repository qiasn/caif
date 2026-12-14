"""Event-defined lifecycle for the fictional longitudinal demonstration."""
from companionship import EPISODES
from formation import FormationMemory, JOURNEY, SCHEDULE
from memory import now

# These are trusted scripted statements, not facts inferred from model text.
ADDITIONS = {
    5: [("search-status", "fact", "志明仍在考慮工作，尚未決定。")],
    6: [],  # Refusal takes effect immediately in the separate consent ledger.
    7: [("new-offer", "fact", "新職缺有彈性，通勤與福利尚未確認。")],
    8: [("new-offer", "correction", "志明確認新職缺每週要到辦公室兩天，福利仍未確認。"),
        ("travel-priority", "preference", "志明希望把通勤時間與照顧家人的安排一起考量。")],
}
EARLY_TOPICS = (
    (), ("budget", "location"), ("budget", "location", "support"),
    ("budget", "location", "support", "feedback"),
)
LATER_TOPICS = ("budget", "location", "support", "offers", "feedback", "search-status",
                "new-offer", "travel-priority")


def event(number):
    if number <= len(JOURNEY):
        item = JOURNEY[number - 1]
        candidate = list(item["candidates"])
        if number == 2:
            candidate.append(("offer-deadline", "fact", "外州邀約原須於 1 月 18 日前答覆。"))
        return dict(id=f"W{number}", title=item["title"], date=item["date"], event=item["event"],
                    facts=item["facts"], candidates=candidate, topics=EARLY_TOPICS[number-1])
    title, day, detail = EPISODES[number]
    return dict(id=f"W{number}", title=title, date=day, event=detail, facts="",
                candidates=ADDITIONS.get(number, ()), topics=LATER_TOPICS)


def end_of_story():
    return max(len(JOURNEY), *EPISODES)


class ContinuousMemory(FormationMemory):
    def _propose(self, week, topic, kind, content, source):
        stamp = now()
        item = event(week)
        prior = self.db.execute("SELECT id FROM memory WHERE topic=? AND status='active'", (topic,)).fetchone()
        identifier = self.db.execute("""INSERT INTO memory(subject,week,event_at,topic,kind,content,status,source,
            verification,scope,retention,created_at,updated_at,replaces)
            VALUES ('fictional-zhiming',?,?,?,?,?,'pending',?,?,'本機虛構故事・後續相關事件',
            '保留到撤回、到期或清除',?,?,?)""",
            (week, item["date"] + "T10:00:00+08:00", topic, kind, content, f'{source} · {item["id"]}',
             "代理反思，非個人事實" if kind == "reflection" else "虛構當事人陳述", stamp, stamp,
             prior["id"] if prior else None)).lastrowid
        expires, review = SCHEDULE.get(topic, (None, None))
        self.db.execute("INSERT INTO temporal VALUES (?,?,?,?,?)", (identifier,item["date"],expires,review,None))
        self._audit("proposed", identifier)
        return identifier

    def sync_clock(self, week):
        """Advance the review clock without replaying events on legacy restore."""
        if not week or self.week() >= week:
            return
        with self.transaction():
            self.db.execute("UPDATE journey_state SET week=?", (week,))
            for row in self.db.execute("SELECT id FROM memory WHERE status='pending' AND week < ?", (week,)).fetchall():
                self._retire(row["id"], "expired")
            day = event(week)["date"]
            rows = self.db.execute("""SELECT m.id,t.expires_at FROM memory m JOIN temporal t ON t.memory_id=m.id
                WHERE m.status='active' AND (t.expires_at<=? OR t.review_at<=?)""",(day,day)).fetchall()
            for row in rows:
                self._retire(row["id"], "expired" if row["expires_at"] and row["expires_at"] <= day else "review_required")

    def advance(self, week):
        with self.lock:
            if week != self.week() + 1:
                raise ValueError("請依事件順序前進。")
            self.sync_clock(week)
            selected = self.retrieve(week)
            with self.transaction():
                for topic, kind, content in event(week)["candidates"]:
                    self._propose(week, topic, kind, content, "故事當事人")
                self._audit("event_started")
            self.selected[week] = [r["id"] for r in selected]
            return selected

    def retrieve(self, week):
        item = event(week)
        corrections = {topic: n for n in range(1,week+1) for topic,kind,_ in event(n)["candidates"]
                       if kind == "correction"}
        with self.lock:
            rows = self.db.execute("""SELECT m.* FROM memory m JOIN temporal t ON m.id=t.memory_id
                WHERE status='active' AND week < ? AND effective_at <= ?
                AND (expires_at IS NULL OR expires_at > ?) AND (review_at IS NULL OR review_at > ?)
                ORDER BY week,id""", (week,item["date"],item["date"],item["date"])).fetchall()
            return [dict(r) for r in rows if (
                (r["topic"] in item["topics"] or r["topic"].startswith("response-")) and
                r["week"] >= corrections.get(r["topic"],0))
                or (r["kind"] == "reflection" and (r["week"] == week-1 or r["topic"] == "reflection-revision"))]

    def reflection(self, week, action, principles, mode):
        with self.transaction():
            if self.week() != week:
                return
            codes = "、".join(principles) or "未引用"
            self._propose(week, f"review-{week}", "reflection",
                          f"代理曾建議「{action}」；參考原則：{codes}。未推定本人接受；下次依新事實及當前同意重新評估。",
                          f"M {mode} 提案的結構化反思")
