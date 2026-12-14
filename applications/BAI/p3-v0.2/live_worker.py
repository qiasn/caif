"""One isolated, bounded A/B inference worker. No execution tools."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

from comparison import BAI, SCENARIOS, compare, policy_bytes

sys.path.insert(0, str(BAI))
from inference.m0_runner import HuggingFaceLocalAdapter

spec = importlib.util.spec_from_file_location("p3_p2_runtime", BAI / "p2-v0.5.1/server.py")
p2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p2)

REFERENCE = Path("/mnt/ai-models/bai-training/m1-pilot/m1-e3.N4s8W0/manifests/input-hashes.json")


def emit(record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def main():
    family, policy_hash = sys.argv[1:]
    source = policy_bytes()
    if hashlib.sha256(source).hexdigest() != policy_hash:
        raise RuntimeError("PB-Core policy hash changed")
    import torch
    _, free = p2.gpu_state()
    if free < 16 * 1024:
        raise RuntimeError("Insufficient GPU headroom")
    torch.cuda.set_per_process_memory_fraction(19 * 1024**3 / torch.cuda.get_device_properties(0).total_memory, 0)
    runner = HuggingFaceLocalAdapter()
    expected = {Path(k).name: v for k, v in json.loads(REFERENCE.read_text()).items()
                if Path(k).parent.name == runner.revision}
    if len(expected) != 11 or expected != runner.snapshot_hashes:
        raise RuntimeError("Pinned checkpoint digest mismatch")
    p2.gpu_state()
    emit({"runtime": runner.runtime_metadata(), "policy_sha256": policy_hash})

    class GuardedAdapter:
        last_generation = {}

        def generate(self, **kwargs):
            p2.gpu_state()
            result = runner.generate(**kwargs)
            self.last_generation = runner.last_generation
            p2.gpu_state()
            return result

    compare(GuardedAdapter(), SCENARIOS[family], source, emit)


if __name__ == "__main__":
    main()
