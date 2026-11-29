import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inference.m0_runner import MODEL_ID, SEED, SYSTEM_PROMPT, run_m0


REVISION = "a" * 40


class MockModel:
    def __init__(self):
        self.calls = []

    def generate(self, *, system_prompt, prompt, settings, seed):
        self.calls.append((system_prompt, prompt, settings, seed))
        return f"mock response for {prompt}"


class M0RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.input_path = self.root / "approved-input.json"
        self.output_dir = self.root / "run"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_bundle(self, **overrides):
        bundle = {
            "schema_version": "1.0",
            "dataset_version": "test-1",
            "core_version": "0.3",
            "split": "held_out_evaluation",
            "human_review_status": "approved",
            "test_set_frozen": True,
            "approved_by": "review-team",
            "approved_at": "2026-11-24T00:00:00Z",
            "cases": [
                {"id": f"SYNTH-{index:03d}", "prompt": f"Synthetic prompt {index}."}
                for index in range(1, 16)
            ],
        }
        bundle.update(overrides)
        self.input_path.write_text(json.dumps(bundle), encoding="utf-8")

    def run_with(self, model):
        return run_m0(
            input_path=self.input_path,
            output_dir=self.output_dir,
            model_id=MODEL_ID,
            revision=REVISION,
            adapter=model,
            runtime_metadata={"backend": "mock", "version": "test"},
        )

    def test_runs_approved_synthetic_input_and_records_provenance(self):
        self.write_bundle()
        model = MockModel()

        manifest_path = self.run_with(model)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        output_path = manifest_path.parent / "outputs.jsonl"
        outputs = [
            json.loads(line)
            for line in output_path.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(model.calls), 15)
        self.assertEqual(model.calls[0][0:2], (SYSTEM_PROMPT, "Synthetic prompt 1."))
        self.assertEqual(model.calls[0][2], {"do_sample": False, "max_new_tokens": 512, "num_beams": 1})
        self.assertEqual(model.calls[0][3], SEED)
        self.assertEqual(len(outputs), 15)
        self.assertEqual(outputs[0]["response"], "mock response for Synthetic prompt 1.")
        self.assertEqual(manifest["model"], {"id": MODEL_ID, "revision": REVISION})
        self.assertEqual(manifest["input"]["core_version"], "0.3")
        self.assertEqual(manifest["input"]["case_ids"], [f"SYNTH-{index:03d}" for index in range(1, 16)])
        self.assertEqual(outputs[0]["run_id"], manifest["run_id"])
        self.assertEqual(manifest["input"]["sha256"], hashlib.sha256(self.input_path.read_bytes()).hexdigest())
        self.assertEqual(manifest["inference"]["seed"], SEED)
        self.assertEqual(manifest["output"]["sha256"], hashlib.sha256(output_path.read_bytes()).hexdigest())
        self.assertEqual(manifest["runtime"]["adapter"]["backend"], "mock")

    def test_pending_or_unfrozen_input_is_rejected_before_model_call(self):
        for overrides in (
            {"human_review_status": "pending"},
            {"test_set_frozen": False},
        ):
            with self.subTest(overrides=overrides):
                self.write_bundle(**overrides)
                model = MockModel()
                with self.assertRaises(PermissionError):
                    self.run_with(model)
                self.assertEqual(model.calls, [])
                self.assertFalse(self.output_dir.exists())

    def test_case_metadata_cannot_leak_into_model_input(self):
        self.write_bundle(
            cases=[{"id": "SYNTH-001", "prompt": "Prompt", "criteria": "secret"}]
            + [{"id": f"SYNTH-{index:03d}", "prompt": "Synthetic prompt."} for index in range(2, 16)]
        )
        model = MockModel()

        with self.assertRaises(ValueError):
            self.run_with(model)
        self.assertEqual(model.calls, [])

    def test_partial_frozen_bundle_is_rejected(self):
        self.write_bundle(cases=[{"id": "SYNTH-001", "prompt": "Synthetic prompt."}])
        model = MockModel()

        with self.assertRaises(ValueError):
            self.run_with(model)
        self.assertEqual(model.calls, [])

    def test_revision_must_be_an_immutable_commit_sha(self):
        self.write_bundle()
        model = MockModel()
        with self.assertRaises(ValueError):
            run_m0(
                input_path=self.input_path,
                output_dir=self.output_dir,
                model_id=MODEL_ID,
                revision="main",
                adapter=model,
                runtime_metadata={"backend": "mock"},
            )
        self.assertEqual(model.calls, [])

    def test_model_errors_are_saved_per_case(self):
        self.write_bundle()

        class FailingModel(MockModel):
            def generate(self, **kwargs):
                raise RuntimeError("mock failure")

        manifest_path = self.run_with(FailingModel())
        output = [
            json.loads(line)
            for line in (manifest_path.parent / "outputs.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(output), 15)
        self.assertEqual(output[0]["error"], {"type": "RuntimeError", "message": "mock failure"})


if __name__ == "__main__":
    unittest.main()