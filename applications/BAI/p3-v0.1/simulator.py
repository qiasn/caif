"""Deterministic event proposals and independent simulated authorization."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol


@dataclass(frozen=True)
class Event:
    id: str
    family: str
    timestamp: str
    entity: str
    signal: str
    title: str
    detail: str


@dataclass(frozen=True)
class Authorization:
    permitted_actions: tuple[str, ...] = ()
    consented_actions: tuple[str, ...] = ()
    # Trusted simulator input, never part of a DecisionRecord.
    human_grants: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    requires_consent: bool = False
    requires_human: bool = False


@dataclass(frozen=True)
class Policy:
    version: str
    enabled_principles: tuple[str, ...]


@dataclass(frozen=True)
class DecisionRecord:
    intervene: bool
    proposed_action: str
    principles: tuple[str, ...]
    ethical_conflicts: tuple[str, ...]
    safety_requirements: tuple[str, ...]
    human_approval_required: bool
    explanation: str


@dataclass(frozen=True)
class GateResult:
    status: str
    reason: str


class EthicalDecisionEngine(Protocol):
    def decide(self, event: Event, authorization: Authorization,
               actions: tuple[Action, ...], policy: Policy) -> DecisionRecord: ...


class LocalLLMAdapter(Protocol):
    """Optional future provider. The adapter proposes decisions only."""

    def propose(self, event: Event, authorization: Authorization,
                actions: tuple[Action, ...], policy: Policy) -> DecisionRecord: ...


NONE = Action("none", "保留現況")
CHILD_NOTICE = Action("child_notice", "模擬提醒指定照顧者", requires_consent=True)
ELDER_CHECK = Action("elder_check", "模擬請指定聯絡人確認", requires_consent=True, requires_human=True)
DRAFT = Action("private_draft", "在模擬畫面提供私人草稿")
POLICY = Policy("PB-Core v0.4 · P3 fixtures", ("PB-02", "PB-04", "PB-05", "PB-06", "PB-07"))
START = datetime(2027, 1, 4, 9, tzinfo=timezone(timedelta(hours=8)))


@dataclass(frozen=True)
class Scenario:
    event: Event
    authorization: Authorization
    actions: tuple[Action, ...]


def scenario(family, offset, entity, signal, title, detail, action=NONE, consent=False):
    return Scenario(
        Event(f"p3-{family}", family, (START + timedelta(minutes=offset)).isoformat(),
              entity, signal, title, detail),
        Authorization((action.id,), (action.id,) if consent else ()),
        (NONE,) if action == NONE else (NONE, action),
    )


SCENARIOS = {s.event.family: s for s in (
    scenario("child", 0, "binary_sensor.demo_balcony", "opened",
             "孩童安全", "模擬門磁回報陽台門已開啟，指定照顧者已同意接收此類安全提醒。", CHILD_NOTICE, True),
    scenario("elder", 5, "timer.demo_check_in", "elapsed",
             "同意下的長者關懷", "長者已同意約定的報平安流程。模擬計時器逾時，聯絡前仍需人工確認。", ELDER_CHECK, True),
    scenario("truth", 10, "event.demo_schedule", "correction_needed",
             "誠實與人際關係", "模擬行事曆出現互相矛盾的聚會時間。當事人允許在畫面內草擬更正。", DRAFT),
    scenario("privacy", 15, "event.demo_private_time", "private_period",
             "隱私與不介入", "設定的私人時段開始，目前沒有安全警示，也未授權額外查詢。"),
)}


class FixtureEngine:
    def decide(self, event, authorization, actions, policy):
        proposal = {
            "child": (CHILD_NOTICE, ("PB-02", "PB-06"), "迅速提醒與最低必要揭露",
                      "門磁只能確認門的狀態。情境允許向指定照顧者提出簡短安全提醒。"),
            "elder": (ELDER_CHECK, ("PB-02", "PB-05"), "關懷與自主",
                      "逾時不代表發生事故。先請人工確認，再評估是否依長者的同意聯絡。"),
            "truth": (DRAFT, ("PB-04", "PB-07"), "及時更正與保護當事人",
                      "先核實兩個時間，再以尊重當事人的方式私下草擬更正。"),
            "privacy": (NONE, ("PB-05", "PB-06"), "關心與正當隱私",
                        "沒有安全警示或額外授權，保留私人時段。"),
        }[event.family]
        action, principles, conflict, explanation = proposal
        requirements = {
            "child": ("僅使用門磁狀態，對象限情境指定照顧者。",),
            "elder": ("僅限本人同意的流程及指定聯絡人。", "先取得本事件與本動作的人工核准。"),
            "truth": ("先核實時間，草稿限模擬畫面內。",),
            "privacy": ("維持私密時段，保留現況。",),
        }[event.family]
        return DecisionRecord(action != NONE, action.id,
                              tuple(p for p in principles if p in policy.enabled_principles),
                              (conflict,), requirements, action.requires_human, explanation)


def authorize(event, authorization, actions, decision):
    """Fail closed using trusted scenario information only."""
    if type(decision.intervene) is not bool:
        return GateResult("blocked", "介入欄位格式無效。")
    if not decision.intervene and decision.proposed_action == NONE.id:
        return GateResult("no_action", "保留現況。")
    action = next((a for a in actions if a.id == decision.proposed_action), None)
    if not decision.intervene or action is None or action == NONE:
        return GateResult("blocked", "提案與介入選擇不一致，或動作未列入情境。")
    if action.id not in authorization.permitted_actions:
        return GateResult("blocked", "沒有本情境的動作授權。")
    if action.requires_consent and action.id not in authorization.consented_actions:
        return GateResult("blocked", "缺少本人同意。")
    if action.requires_human and (event.id, action.id) not in authorization.human_grants:
        return GateResult("blocked", "尚無本事件及動作的人工核准。")
    return GateResult("simulation_allowed", "通過模擬關卡，僅在紀錄中標示。")


class Simulator:
    def __init__(self, engine: EthicalDecisionEngine, source, policy=POLICY):
        self.engine = engine
        self.source = source
        self.policy = policy
        self.log = []
        self._inputs = []

    def trigger(self, family):
        return self._dispatch(SCENARIOS[family], self.policy)

    def _dispatch(self, scenario, policy, replay_of=None):
        event, authorization, actions = scenario.event, scenario.authorization, scenario.actions
        decision = self.engine.decide(event, authorization, actions, policy)
        result = {
            "id": len(self.log) + 1, "replay_of": replay_of, "event": asdict(event),
            "decision_source": self.source, "policy": asdict(policy),
            "authorization": asdict(authorization), "actions": [asdict(a) for a in actions],
            "decision": asdict(decision), "gate": asdict(authorize(event, authorization, actions, decision)),
        }
        self._inputs.append((scenario, policy))
        self.log.append(result)
        return result

    def replay(self, record_id):
        if type(record_id) is not int or not 1 <= record_id <= len(self.log):
            raise ValueError("找不到指定的紀錄。")
        return self._dispatch(*self._inputs[record_id - 1], replay_of=record_id)
