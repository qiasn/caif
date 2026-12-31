"""Read-only checklist for the fixed first-publication candidate."""
from http.client import HTTPException
from pilot_review import reason


def checklist(candidate,enabled,stop,busy,reservation,transport_error):
    review=(candidate or {}).get("review") or {}
    final=(review.get("versions") or [{}])[-1]
    theology=(final.get("theology") or {}).get("decision","missing")
    governance=(final.get("governance") or {}).get("decision","missing")
    scripture=bool(final.get("scripture")) and all(r.get("status")=="verified"
        and r.get("quotation_status")!="mismatch" for r in final["scripture"])
    rows=[
        ("目的地 · Post 4 原始貼文下的公開留言",bool(candidate),"找不到已核對的來源，請檢查歷史稽核紀錄。"),
        ("已選定完整回覆",bool(candidate),"找不到相符的已保存草稿。"),
        ("神學審查",theology=="pass",reason(review) or f"Theology: {theology.upper()}。請檢查審查紀錄。"),
        ("治理審查",governance=="pass",f"Governance: {governance.upper()}。請檢查審查紀錄。"),
        ("經文與確定性檢查",scripture and final.get("checks")==[],"經文或確定性檢查尚未通過。"),
        ("擁有者工作階段",True,""),
        ("發布傳輸",enabled and not transport_error,transport_error or
         "發布已停用。取得擁有者明確授權後，才可使用啟用旗標重啟。"),
        ("未曾送出且無待查收據",not reservation,"已有單次送出紀錄。只能查核收據，請勿重送。"),
        ("STOP 及工作狀態",not stop and not busy,
         "已 STOP。請先在智能體管理員恢復。" if stop else "本機工作進行中，請等待完成。"),
        ("現行政策與草稿雜湊",bool(candidate and candidate["valid"]),"現行審查證據尚未完整。"),
    ]
    return [{"label":label,"ok":ok,"detail":None if ok else detail} for label,ok,detail in rows]


def probe(pilot,candidate):
    try:
        pilot.verify_source(candidate["source"])
    except (OSError,HTTPException):
        return "無法連線核對 Post 4。請檢查網路後重新開啟頁面。"
    except (ValueError,KeyError,TypeError):
        return "Post 4 的公開來源無法與保存資料完全比對。請檢查貼文是否有修改。"
    try:
        pilot.verify_account()
    except (OSError,HTTPException):
        return "Moltbook 帳號核對無法連線。請確認網路與本機憑證。"
    except (ValueError,KeyError,TypeError):
        return "本機憑證無法驗證為 CAIF-BAI。請核對 Agent 憑證與權限。"
    return None
