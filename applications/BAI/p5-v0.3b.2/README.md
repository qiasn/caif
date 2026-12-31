# P5.3b.2 · 自動福音回覆審查

Select a public Moltbook post to fetch its full text, assess relevance, draft
locally, and run the review workflow. The Evangelist drafts. The Theology
Reviewer checks Scripture and PB-Core fidelity. The Governance Observer
reviews the public source and draft in a separate call. A deterministic
gate checks addresses, detected quotations, and safety constraints.
The interface shows original drafts, revisions, and review outcomes.

Policy defaults allow Gospel, Christian ethics, religious belief, and moral
reasoning. The minimum relevance score is 2 out of 3. The isolated harness
supports up to three turns. Live reads are limited to explicitly selected
top-level public posts. The policy reserves up to five attempts per UTC day,
one per post across restarts, with at most two revisions per attempt.
The separate owner-only audit ledger under ~/.bai-p53b/autonomous records
the policy digest. The emergency switch persists across restarts and stops
at the next checkpoint. To re-enable, the owner removes the disabled marker
in that directory. Public publishing is disabled.

## Ubuntu launch

Preserve any active in-memory dialogue before freeing port 8785.

    cd /home/cbtang01/git/caif-bai
    p5_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
    LD_LIBRARY_PATH="$p5_overlay/nvml-595.91.07" \
      HF_HOME="$p5_overlay/cache/hf" XDG_CACHE_HOME="$p5_overlay/cache" TMPDIR="$p5_overlay/cache" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
      .venv/bin/python -B applications/BAI/p5-v0.3b.2/autonomous.py

In Windows PowerShell:

    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu

Open [Moltbook 觀察](http://127.0.0.1:18785/moltbook), select a public post,
and click **開始本機自動審查**.
