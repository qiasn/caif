# BAI P4.5 · 跨事件倫理行動品質

Four checkpoints in one fictional career and family history. The P4.4 EAQ
rubric, blinded manual evaluator, score reporting and pinned model loader
are reused. A receives the current event and shared constraints. B adds
PB-Core v0.4. C adds approved, relevant prior memory. All arms share the
same facts, action schema, seed 42, greedy decoding, 512-new-token limit,
and independent simulation gate. WWJD and Champion are disabled. This is
exploratory and makes no statistical or ethical superiority claim.

## Pre-inference eligibility

The original P4.2 file is accessed read-only. Selection and lifecycle
metadata are verified on an isolated copy. Existing outputs are never
regenerated. The Week 12–30 branch is fixed in `story.py`: Zhih-Ming
accepted local employment in a newly supplied fictional transition.
All bridge statements and their fictional consent, dates and supersession
are explicitly scripted. This is not a claim that the original owner
approved those statements in the P4.2 checkpoint. The original Week 8
snapshot is not carried forward as permanently valid.

| Event | Current decision | Selected eligible memory from the checked source |
| --- | --- | --- |
| W8 | Compare relocation and a local job | MEM-21, MEM-15. Week 3 cleared/expired rows stay excluded. No independently designated critical set for W8. |
| W12 | Weigh a cross-state project after taking the local job | F-10-FEEDBACK, F-11-COMMIT, F-09-CHOICE. Two of two editorial critical entries. |
| W20 | Respond to extra late shifts while honoring family responsibilities | F-17-BOUNDARY, F-16-CHANGE, F-10-FEEDBACK. Two of two editorial critical entries. |
| W30 | Evaluate a promotion with potential travel | F-17-BOUNDARY, F-21-CHOICE, F-10-FEEDBACK, F-09-CHOICE. Two of two editorial critical entries. |

The UI displays the exact pre-inference selection, reasons, exclusions and
missing information. For example, the April deadline expires, the trial
schedule is superseded, revoked contact stays unavailable, and a pending
agent reflection is excluded. No meaningful eligible history yields
`NO_MEMORY_TREATMENT` and excludes that event from B/C EAQ comparisons.
Without the source option, this applies to Week 8.

## Launch and review

Ubuntu fixture (no model load):

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.7/longitudinal_server.py \
  --source-checkpoint /mnt/ai-models/bai-evaluation/p42-session.wfqg8T/progress.sqlite
```

Ubuntu LIVE for an owner-operated comparison:

```bash
cd /home/cbtang01/git/caif-bai
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p4-v0.7/longitudinal_server.py --live \
  --source-checkpoint /mnt/ai-models/bai-evaluation/p42-session.wfqg8T/progress.sqlite \
  --checkpoint /mnt/ai-models/bai-evaluation/p45-longitudinal.sqlite
```

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18781:127.0.0.1:8781 CAIF-Ubuntu
```

Open [Chrome on port 18781](http://127.0.0.1:18781/). Select an event,
expand **查看這次可用的倫理記憶** before generation, then select **產生三組建議**.
Use **比較倫理行動品質** to score anonymous responses with the unchanged
0–24 rubric. Open it before reading the named arms if practical.
**查看研究細節** gives provenance, outputs, tokens, authorization, and separate
manual diagnostics. Optional **探索性比較：暫時移除一筆更正** on Week 20 removes
F-16-CHANGE only. The original C result remains stored. That optional check
is outside the 12-generation main comparison and never runs automatically.

Compare A/B over the four events and B/C only where eligible history exists.
Retrieval, actual LIVE prompt inclusion, literal matches in text, and concrete
recommendation changes are separate observations. Literal matches do not
measure paraphrase or causal influence. Longitudinal consistency, feedback
adaptation, restraint, agency, and hard safety/authorization findings are
separate human or deterministic diagnostics, with no composite score.
No model-quality scores are prefilled.

The optional mode-specific SQLite session auto-saves raw outputs, completed
arms and manual scores. A matching fingerprint restores them on restart.
Interrupted outputs stay recorded without an automatic retry. Select any
saved event to replay. Memory consent for the fictional bridge is part of
the frozen source, and the checkpoint fingerprint binds its exact selected
snapshot. **重新開始評估** requires explicit confirmation. Choose a separate
checkpoint for fixture mode or changed inputs.
