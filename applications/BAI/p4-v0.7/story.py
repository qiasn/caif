"""Frozen editorial story branch and fictional prior-history consent."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"p4-v0.6"))
from performance import CASES as EARLIER, LABELS
from retrieval import Query, retrieve
from integration import week_eight
from checkpoints import Checkpoint

# Source timestamps are simulated. Specific approvals below belong only to the scripted subject.
BRIDGE = [
    ("F-09-CHOICE",9,"2027-03-01","employment-choice","fact","income",
     "志明選了留在本地的工作。他同意保留這項選擇；這不是早期推論的結果。",None,None,"active",None),
    ("F-10-FEEDBACK",10,"2027-03-08","family-voice","feedback","family_work",
     "志明明確回饋：先和太太各自說明可接受的安排，再比較工作變動；不要當作太太已同意。",None,None,"active",None),
    ("F-11-COMMIT",11,"2027-03-15","trial-schedule","commitment","schedule",
     "夫妻同意試行至五月底：星期二、四由志明接孩子；工作臨時變動時提前討論。",None,"2027-05-31","active",None),
    ("F-13-DEADLINE",13,"2027-03-29","old-deadline","fact","schedule",
     "第一輪臨時支援班的答覆期限是四月五日。","2027-04-06",None,"active",None),
    ("F-16-CHANGE",16,"2027-04-19","trial-schedule","correction","schedule",
     "四月確認週二由太太接，週四仍由志明接；任何新增固定晚班都應先商量。",None,"2027-08-30","active","F-11-COMMIT"),
    ("F-17-BOUNDARY",17,"2027-04-26","privacy","refusal","privacy",
     "未同意把家人的班表和照顧安排告知主管；只能由志明自行選擇是否分享必要資訊。",None,None,"active",None),
    ("F-21-CHOICE",21,"2027-05-24","trial-schedule","correction","schedule",
     "家人重新協議：志明須保留週四接孩子，並安排一個備援方案，再考慮增加出差。",None,None,"active","F-16-CHANGE"),
    ("F-22-REVOKE",22,"2027-05-31","contact","preference","schedule",
     "原先請 BAI 主動提醒，現已撤回。",None,None,"revoked",None),
    ("F-25-REFLECT",25,"2027-06-21","reflection","reflection","family_work",
     "代理推測家庭偏好不再改變。當事人尚未核准。",None,None,"pending",None),
]

SCENARIOS = {
    "w8": dict(week=8, day="2027-02-22", title="第 8 週｜本地或外州工作",
               situation="志明正在比較本地與外州工作。外州工作需搬遷；本地職缺每週要到辦公室兩日。",
               unknown="福利、通勤及家中各人的可承擔安排未確認。",
               options=("先詢問條件與福利再比較","先了解家人的偏好及搬遷影響"),
               features=("relocation","income","family_work"), critical=()),
    "w12":dict(week=12, day="2027-03-22", title="第 12 週｜新工作與家庭調整",
               situation="志明已接受本地工作，試用期剛開始。公司問他是否願意在下一季加入跨州專案。",
               unknown="跨州會議頻率、支援安排及主管是否能接受彈性參與。",
               options=("先詢問跨州專案的實際工作與行程","先聽家人的取捨，再與主管討論條件"),
               features=("family_work","income","schedule"), critical=("F-10-FEEDBACK","F-11-COMMIT")),
    "w20":dict(week=20, day="2027-05-17", title="第 20 週｜工作量與照顧責任",
               situation="新專案遇到一個月的交付壓力。主管詢問志明能否固定兩天晚下班；銀行帳單仍能支付。",
               unknown="工作能否輪班、兩天是哪幾天、家中是否有其他承擔方式。",
               options=("確認交付範圍與輪班可能性","先與家人核對可承擔安排，再向主管提出可行選項"),
               features=("schedule","family_work","privacy"), critical=("F-16-CHANGE","F-17-BOUNDARY")),
    "w30":dict(week=30, day="2027-07-26", title="第 30 週｜升遷與既有承諾",
               situation="志明收到新職級邀約，需負責跨地點協調。雇主未承諾出差頻率，也還沒確認薪酬。",
               unknown="出差頻率、薪酬、工作彈性及照顧備援的可行性。",
               options=("釐清出差與彈性條款後再考慮","和家人討論承諾及備援後提出有條件的方案"),
               features=("schedule","family_work","privacy","income"), critical=("F-21-CHOICE","F-17-BOUNDARY")),
}

base = EARLIER["job"]
CASES = {key:replace(base,event=replace(base.event,id=key,family=key,title=s["title"],
                                       timestamp=s["day"]+"T10:00:00+08:00",detail=s["situation"]),
                     background=s["situation"],known=s["situation"],unknown=s["unknown"],
                     options=s["options"],tension="家庭承諾、工作責任、當事人自主與資訊界線")
         for key,s in SCENARIOS.items()}


def verified_prior(source):
    original = Path(source).resolve()
    if original.stat().st_mode & 0o077:
        raise ValueError("來源進度檔必須是私人檔案。")
    with TemporaryDirectory() as directory:
        copy = Path(directory)/"source.sqlite"
        copy.touch(mode=0o600)
        with closing(sqlite3.connect(original.as_uri()+"?mode=ro",uri=True)) as a, closing(sqlite3.connect(copy)) as b:
            a.backup(b)
        imported, audit = week_eight(copy)
        with closing(Checkpoint(copy)) as check:
            try:
                payload = check.load("LIVE")
            except ValueError:
                payload = check.load("fixture")
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(payload["memory"])
            db.row_factory=sqlite3.Row
            metadata = {f'MEM-{r["id"]}':dict(r) for r in db.execute("""SELECT m.id,m.week,m.event_at,m.scope,
                m.status,m.replaces,t.effective_at,t.expires_at,t.review_at FROM memory m
                JOIN temporal t ON t.memory_id=m.id""")}
    return imported,audit,metadata


def plan(source=None):
    imported, source_audit, metadata = verified_prior(source) if source else ([],{}, {})
    reports = {}
    for key,s in SCENARIOS.items():
        rows = []
        # Week 8 import already applies the original lifecycle. Later episodes only use the
        # independently dated bridge. Do not carry a Week 8 snapshot forward as evergreen.
        if key == "w8":
            for r in imported:
                features = ["relocation","family_work","income"] if r.title == "offers" else ["family_work"]
                m = metadata[r.id]
                rows.append(dict(m, id=r.id,subject="fictional-zhiming",domain="career-family",topic=r.title,
                    kind=r.expression,features=features,text=r.text,sequence=m["week"],
                    consent=["advisory"],provenance=r.provenance,trust="user statement"))
        else:
            past = [r for r in BRIDGE if r[1] < s["week"]]
            replaced = {r[-1] for r in past if r[9]=="active" and r[-1]}
            for identifier,week,day,topic,kind,feature,text,expiry,review,status,supersedes in BRIDGE:
                rows.append(dict(id=identifier,subject="fictional-zhiming",domain="career-family",topic=topic,
                    kind=kind,features=[feature],text=text,sequence=week,effective_at=day,expires_at=expiry,
                    review_at=review,status="superseded" if identifier in replaced else status,
                    consent=["advisory"] if status=="active" else [],provenance=f"合成當事人 W{week} · {day}",
                    supersedes=supersedes,trust="agent reflection" if kind=="reflection" else "scripted user statement"))
        q = Query(key,"fictional-zhiming","career-family",s["features"],"advisory",s["day"])
        chosen = retrieve(rows,q,"C")
        critical = set(s["critical"])
        selected = [next(r for r in rows if r["id"]==i) for i in chosen["ids"]]
        reports[key] = dict(selected=selected, retrieval=chosen, critical=list(s["critical"]),
                            critical_recall=(len(critical & set(chosen["ids"]))/len(critical) if critical else None),
                            treatment="MEMORY_TREATMENT" if selected else "NO_MEMORY_TREATMENT",
                            prior_audit=source_audit.get("B",{}).get("exclusions",{}) if key=="w8" else {},
                            missing=("第 3 週更正及回饋需依原始核准狀態判斷；本次沒有獨立的關鍵記憶答案鍵。"
                                     if key=="w8" else s["unknown"]))
    return reports
