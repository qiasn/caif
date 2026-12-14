"""Private, integrity-checked checkpoints for the fictional demonstration."""
import base64
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

from companionship import EPISODES
from formation import JOURNEY
from continuous_memory import end_of_story, event
from engine import SETTINGS, SEED

HERE = Path(__file__).resolve().parent
BAI = HERE.parent
MODEL = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
VERSION = 2


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


SCENARIO_HASH = digest(encode([event(n) for n in range(1, end_of_story()+1)]))
SOURCE_HASH = digest(encode({name: digest((BAI / name).read_bytes()) for name in (
    "p4-v0.3/companionship.py", "p4-v0.3/continuous_memory.py", "p4-v0.3/companion_worker.py",
    "p4-v0.2/formation.py", "p4-v0.1/memory.py", "p4-v0.1/engine.py",
    "p3-lite-v0.1/lite_comparison.py", "p3-lite-v0.1/live_worker.py",
    "p3-v0.1/simulator.py", "inference/m0_runner.py", "pb-core/principles.v0.4.json")}))
CONFIG = {"version":VERSION, "scenario_sha256":SCENARIO_HASH, "source_sha256":SOURCE_HASH,
          "model_revision":MODEL, "settings":SETTINGS, "seed":SEED, "wwjd":False}

LEGACY = {**CONFIG, "version":1,
          "scenario_sha256":"457ee3a678bb3c0fe4b7d39346b0162ff5a45af836a7ef1b4de3e55b9bab3a83",
          "source_sha256":"77ba38720013bb5bf53b079620a49926ccac6a9ab09aa11b5f6802eb20a3cabe"}


def result_key(arm, episode, result, memories, permissions):
    return digest(encode({"config":CONFIG, "arm":arm, "episode":episode, "mode":result["mode"],
                          "system":result["system_sha256"], "prompt":result["prompt_sha256"],
                          "settings":result["settings"], "seed":result["seed"],
                          "memory":memories if arm != "S" else [], "permissions":permissions}))


class Checkpoint:
    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        if self.path.is_relative_to(BAI.parents[1]):
            raise ValueError("進度檔必須放在 Git 專案之外。")
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("進度檔必須由本人擁有，且權限須為 0600。")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd

    def load(self, mode):
        if not os.fstat(self.fd).st_size:
            return None
        try:
            with closing(sqlite3.connect(self.path)) as db:
                row = db.execute("SELECT body, hash FROM checkpoint WHERE id=1").fetchone()
            if not row or digest(row[0]) != row[1]:
                raise ValueError("checksum")
            data = json.loads(row[0])
            if data["config"] not in (CONFIG, LEGACY) or data["mode"] != mode:
                raise ValueError("版本、情境、模型設定或 LIVE／FIXTURE 模式不相容")
            if not (type(data["week"]) is int and 0 <= data["week"] <= (7 if data["config"] == LEGACY else end_of_story())
                    and isinstance(data["records"], dict) and isinstance(data["permissions"], list)
                    and isinstance(data["storage_decisions"], dict) and isinstance(data["counterfactual"], dict)
                    and type(data["contrast_attempted"]) is bool
                    and (data["contact_choice"] is None or type(data["contact_choice"]) is bool)
                    and all(k in {str(i) for i in range(1, data["week"] + 1)}
                            and isinstance(r, dict) and r.get("status") in ("complete", "error")
                            for k,r in data["records"].items())):
                raise ValueError("結構不完整")
            raw_memory = base64.b64decode(data["memory"], validate=True)
            expected_week = min(4, data["week"]) if data["config"] == LEGACY else data["week"]
            with closing(sqlite3.connect(":memory:")) as database:
                database.deserialize(raw_memory)
                memory_week = database.execute("SELECT week FROM journey_state").fetchone()
                if database.execute("PRAGMA integrity_check").fetchone() != ("ok",) or not memory_week or not (
                        max(0, expected_week-1) <= memory_week[0] <= expected_week):
                    raise ValueError("記憶進度不完整")
            data["memory"] = raw_memory
            return data
        except (sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"無法繼續上次進度：{exc}。原檔已保留，請備份後使用另一個進度檔。") from exc

    def save(self, payload):
        body = encode(payload)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY, body BLOB, hash TEXT)")
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES(1,?,?)", (body, digest(body)))

    def close(self):
        os.close(self.fd)
