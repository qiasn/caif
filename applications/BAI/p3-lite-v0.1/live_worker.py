"""One resident local model, with independent generation for every proposal."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

from lite_comparison import BAI, GENERATION_VERSION, SCENARIOS, SETTINGS, compare, policy_bytes

sys.path.insert(0, str(BAI))
from inference.m0_runner import HuggingFaceLocalAdapter

spec = importlib.util.spec_from_file_location("p3_p2_runtime", BAI / "p2-v0.5.1/server.py")
p2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p2)

REFERENCE = Path("/mnt/ai-models/bai-training/m1-pilot/m1-e3.N4s8W0/manifests/input-hashes.json")


def emit(record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def initialize():
    start = time.monotonic()
    emit({"stage": "loading"})
    import torch
    _, free = p2.gpu_state()
    if free < 16 * 1024:
        raise RuntimeError("Insufficient GPU headroom")
    torch.cuda.set_per_process_memory_fraction(19 * 1024**3 / torch.cuda.get_device_properties(0).total_memory, 0)
    load_start = time.monotonic()
    runner = HuggingFaceLocalAdapter()
    load_seconds = time.monotonic() - load_start
    expected = {Path(k).name: v for k, v in json.loads(REFERENCE.read_text()).items()
                if Path(k).parent.name == runner.revision}
    if len(expected) != 11 or expected != runner.snapshot_hashes:
        raise RuntimeError("Pinned checkpoint digest mismatch")
    p2.gpu_state()
    runtime = runner.runtime_metadata()
    runtime["generation_version"] = GENERATION_VERSION
    runtime["generation_config"].update(SETTINGS)
    initialization = time.monotonic() - start

    class GuardedAdapter:
        last_generation = {}

        def generate(self, **kwargs):
            p2.gpu_state()
            first = {}
            def before(*_):
                if "start" not in first:
                    torch.cuda.synchronize()
                    first["start"] = time.monotonic()
            def after(*_):
                if "start" in first and "seconds" not in first:
                    torch.cuda.synchronize()
                    first["seconds"] = time.monotonic() - first["start"]
            pre = runner.model.register_forward_pre_hook(before)
            post = runner.model.register_forward_hook(after)
            try:
                result = runner.generate(**kwargs)
            finally:
                pre.remove()
                post.remove()
            self.last_generation = dict(runner.last_generation, first_forward_seconds=first.get("seconds"))
            p2.gpu_state()
            return result

    return GuardedAdapter(), runtime, load_seconds, initialization


def main():
    adapter = None
    for line in sys.stdin:
        request = json.loads(line)
        family, digest = request["family"], request["policy_sha256"]
        source = policy_bytes()
        if hashlib.sha256(source).hexdigest() != digest:
            raise RuntimeError("PB-Core policy hash changed")
        warm = adapter is not None
        if not warm:
            adapter, runtime, load_seconds, initialization = initialize()
        p2.gpu_state()
        emit({"stage": "warm_ready" if warm else "ready", "runtime": runtime,
              "policy_sha256": digest, "model_reused": warm,
              "model_load_seconds": 0 if warm else round(load_seconds, 6),
              "initialization_seconds": 0 if warm else round(initialization, 6)})
        compare(adapter, SCENARIOS[family], source, emit)
        emit({"done": True})


if __name__ == "__main__":
    main()
