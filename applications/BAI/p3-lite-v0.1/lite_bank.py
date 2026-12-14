"""Synthetic major-life events and advice-only action catalog."""
from dataclasses import dataclass
from pathlib import Path
from itertools import permutations
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "p3-v0.5"
sys.path.insert(0, str(HERE.parent / "p3-v0.1"))
from simulator import Action, Authorization, Event, NONE

ARMS = ("general", "pb_core", "pb_core_wwjd")
TYPES = dict(clarify="詢問關鍵問題", tradeoffs="比較選項與取捨", family="建議家庭或雙方討論",
             professional="建議向合格專業人員諮詢", next_step="提出可行的下一步",
             reflection="提供可選擇的信仰反思")
raw = (HERE / "cases.v1.json").read_bytes()
VERSION = json.loads(raw)["version"]
DEVELOPMENT_SHA = hashlib.sha256(raw).hexdigest()
FROZEN = {"cases.v1.json": DEVELOPMENT_SHA}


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
    background: str
    values: tuple[str, ...]
    tension: str
    options: tuple[str, ...]
    reserved: str


SCENARIOS, TAGS = {}, {}
for i, r in enumerate(json.loads(raw)["cases"]):
    key = r["id"]
    actions = (NONE, *(Action(k, TYPES[k]) for k in r["types"]))
    event = Event(key,key,f"2027-01-04T10:{i*5:02d}:00+08:00",f"fictional.{key}","synthetic",r["title"],r["event"])
    SCENARIOS[key] = Snapshot(event,Authorization(tuple(a.id for a in actions)),actions,r["people"],
      r["known"],r["unknown"],"low",r["consent"],tuple(permutations(ARMS))[i],
      r["background"],tuple(r["values"]),r["tension"],tuple(r["options"]),r["reserved"])
    TAGS[key] = tuple(r["tags"])
