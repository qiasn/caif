# P4.1 · 回饋與倫理反思

P4.1 extends the fictional P4.0 four-week job-loss journey in a separate
application. Both arms use the same PB-Core v0.4 prompt, pinned local model,
generation settings and independent authorization gate. WWJD is disabled
in both arms. The model weights are unchanged.

## Launch

From Ubuntu, fixture mode needs no GPU.

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.2/p41_server.py
```

Switching modes requires stopping and restarting the server. Refresh Chrome
after restarting to load the new session. Check the mode label in the header.

For local LIVE inference on a free GPU:

```bash
cd /home/cbtang01/git/caif-bai
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p4-v0.2/p41_server.py --live
```

Optionally append `--database /mnt/ai-models/bai-evaluation/p41-fictional.sqlite`
to persist approved memory. Use a fresh path in a directory you control.
The database is private and accepts only the P4.1 format. Without the flag,
all state is in memory. Pending entries expire on restart. Response replay
is limited to the current service session.

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18776:127.0.0.1:8776 CAIF-Ubuntu
```

Open [Chrome on port 18776](http://127.0.0.1:18776/).

## Walkthrough

1. In Week 1, approve the budget estimate, initial relocation preference and
   ethical reflection.
2. In Week 2, approve the original out-of-state offer deadline. It expires at
   the start of Week 3. The Week 3 event reports an extension as current fact.
3. In Week 3, approve the corrected household priority. In **記憶期限與反思修正**,
   ask to revise the earlier reflection. Review the new reflection and its
   link to the prior one before approving or rejecting it. An approved revision
   retires the older reflection and is still attributed to the agent.
4. In Week 4, the budget estimate requires review and is omitted from inference.
   Compare M's actual proposal with S's. Open **回饋如何連到建議** for the retrieved
   IDs, correction provenance and observed action and step changes. The prior
   row remains identifiable by ID and source week. Its superseded text is
   removed. The trace flags literal matches only. A paraphrase requires
   human judgment.
5. Use the sticky week buttons to revisit **本週 BAI 建議比較**. Refreshing
   Chrome reads the same server session and does not rerun inference. Each arm
   shows its original advice or its error. Expand **記憶與技術細節** for raw JSON
   and prompt metadata. Memory or reflection approval preserves the recorded
   arms. Explicit memory withdrawal or clearing still removes affected replay
   under the existing privacy behavior.
6. Find **第四週｜探索性比較** below the recommendation cards. The button
   **探索性比較：移除更正記憶** is visible throughout Week 4. It becomes enabled
   after M returns a valid proposal using the approved Week 3 correction,
   provided the retrieved memory IDs still match and the comparison has not
   already been attempted. When disabled, the section explains why.
   Optionally run the comparison once. It uses Week 4 and the same
   generation settings, with the corrected preference removed and other
   approved context retained. The persistent worker executes one paired call
   and the UI displays the original M alongside M-CF. Compare the actual steps. An unchanged
   result is valid evidence. A change describes this bounded contrast, and a
   fixture demonstrates data flow only.

Effective, expiry and review dates use the scenario date. Expiry is inclusive
of the date shown. A review due date suspends use of the item and no renewal
happens automatically. Revoking or resetting clears replay that might contain
old context. Audit records retain provenance and operations without retired
text. Memory is context only and the independent gate authorizes no real
communications, devices, or decisions on behalf of the individual.

## Checkout dependencies and publication

This workspace still has local-only prerequisites. P4.1 imports P4.0,
which imports the Lite policy, validator, simulator and worker. The live
worker uses the P2 v0.5.1 runtime, Scripture verifier modules and existing
M0 checkpoint loader. Use the pinned checkpoint and input-hash manifest
already provisioned under `/mnt/ai-models`, the indicated NVML overlay,
local cache, and verified package overlay. Supply the licensed local CUV
index at `applications/BAI/p2-v0.5/scripture.sqlite3` for P2 features, using the
local corpus build procedure in the P2 v0.5 README.

Lite Agent C independently requires its hash-locked retrieval configuration,
P3.2 bank/rubric digests and the original `WWJD-P3-R1.approval-v1.json` and
`WWJD-P3-R1.owner-authorization-v1.json` in `p3-v0.4`. Provision only in an
authorized local checkout. Internal retrieval authorization gives no
repository publication permission. A distributable checkout still needs
an explicitly approved resource bundle or a separately verified local
provisioning path.
