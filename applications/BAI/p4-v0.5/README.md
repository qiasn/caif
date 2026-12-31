# P4.3.1 · 倫理重要性檢索

P4.3 displayed recent eligible topic matches. Its Week 8 omission of older
corrections had a separate cause. The saved approvals were cleared or expired.
The new ranking does not change that decision.

## Retrieval-only benchmark

The 30, 100, and 300-record fixtures represent separate fictional households.
Six query types are scored against a frozen editorial answer key. A separate
development case is available. The ranker receives an explicit query object
without gold fields, and never reads the answer key. The gold labels are
synthetic and lack independent human adjudication.

All methods share subject, authorization, lifecycle, and instruction-marker
screening. A orders eligible records by recency. B implements the same
topic-filter then recency pattern as P4.3 for the synthetic domains. The Week 8
adapter calls the original P4.3 importer directly to obtain its actual B result.
C matches curated dilemma features, prioritizes relevant corrections and
explicit user commitments, suppresses older statements on corrected topics,
and limits redundant same-topic selection. It retrieves up to five rows under
a 1,600-byte serialized memory budget. The report separately measures the
memory evidence's actual tokens with the pinned tokenizer, excluding model
instructions and other context. Text remains untrusted data. Pattern screening
does not establish general prompt-injection resistance.

`benchmark-results.json` records all query IDs, selections, metrics, token
counts, and 15-repeat median CPU timings. Fixed-five precision uses five
slots, with empty slots counting as misses. Returned-item precision uses the
actual result size. Recall uses all editorially relevant records, four per
query, and critical recall uses the two marked critical. The code is linear
in filtering and sorts the remaining candidates. Histories of 1,000 records
or more are not benchmarked.

The annotated synthetic histories have clean decision features and purposely
dense irrelevant recent records. The measured advantage applies to this
test set. It does not establish extraction quality in free-form stories,
model-quality gains, better ethical conduct, or performance on new topics.

## Launch

From Ubuntu (offline fixture and retrieval view, no model weights loaded):

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.5/salience_server.py \
  --source-checkpoint /mnt/ai-models/bai-evaluation/p42-session.wfqg8T/progress.sqlite
```

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18779:127.0.0.1:8779 CAIF-Ubuntu
```

Open [Chrome on port 18779](http://127.0.0.1:18779/) and select
**查看研究比較 → 倫理記憶檢索比較**. All three retrieval methods can be inspected
without clicking **查看 BAI 建議**. That button uses C through the existing
P4.3 governance and proposal validation. The source checkpoint is read-only.
P4.3.1 does not modify the saved P4.3 answers. With the existing local LIVE
environment from the P4.3 README, an optional `--live` runs one new governed
S/M pair. No new GPU inference was performed during development.

The Ubuntu command above starts FIXTURE mode. Clicking **查看 BAI 建議**
there generates a scripted S/M demonstration without constructing or
sending Qwen prompts. The selected memory IDs are retrieval results.
**查看研究比較** distinguishes those from the inputs of a LIVE generation.
Completed advice is kept in the current server session. No served P4.3.1
result is loaded from the older P4.3 result checkpoint.
