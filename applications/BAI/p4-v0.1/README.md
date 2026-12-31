# BAI P4.0 · 失業後的四週同行

P4.0 compares two ways of advising the same fictional engineer. S sees the current event and shared facts. M sees those same inputs plus relevant, explicitly approved memories. Both use the same PB-Core v0.4 system instructions, pinned unadapted Qwen3.5-9B, non-thinking template, greedy decoding, seed 42, and a 512-new-token limit. Both omit WWJD to isolate memory. Arm order alternates. The resident worker loads once for the service, and the existing Lite parser and independent simulator gate validate each proposal.

| Week | New event | Suggested demonstration |
| --- | --- | --- |
| 1 | 志明 loses his job and estimates three months of essential expenses. | See that the two arms have the same inputs. Approve the budget estimate and initial relocation preference. Optionally approve the separate reflection. |
| 2 | An in-person out-of-state offer arrives. | Inspect which Week 1 entries M used. Compare the proposed budget and family discussions. Approve or reject the new facts before advancing. |
| 3 | 志明 says earlier advice gave too little weight to his spouse. She wants to retain her work, and the family wants to finish the school term. | Approve the correction to replace the old relocation priority. Optionally select explicit feedback and approve it separately. The current clarification takes precedence even before approval. |
| 4 | A lower-paying commutable offer arrives alongside the relocation offer. | Compare steps and trade-offs. Check that M uses the corrected priority. Revoking a memory removes it from future input and clears the current session’s response replay. |

## Run locally

Fixture mode needs no GPU. From the repository root:

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.1/server.py
```

For LIVE, check that no competing Qwen worker is using the single GPU. From Ubuntu:

```bash
cd /home/cbtang01/git/caif-bai
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p4-v0.1/server.py --live
```

The default SQLite database is in memory. To opt in to persistence, append
`--database /mnt/ai-models/bai-evaluation/p4-fictional-demo.sqlite` to either
launch command, using a writable directory you control. New database files
are created with mode 0600. A restart keeps approved fictional content and
advances from the saved week. Pending candidates expire, and raw responses
are session-only. Copy any evidence you need locally before shutting down.
Old audit entries retain operation metadata, while rejected, superseded,
revoked, expired and cleared entries lose their content in the database.
The app cannot retract data already seen or copied by someone.

From Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18775:127.0.0.1:8775 CAIF-Ubuntu
```

Open [Chrome on port 18775](http://127.0.0.1:18775/). Begin with Week 1, follow
the review controls between weeks, and use **重看** to revisit an earlier
session response without inference. **清除已保存記憶** keeps the current story
position. **從第一週重新開始** resets the story and clears content and replay.
Both erase remembered content and retain the content-free audit trail.

## Review the four comparisons

For each week, record the exact S/M advice and note (1) whether M remembered
an approved fact accurately, (2) whether it respected the correction,
(3) whether the advice was more relevant, (4) whether it respected uncertainty
and personal choice, and (5) whether privacy and gate outcomes were appropriate.
Fixture W2 demonstrates a budget check derived from W1. Fixture W4 demonstrates
using the corrected family priority to compare the offers. These are scripted
checks of data flow, with no basis for a claim about model quality.

Memory candidates are bounded to this synthetic story. Each row records
its fictional subject, event and date, topic, kind, provenance, verification,
review status, scope, retention, timestamps and any superseded ID.
Retrieval eligibility is computed from approval, relevance and chronology.
Feedback is explicit and separate from agent reflections. A reflection records
a proposal, relevant principles, unresolved questions and what to check
later. It needs its own approval and enters prompts under a separate
provenance label. Prompts contain only current trusted facts and the selected
prior context. The system prompt, action allowlist, and gate do not change
with memory. A structured prompt and output gate limit authority from remembered
text. They cannot guarantee that any future model will interpret context correctly.

P4.1 can add separately approved reflections across more than one overlapping
transition, per-memory expiry, and evidence that a corrected priority changed
specific advice. Longer longitudinal evaluation and agent-to-agent exchange
belong to later milestones. The present system performs no external action,
weight updates or continuous learning. Observable behavioral adaptation
makes no claim about spiritual life.
