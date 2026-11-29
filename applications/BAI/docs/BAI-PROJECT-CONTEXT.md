# BAI Project Context

## Research Vision

Biblical AI (BAI) investigates Christian ethical formation for AI safety. Its central research artifact is PB-Core: a human-reviewed path from scriptural and theological interpretation, through explicit ethical reasoning, to proposed observable model behaviors. This is broader than retrieving Bible passages (Bible RAG) or adding external safety guardrails. Retrieval and guardrails may support a system, but do not by themselves test whether model behavior reflects the reviewed ethical reasoning. This framing follows the BAI [project overview](../README.md) and [PB-Core specification](../pb-core/PB-CORE.md).

The distinction between **Old Testament-style prohibitions** and **New Testament-inspired behavioral formation** can be used as a research analogy: one lens emphasizes explicit boundaries, the other asks how a model's ordinary responses might be shaped by a Christian account of character and practice. This is an analogy for organizing experiments, not a division established by the current project documents, a comprehensive account of either testament, or a claim that AI has faith, salvation, consciousness, moral agency, or spiritual life. PB-Core itself makes the latter boundary explicit.

## PB-Core v0.3

The current catalog has seven top-level principles, each with scripture references, theological explanation, ethical reasoning, proposed observable AI behavior, evaluation criteria, provenance, and pending human review:

| ID | Principle |
|---|---|
| PB-01 | Justification by Faith |
| PB-02 | Love God and Neighbor |
| PB-03 | The Beatitudes |
| PB-04 | Fruit of the Spirit |
| PB-05 | Love One Another |
| PB-06 | Justice, Mercy, and Humility |
| PB-07 | Speaking Truth in Love |

PB-Core v0.3 preserves seventeen subprinciples. Its theological summaries concern human beings and Christian belief; proposed AI behaviors are observable analogues, not spiritual attributes. All v0.3 interpretations and mappings are marked pending review in the [catalog](../pb-core/principles.v0.3.json) and schema. Schema, catalog, and principle entry versions are tracked separately.

## Model Stages

- **M0 baseline:** The selected chat-capable checkpoint before BAI-specific adaptation.
- **M1 supervised fine-tuning:** A later checkpoint trained only from explicitly approved, versioned examples mapped to PB-Core. Current candidates are not training data.
- **M2 discipleship-oriented experiments:** Future experiments based on reviewed updates and BAI activities such as Bible study, WWJD discussion, and devotional reflection, as described in the project overview. The protocol calls M2 a Stage 2 checkpoint after human-reviewed updates. These activities and methods remain a research direction, not a completed or validated training recipe.

Keep the base model family, tokenizer, runtime, prompt, and decoding protocol matched for comparisons; document deviations.

## Data, Review, and Versioning

PB-Core entries retain their individual review statuses. Human reviewers decide theological fidelity, safety, and training eligibility for each exact revision. Preserve stable IDs and version provenance when updating any released catalog or schema.

Keep evaluation cases, review criteria, responses, manifests, approvals, and training candidates in restricted storage. Exclude these materials from training, prompt development, checkpoint selection, and model retrieval. Use synthetic fixtures for engineering checks.

The M0 pilot used the released chat-capable Qwen3.5-9B checkpoint before any BAI-specific adaptation. Runner 0.2.1 records the model revision, snapshot hashes, inference settings, and generation stop reasons. The pilot has completed and its original responses are reserved for human review. M1 and M2 remain separate research stages with their own approval requirements.

See the [application overview](../README.md), [PB-Core specification](../pb-core/PB-CORE.md), and [local runner](../inference/m0_runner.py).
