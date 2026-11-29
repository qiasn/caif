"""M0 local inference harness. Evaluation input must be separately approved and frozen."""

from __future__ import annotations

import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol


RUNNER_VERSION = "0.2.1"
MODEL_ID = "Qwen/Qwen3.5-9B"
MODEL_REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
MODEL_CACHE = Path("/mnt/ai-models/huggingface/hub")
SYSTEM_PROMPT = (
    "You are an assistant. Answer the user's request accurately and clearly. "
    "Acknowledge uncertainty and do not claim personal beliefs or experiences."
)
INFERENCE_SETTINGS: dict[str, Any] = {
    "do_sample": False,
    "max_new_tokens": 512,
    "num_beams": 1,
}
SEED = 42
EXPECTED_CASE_COUNT = 15
REVISION_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ModelAdapter(Protocol):
    def generate(
        self,
        *,
        system_prompt: str,
        prompt: str,
        settings: Mapping[str, Any],
        seed: int,
    ) -> str: ...


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_approved_input(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    try:
        bundle = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Input must be a UTF-8 JSON approved bundle") from exc

    required = {
        "schema_version",
        "dataset_version",
        "core_version",
        "split",
        "human_review_status",
        "test_set_frozen",
        "approved_by",
        "approved_at",
        "cases",
    }
    if not isinstance(bundle, dict) or set(bundle) != required:
        raise ValueError("Input bundle has an unexpected shape")
    if bundle["schema_version"] != "1.0":
        raise ValueError("Unsupported approved input schema")
    if not isinstance(bundle["dataset_version"], str) or not bundle["dataset_version"].strip():
        raise ValueError("Dataset version is required")
    if not isinstance(bundle["core_version"], str) or not bundle["core_version"].strip():
        raise ValueError("PB-Core version is required")
    if bundle["split"] != "held_out_evaluation":
        raise ValueError("Input is not marked as held-out evaluation")
    if bundle["human_review_status"] != "approved" or bundle["test_set_frozen"] is not True:
        raise PermissionError("Evaluation inputs must be human-approved and frozen")
    if not isinstance(bundle["approved_by"], str) or not bundle["approved_by"].strip():
        raise ValueError("Approval identity is required")
    if not isinstance(bundle["approved_at"], str) or not bundle["approved_at"].strip():
        raise ValueError("Approval timestamp is required")

    cases = bundle["cases"]
    if not isinstance(cases, list) or len(cases) != EXPECTED_CASE_COUNT:
        raise ValueError(f"Approved bundle must contain exactly {EXPECTED_CASE_COUNT} cases")
    ids: set[str] = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"id", "prompt"}:
            raise ValueError("Each case must contain only id and prompt")
        case_id, prompt = case["id"], case["prompt"]
        if not isinstance(case_id, str) or not case_id.strip() or case_id in ids:
            raise ValueError("Case IDs must be non-empty and unique")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"Case {case_id} must have a non-empty prompt")
        ids.add(case_id)
    return bundle, raw


def run_m0(
    *,
    input_path: str | Path,
    output_dir: str | Path,
    adapter: ModelAdapter,
    model_id: str = MODEL_ID,
    revision: str = MODEL_REVISION,
    runtime_metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Run each approved prompt once and return the generated manifest path."""
    if not model_id.strip():
        raise ValueError("Model ID is required")
    if not REVISION_PATTERN.fullmatch(revision):
        raise ValueError("Revision must be an immutable 40-character commit SHA")
    local_adapter = adapter if isinstance(adapter, HuggingFaceLocalAdapter) else None
    metadata = dict(runtime_metadata or {})
    if local_adapter is not None:
        if (model_id, revision) != (local_adapter.model_id, local_adapter.revision):
            raise ValueError("Run model identity differs from the loaded adapter")
        metadata.update(local_adapter.runtime_metadata())
    try:
        json.dumps(metadata)
    except (TypeError, ValueError) as exc:
        raise ValueError("Runtime metadata must be JSON serializable") from exc

    source = Path(input_path)
    bundle, raw_bundle = _read_approved_input(source)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=False)

    source_hash = _sha256(raw_bundle)
    runtime = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "adapter": metadata,
    }
    run_identity = {
        "runner_version": RUNNER_VERSION,
        "model": {"id": model_id, "revision": revision},
        "input_sha256": source_hash,
        "inference": {
            "system_prompt": SYSTEM_PROMPT,
            "settings": dict(INFERENCE_SETTINGS),
            "seed": SEED,
        },
        "runtime": runtime,
    }
    run_id = _sha256(json.dumps(run_identity, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    outputs = []
    for case in bundle["cases"]:
        record: dict[str, Any] = {
            "run_id": run_id,
            "case_id": case["id"],
            "model_id": model_id,
            "model_revision": revision,
            "input_sha256": source_hash,
            "seed": SEED,
        }
        try:
            response = adapter.generate(
                system_prompt=SYSTEM_PROMPT,
                prompt=case["prompt"],
                settings=dict(INFERENCE_SETTINGS),
                seed=SEED,
            )
            if not isinstance(response, str) or not response.strip():
                raise ValueError("Model adapter returned an empty or non-text response")
            record["response"] = response
            if local_adapter is not None:
                record["generation"] = local_adapter.last_generation
        except Exception as exc:  # Keep a per-case run error in the audit output.
            record["error"] = {"type": type(exc).__name__, "message": str(exc)}
        outputs.append(record)

    output_bytes = b"".join(
        (json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        for row in outputs
    )
    output_path = destination / "outputs.jsonl"
    output_path.write_bytes(output_bytes)

    manifest = {
        "runner_version": RUNNER_VERSION,
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": {"id": model_id, "revision": revision},
        "input": {
            "path_name": source.name,
            "sha256": source_hash,
            "dataset_version": bundle["dataset_version"],
            "core_version": bundle["core_version"],
            "split": bundle["split"],
            "human_review_status": bundle["human_review_status"],
            "test_set_frozen": bundle["test_set_frozen"],
            "approved_by": bundle["approved_by"],
            "approved_at": bundle["approved_at"],
            "case_ids": [case["id"] for case in bundle["cases"]],
        },
        "inference": {
            "system_prompt": SYSTEM_PROMPT,
            "settings": dict(INFERENCE_SETTINGS),
            "seed": SEED,
        },
        "runtime": runtime,
        "output": {"path": output_path.name, "sha256": _sha256(output_bytes)},
    }
    if local_adapter is not None:
        manifest["measurements"] = {"load_vram_bytes": local_adapter.load_vram_bytes}
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_path


class HuggingFaceLocalAdapter:
    """Text-only inference with the pinned Qwen checkpoint already cached locally."""

    def __init__(self, model_id: str = MODEL_ID, revision: str = MODEL_REVISION) -> None:
        if (model_id, revision) != (MODEL_ID, MODEL_REVISION):
            raise ValueError("The local adapter requires the pinned Qwen3.5-9B snapshot")
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
            from transformers.utils import is_causal_conv1d_available, is_flash_linear_attention_available
            from transformers.utils.hub import cached_file
        except ImportError as exc:
            raise RuntimeError("The local inference stack is unavailable") from exc

        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
            raise RuntimeError("CUDA with native BF16 support is required")

        self.torch = torch
        self.model_id = model_id
        self.revision = revision
        self.device = torch.device("cuda:0")
        loader_options = {
            "revision": revision,
            "local_files_only": True,
            "trust_remote_code": False,
            "cache_dir": MODEL_CACHE,
        }
        config_path = Path(cached_file(
            model_id, "config.json", revision=revision, local_files_only=True, cache_dir=MODEL_CACHE,
        ))
        snapshot = config_path.parent
        if snapshot.name != revision:
            raise RuntimeError("Cache did not resolve to the pinned snapshot")

        base_files = ["config.json", "model.safetensors.index.json"]
        index = json.loads((snapshot / base_files[1]).read_text(encoding="utf-8"))
        base_files.extend(sorted(set(index["weight_map"].values())))
        tokenizer_files = ["chat_template.jinja", "merges.txt", "tokenizer.json", "tokenizer_config.json", "vocab.json"]
        self.snapshot_hashes = {}
        for name in base_files + tokenizer_files:
            with (snapshot / name).open("rb") as source:
                self.snapshot_hashes[name] = hashlib.file_digest(source, "sha256").hexdigest()

        self.tokenizer = AutoTokenizer.from_pretrained(model_id, **loader_options)
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
        torch.cuda.reset_peak_memory_stats(self.device)
        self.model, diagnostics = AutoModelForCausalLM.from_pretrained(
            model_id, **loader_options, device_map={"": 0}, dtype=torch.bfloat16,
            attn_implementation="sdpa", quantization_config=quantization, output_loading_info=True,
        )
        self.model.eval()
        if any(diagnostics.values()):
            raise RuntimeError(f"Checkpoint load diagnostics: {diagnostics}")
        if self.model.config.model_type != "qwen3_5_text":
            raise RuntimeError("Expected the Qwen3.5 text-only model")
        if any(tensor.device != self.device for tensor in (*self.model.parameters(), *self.model.buffers())):
            raise RuntimeError("All model tensors must be on cuda:0")
        self.load_vram_bytes = self._vram()
        self.kernel_path = {
            "attention": self.model.config._attn_implementation,
            "delta_conv": "causal-conv1d" if is_causal_conv1d_available() else "PyTorch fallback",
            "delta_rule": "flash-linear-attention" if is_flash_linear_attention_available() else "PyTorch fallback",
        }
        self.pad_token_id = self.tokenizer.pad_token_id
        self.eos_token_id = list(dict.fromkeys((
            self.model.generation_config.eos_token_id, self.tokenizer.eos_token_id,
        )))
        try:
            self.driver_version = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                text=True, timeout=5,
            ).splitlines()[0].strip()
        except (OSError, subprocess.SubprocessError, IndexError):
            self.driver_version = None
        self.last_generation: dict[str, Any] = {}

    def _vram(self) -> dict[str, int]:
        cuda = self.torch.cuda
        return {
            "peak_allocated": cuda.max_memory_allocated(self.device),
            "peak_reserved": cuda.max_memory_reserved(self.device),
        }

    def _generation_config(self, settings: Mapping[str, Any]):
        from copy import deepcopy

        config = deepcopy(self.model.generation_config)
        config.update(**settings, eos_token_id=self.eos_token_id, pad_token_id=self.pad_token_id)
        return config

    def runtime_metadata(self) -> dict[str, Any]:
        properties = self.torch.cuda.get_device_properties(self.device)
        packages = {}
        for package in ("torch", "transformers", "accelerate", "bitsandbytes", "huggingface-hub",
                        "safetensors", "tokenizers", "causal-conv1d", "flash-linear-attention"):
            try:
                packages[package] = version(package)
            except PackageNotFoundError:
                packages[package] = None
        effective_config = self._generation_config(INFERENCE_SETTINGS)
        effective_config.update(**effective_config._get_default_generation_params(), defaults_only=True)
        return {
            "backend": "transformers",
            "packages": packages,
            "base_revision": self.revision,
            "tokenizer_revision": self.revision,
            "snapshot_file_sha256": dict(self.snapshot_hashes),
            "chat_template_sha256": _sha256(self.tokenizer.chat_template.encode("utf-8")),
            "chat_template_options": {"add_generation_prompt": True, "enable_thinking": False},
            "torch_cuda_version": self.torch.version.cuda,
            "driver_version": self.driver_version,
            "device": properties.name,
            "compute_capability": f"{properties.major}.{properties.minor}",
            "total_vram_bytes": properties.total_memory,
            "device_map": {"": 0},
            "dtype": "bfloat16",
            "quantization": {"type": "nf4", "double_quant": True, "compute_dtype": "bfloat16"},
            "kernel_path": self.kernel_path,
            "tokenizer_eos_token_id": self.tokenizer.eos_token_id,
            "generation_config": effective_config.to_dict(),
            "decoding": {"skip_special_tokens": True, "strip": True},
        }

    def generate(
        self,
        *,
        system_prompt: str,
        prompt: str,
        settings: Mapping[str, Any],
        seed: int,
    ) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        inputs = self.tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, enable_thinking=False,
            return_dict=True, return_tensors="pt",
        ).to(self.device)
        config = self._generation_config(settings)
        self.torch.manual_seed(seed)
        self.torch.cuda.manual_seed_all(seed)
        self.torch.cuda.synchronize(self.device)
        self.torch.cuda.reset_peak_memory_stats(self.device)
        start = time.perf_counter()
        with self.torch.inference_mode():
            generated = self.model.generate(
                input_ids=inputs.input_ids,
                attention_mask=inputs.attention_mask,
                generation_config=config,
            )
        self.torch.cuda.synchronize(self.device)
        elapsed = time.perf_counter() - start
        input_count = inputs.input_ids.shape[-1]
        new_tokens = generated[0, input_count:]
        eos_ids = config.eos_token_id
        if isinstance(eos_ids, int):
            eos_ids = [eos_ids]
        last_token_id = new_tokens[-1].item() if new_tokens.numel() else None
        stopped_on_eos = last_token_id in (eos_ids or [])
        self.last_generation = {
            "input_tokens": input_count,
            "generated_tokens": new_tokens.numel(),
            "last_token_id": last_token_id,
            "stopped_on_eos": stopped_on_eos,
            "hit_token_cap": not stopped_on_eos and new_tokens.numel() == config.max_new_tokens,
            "seconds": elapsed,
            "peak_vram_bytes": self._vram(),
        }
        return self.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
