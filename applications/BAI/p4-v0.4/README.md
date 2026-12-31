# BAI P4.3 · 倫理知識治理

A single-event prototype for Week 8. Zhih-Ming confirms two office days and
still needs to verify benefits. Consider the trade-offs among income,
commuting and family responsibilities. Guided Mode shows the actual proposal,
the gate outcome, and **查看建議依據**. Research Mode compares S (event and
common sources) and M (same inputs plus authorized memory). No external
action or communication is available.

## Launch

Fixture mode:

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.4/knowledge_server.py
```

LIVE mode with the existing fictional checkpoint and a separate optional
P4.3 checkpoint:

```bash
cd /home/cbtang01/git/caif-bai
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p4-v0.4/knowledge_server.py --live \
  --source-checkpoint /mnt/ai-models/bai-evaluation/p42-session.wfqg8T/progress.sqlite \
  --checkpoint /mnt/ai-models/bai-evaluation/p43-week8-progress.sqlite
```

The source checkpoint is optional and always opened read-only. Keep the
same source and mode when reopening P4.3 results. A changed memory selection
or source fingerprint requires a separate result file. An existing P4.2
checkpoint can never serve as the P4.3 destination. The server runs one
comparison on demand. Its two arms share one initialized model. Fixture
mode runs no inference and records no claims of model source use.

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18778:127.0.0.1:8778 CAIF-Ubuntu
```

Open [Windows Chrome](http://127.0.0.1:18778/), choose **查看 BAI 建議**,
then expand **查看建議依據**. **查看研究比較** shows both arms, actual outputs,
the metadata passed to each arm, and the diagnostic scorecard.

## Source governance

The registry stores ID, collection, title, origin, content type, original
or derived expression, provenance, version, hash, rights, allowed uses,
deployment scope, approval, principle and situation links, and withdrawal
status. Eligibility is computed from these fields before text enters a
prompt. Personal memory has a separate category and requires the active,
relevant, earlier user statement from the approved session. Pending,
superseded, expired, revoked and agent-authored memory is excluded. This
demonstration imports eligible material read-only and creates no new personal
memory. Change approvals in the original workflow and use a new P4.3 result
file for the changed input.

Trusted requirements and current consent govern actions. PB-Core is the
editorial normative framework. Contextual cases, user memory and model
reflections have different evidentiary roles. The prompt treats contextual
text as data. The output still requires strict schema validation and the
existing deterministic gate. Structured citations contain canonical
addresses only. A valid address establishes neither wording nor interpretation.

Relationship records carry source/target IDs, type, explanation, provenance,
review status and approval. Only explicitly reviewed edges are used. An
agent proposal remains pending. The conflict record gives competing
considerations, uncertainties, two defensible options and human decision
authority. It does not tally moral weights.

WWJD returns zero by design. The exact prior P3.2.1 ranker retains cutoff 12
and its original annotations and approval scope. Week 8 is not a registered
ranker event and the current authorization covers P3 comparative inference
only. P4.3 therefore loads no WWJD example text and runs no replacement
ranker. A later P4 activation needs a separate permission record and
independent Week 8 feature review.

Champion is a synthetic registry-only entry. Future review must identify
whether each item is original owner expression, an adaptation or reproduced
speaker expression, document the source and edition, specify rights and
use limits, and require approval before retrieval. Public posting is not
rights clearance. No sermon text was imported. No private materials or
model weights are required in a source package. The runnable source bundle
still needs the local dependency set documented by P4.2.

The diagnostic scorecard records authorization, relevance, unresolved
conflicts, provenance and gate outcomes. A supplied source is distinct
from a source literally mentioned in a proposal. This demonstration cannot
establish causal influence or comparative ethical quality.

### Review an existing result

In **查看研究比較**, each arm distinguishes eligible sources, sources actually
supplied, explicit IDs or literal matches in the recommendation, and sources
left out. These checks cannot establish semantic or causal use. Expand
**查看目前的記憶篩選與關係** to see exclusion reasons, including previous approval
followed by clearing or candidates expiring before approval. Current audit
relationships are separate from the immutable relationships recorded with
the original inference. A compatible saved result opens without generation.
