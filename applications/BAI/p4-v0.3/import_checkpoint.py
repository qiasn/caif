"""Import a private P4.2 API snapshot into a new demo checkpoint."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from companion_server import CompanionApp


def migrate(source, destination):
    if destination.exists():
        raise ValueError("目的地已存在，原檔未變更。")
    if source.stat().st_mode & 0o077:
        raise ValueError("來源檔須為私人檔案。")
    data = json.loads(source.read_bytes())
    week = data["week"]
    if (data["running"] or data["mode"] not in ("fixture","LIVE") or data["simulation_only"] is not True
            or type(week) is not int or not 1 <= week <= 7
            or any(row["status"] == "running" for row in data["records"].values())):
        raise ValueError("來源必須是已暫停的 P4.2 虛構故事成品。")
    with closing(CompanionApp(live=data["mode"] == "LIVE", checkpoint=destination)) as app:
        if app.checkpoint_blocked:
            raise ValueError(app.checkpoint_message)
        if app.checkpoint.path.stat().st_size:
            raise ValueError("目的地已有進度，原檔未變更。")
        with app.memory.transaction():
            db = app.memory.db
            memory_week = max((min(4, int(k)) for k in data["records"]), default=0)
            db.execute("UPDATE journey_state SET week=?", (memory_week,))
            for table, key in (("memory", "memories"), ("audit", "audit")):
                columns = [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
                placeholders = ", ".join("?" for _ in columns)
                for row in sorted(data[key], key=lambda r: r["id"]):
                    db.execute(f"INSERT INTO {table} VALUES ({placeholders})", [row[k] for k in columns])
            for row in data["memories"]:
                db.execute("INSERT INTO temporal VALUES (?,?,?,?,?)", [row[k] for k in (
                    "id", "effective_at", "expires_at", "review_at", "revision_reason")])
        app.week = week
        app.records = {int(k):v for k,v in data["records"].items()}
        for entry in app.records.values():
            entry["imported_history"] = True
        app.permissions = [r for r in data["permissions"] if r["scope"] in ("respond", "follow_up")]
        app.storage_decisions = {r["memory_id"]:r for r in data["permissions"] if r["scope"] == "store"}
        contact = next((r for r in app.permissions if r["scope"] == "follow_up" and r["effective_week"] == 5), None)
        app.contact_choice = contact["status"] == "active" if contact else None
        app.counterfactual = data["counterfactual"]
        app.contrast_attempted = bool(app.counterfactual)
        app.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    migrate(args.source, args.destination)
