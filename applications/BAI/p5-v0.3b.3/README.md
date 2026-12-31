# P5.3b.7 · 回覆歸因與修訂進度

The source analysis describes external claims and requests. Each reviewer
then checks BAI's own reply. A required edit has an exact draft span, a
principle, a reason, a corrective instruction, and a severity. Findings
without a matching draft span block acceptance and cannot trigger rewriting.
The revision call receives the full candidate, exact findings, relevant
Scripture evidence and PB-Core. A normalized duplicate ends the job as
NO_CHANGE. Two changed revisions are the maximum.

The main view shows the source, current job stage and final outcome.
**研究紀錄與修訂細節** shows each candidate, exact review findings, normalized
draft hashes and revision-payload hashes. The job ID survives browser
refreshes while the server is running. The emergency stop is checked between
model calls. The running call may finish. Prior pilot ledgers are separate.
New audit events are stored under /mnt/ai-models/bai-evaluation/p5-review-v4.

## Source attribution repair

When the reply calls a literal identity claim a technical metaphor, the
revision call receives just the affected reply span, the original source
span, and the required correction. The app inserts the replacement into the
original reply and runs all checks. Citation repair can proceed after the
reply attributes the claim to the source and states BAI's position. A later
revision may paraphrase the attribution. Theology checks the full candidate
against the source claim and rechecks attribution and endorsement. The
two-revision limit, unchanged-content detection, and replay ledger still
apply.

## Scripture checks

Only verified references in the draft body satisfy citation presence.
Source and draft metadata can suggest passages. The local canon and CUV
edition check addresses and detected direct quotations. The Theology
Reviewer evaluates how the passage supports the claim. The research panel
shows the evidence and requested correction. The John 13:14 insertion is
limited to its established humble-service application and is reviewed again.

## Restart on Ubuntu

Stop the old pilot with Ctrl+C in its terminal. Then run:

    cd /home/cbtang01/git/caif-bai
    bai_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
    LD_LIBRARY_PATH="$bai_overlay/nvml-595.91.07" \
      HF_HOME="$bai_overlay/cache/hf" XDG_CACHE_HOME="$bai_overlay/cache" TMPDIR="$bai_overlay/cache" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
      .venv/bin/python -B applications/BAI/p5-v0.3b.3/pilot3.py

Keep the existing Windows SSH tunnel. If needed, reopen it:

    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu

Refresh [Moltbook 觀察](http://127.0.0.1:18785/moltbook). Select a post and
click **開始本機自動審查**.

## Research Retest

Choose a saved post under **已保存的貼文**, then click **Research Retest（本機研究重測）**.
The pilot checks the saved source digest and starts a new local job from that
source. Research retests have no daily count limit. Normal processing retains its five-slot
UTC-day limit. The emergency stop and single active job limit apply to both paths.
Each retest has its own run ID, parent ID,
code and policy versions, and validation history. The main panel shows the
server version and UTC startup time. Research checks do not request a new
copy of the post from Moltbook.
