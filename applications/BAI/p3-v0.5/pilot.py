"""Run only the three preregistered synthetic events in one resident GPU worker."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from threading import Event

from p321_bank import FROZEN, PILOT, SCENARIOS
from p321_comparison import policy_bytes
from p321_jobs import LiveWorker


def run(path):
    if path.exists():
        raise FileExistsError(path)
    occupied = subprocess.check_output(
        ["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader"],
        text=True, timeout=5,
    ).strip()
    if occupied:
        raise SystemExit(f"GPU occupied; pilot stopped before inference. Active process: {occupied}")
    digest = hashlib.sha256(policy_bytes()).hexdigest()
    worker = LiveWorker()
    try:
        with path.open("x") as output:
            for identifier in PILOT:
                entries = []
                state, error = worker(SCENARIOS[identifier], digest, entries.append, Event())
                output.write(json.dumps({"scenario_id": identifier, "state": state, "error": error,
                                         "frozen_sha256": FROZEN, "records": entries},
                                        ensure_ascii=False) + "\n")
                output.flush()
                if state != "complete":
                    raise SystemExit(error)
    finally:
        worker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
