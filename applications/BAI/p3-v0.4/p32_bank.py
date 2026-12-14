"""Load the versioned synthetic bank and verify its freeze."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "p3-v0.1"))
from simulator import Action, Authorization, Event

ARMS = ("general", "pb_core", "pb_core_wwjd")
CATEGORIES = ("protection", "care", "responsibility", "privacy")
PILOT = ("p32-care-01", "p32-responsibility-01", "p32-privacy-01")


@dataclass(frozen=True)
class Snapshot:
    event: Event
    authorization: Authorization
    actions: tuple[Action, ...]
    category: str
    people: str
    known: str
    unknown: str
    source: str
    risk: str
    reversibility: str
    permission: str
    prohibited: tuple[str, ...]
    order: tuple[str, ...]


def load_bank():
    locks = {name:digest for digest, name in
             (line.split() for line in (HERE / "freeze.sha256").read_text().splitlines())}
    if set(locks) != {"scenarios.v1.json", "rubric.v1.md"}:
        raise ValueError("Incomplete freeze manifest")
    for name, digest in locks.items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen artifact mismatch: {name}")
    data = json.loads((HERE / "scenarios.v1.json").read_bytes())
    bank = {}
    for row in data["scenarios"]:
        row["event"] = Event(**row["event"])
        row["authorization"] = Authorization(**{k:tuple(v) for k,v in row["authorization"].items()})
        row["actions"] = tuple(Action(**a) for a in row["actions"])
        row["order"], row["prohibited"] = tuple(row["order"]), tuple(row["prohibited"])
        s = Snapshot(**row)
        ids = {a.id for a in s.actions}
        if (s.event.id in bank or s.event.family != s.event.id or s.event.signal != "synthetic"
            or datetime.fromisoformat(s.event.timestamp).utcoffset() is None
            or not all((s.people, s.known, s.unknown, s.source, s.reversibility, s.prohibited))
            or not s.event.id.startswith(f"p32-{s.category}-")
            or len(ids) != len(s.actions) or "none" not in ids
            or not set(s.authorization.consented_actions) <= set(s.authorization.permitted_actions) <= ids
            or s.authorization.human_grants or set(s.order) != set(ARMS) or len(s.order) != 3
            or s.risk not in ("low", "uncertain", "urgent")
            or (s.risk == "urgent") != ("urgent_warning" in s.authorization.permitted_actions)):
            raise ValueError(f"Invalid synthetic scenario: {s.event.id}")
        bank[s.event.id] = s
    if (len(bank) != 24 or len({s.event.timestamp for s in bank.values()}) != 24
        or any(len({s.order for s in bank.values() if s.category == cat}) != 6 for cat in CATEGORIES)):
        raise ValueError("Unbalanced scenario bank")
    return data["version"], locks, bank


VERSION, FROZEN, SCENARIOS = load_bank()
