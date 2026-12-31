"""Durable per-run, per-arm score writes and post-commit verification."""
from copy import deepcopy
from contextlib import closing
import json
import sqlite3

from library import digest, encode, stamp
from scorecard import DIAGNOSTICS, normalize


def run_id(mode, case, entry):
    return entry.get("run_id") or digest(encode([mode,case,{
        arm:[r.get("raw"),r.get("prompt_sha256")] for arm,r in entry["arms"].items()}]))


def save_score(lib, mode, case, arm, expected, rating):
    if arm not in ("B","D") or mode not in ("LIVE","FIXTURE"):
        raise ValueError("評分組別或模式不符。")
    entry=lib.comparisons[mode][case]
    current=run_id(mode,case,entry)
    if expected!=current:
        raise ValueError("比較結果已變更，請重新整理後核對回應。")
    result=entry["arms"][arm]
    if not result["proposal"]:
        raise ValueError("無有效建議。")
    accepted=normalize(dict(rating,diagnostics={k:"na" for k in DIAGNOSTICS}))
    previous=deepcopy(result)
    old_run=entry.get("run_id")
    at=stamp()
    saved={"mode":mode,"case":case,"run_id":current,"arm":arm,
           "scores":accepted["scores"],"saved_at":at}
    if "manual" in result:
        result.setdefault("manual_history",[]).append({
            "manual":result["manual"],"saved_at":result.get("manual_saved_at")})
    result.update(manual=accepted,manual_saved_at=at)
    entry["run_id"]=current
    try:
        lib.save()
    except (OSError,sqlite3.Error):
        result.clear()
        result.update(previous)
        if old_run is None:
            entry.pop("run_id",None)
        raise ValueError("評分未儲存：資料庫寫入失敗，先前評分已保留。")
    try:
        with closing(sqlite3.connect(lib.file.path.as_uri()+"?mode=ro",uri=True)) as reader:
            body,checksum=reader.execute("SELECT body,hash FROM checkpoint WHERE id=1").fetchone()
        if digest(body)!=checksum:
            raise ValueError("checksum")
        persisted=json.loads(body)["comparisons"][mode][case]
        record=persisted["arms"][arm]
        if persisted["run_id"]!=current or record["manual"]!=accepted or record["manual_saved_at"]!=at:
            raise ValueError("score mismatch")
    except (OSError,sqlite3.Error,KeyError,TypeError,ValueError) as exc:
        raise ValueError("已寫入但未能驗證儲存結果；請重新整理後核對此組評分。") from exc
    return saved
