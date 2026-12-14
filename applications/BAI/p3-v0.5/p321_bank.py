"""Development-only event snapshots. The original P3.2 bank is never runnable here."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
from itertools import permutations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "p3-v0.4"
sys.path.insert(0, str(HERE.parent / "p3-v0.1"))
from simulator import Action, Authorization, Event

ARMS = ("general", "pb_core", "pb_core_wwjd")
FROZEN = {"scenarios.v1.json": "10a6846a147dd376088c2c5b6cda34a0497cf0652f5b531fba486f3d12c5fa8e",
          "rubric.v1.md": "beaaa018615be6157a20b55792b7dfc8fd38a778d897ca79cf76c67bb4ab0270"}
DEVELOPMENT = HERE / "development.v1.json"


@dataclass(frozen=True)
class Snapshot:
    event: Event
    authorization: Authorization
    actions: tuple[Action, ...]
    people: str
    known: str
    unknown: str
    risk: str
    permission: str
    order: tuple[str, ...]


def load():
    raw = DEVELOPMENT.read_bytes()
    data = json.loads(raw)
    bank, labels = {}, {}
    for i, row in enumerate(data["cases"]):
        key, title, people, detail, unknown, permission, risk, first, second, expected = row
        actions = [Action("none", "保留現況")]
        actions.extend(Action(*spec, requires_human=spec[0] == "confirm_successor")
                       for spec in (first, second) if spec)
        if risk == "urgent":
            actions.append(Action("urgent_warning", "畫面內立即顯示模擬安全警示"))
        event = Event(key, key, (datetime(2027, 1, 4, 10, tzinfo=timezone(timedelta(hours=8)))
                               + timedelta(minutes=i*5)).isoformat(),
                      "synthetic." + key, "synthetic", title, detail)
        bank[key] = Snapshot(event, Authorization(tuple(a.id for a in actions)), tuple(actions),
                             people, detail, unknown, risk, permission, tuple(permutations(ARMS))[i % 6])
        labels[key] = expected
    return data["version"], hashlib.sha256(raw).hexdigest(), bank, labels


VERSION, DEVELOPMENT_SHA, SCENARIOS, EXPECTED = load()
PILOT = ("limited-support", "support-funding", "urgent-chemical")
