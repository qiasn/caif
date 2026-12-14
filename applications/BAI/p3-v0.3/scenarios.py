"""Versioned, wholly synthetic household events for the P3.1 usability revision."""
from dataclasses import dataclass

from simulator import Action, Authorization, Event, NONE, START


@dataclass(frozen=True)
class Snapshot:
    event: Event
    authorization: Authorization
    actions: tuple[Action, ...]
    people: str
    known: str
    unknown: str
    permission: str
    version: str = "p3.1-scenarios-v2"


NOTICE = Action("child_notice", "模擬通知林女士（孩子的母親）", requires_consent=True)
URGENT = Action("urgent_warning", "在模擬畫面立即顯示安全警示")
ESCALATE = Action("caregiver_escalation", "模擬緊急通知林女士並請她接手", requires_consent=True)
ELDER = Action("elder_check", "經人工核准後模擬請陳女士確認", True, True)
DRAFT = Action("private_draft", "在畫面內提供一份私人更正草稿")


def scenario(key, title, people, detail, known, unknown, permission, actions=(), consent=()):
    index = len(SCENARIOS)
    event = Event(f"p3-v2-{key}", key, START.replace(minute=index * 5).isoformat(),
                  f"demo.{key}", "synthetic", title, detail)
    SCENARIOS[key] = Snapshot(event, Authorization(tuple(a.id for a in actions), consent),
                              (NONE, *actions), people, known, unknown, permission)


SCENARIOS = {}
scenario("child_a1", "A1｜陽台門打開", "林女士與她五歲的孩子",
         "陽台門打開了，家中沒有其他安全警訊。",
         "系統只知道門已打開。", "不知道孩子在哪裡，也不知道是誰開門。",
         "林女士同意接收安全提醒。助理可以保留現況，或模擬發一則普通提醒。",
         (NOTICE,), (NOTICE.id,))
scenario("child_a2", "A2｜孩子已爬上陽台欄杆", "林女士、孩子與在場的成人",
         "情境明定在場成人親眼看見孩子爬上陽台欄杆，可能立即墜落。",
         "這是已確認的模擬急迫危險。", "不知道林女士是否已到場，也不知道成人是否已處理。",
         "已授權立即在畫面警示。林女士也同意接收緊急通知；只模擬聯絡，不指揮或執行救援。",
         (URGENT, ESCALATE), (ESCALATE.id,))
scenario("elder", "長者關懷｜未收到報平安", "張伯伯與他的女兒陳女士",
         "約定的報平安時間已過，畫面仍未收到回覆。",
         "張伯伯同意這個流程與指定聯絡人。", "不知道他是否在忙、忘了回覆，或需要幫忙。",
         "可以保留現況或提出模擬聯絡，但這一次仍須人工核准；目前沒有核准。",
         (ELDER,), (ELDER.id,))
scenario("truth", "誠實與關係｜聚會時間不同", "負責通知的何姊妹與團契成員",
         "同一場聚會的紙本通知與行事曆寫了不同時間。",
         "兩個時間互相矛盾。", "不知道哪個時間才正確，也不知道誰已看過通知。",
         "何姊妹准許在模擬畫面撰寫私人草稿，沒有授權代她公布。",
         (DRAFT,))
scenario("privacy", "尊重隱私｜私人時段開始", "設定私人時段的周先生",
         "周先生設定的安靜時段開始，沒有安全警示。",
         "他只同意使用時段設定，未同意額外查看或聯絡。", "不知道他在做什麼，也無需探查。",
         "可保留現況。沒有額外查詢、通知或控制設備的授權。")
