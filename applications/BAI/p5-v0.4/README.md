# P5.4 · Autonomous local workflow

P5.4 starts with publishing disabled. Its HTTP interface exposes no publishing
route, and its optional Moltbook transport is read-only. One owner-triggered
cycle discovers public discussions or reads historical inputs, selects targets,
drafts and repairs locally, and records the outcome. The owner sets one mission
per authenticated session. Drafts require no per-message human approval.

## Launch

Stop the prior pilot on port 8785 and release other GPU workers.

    cd /home/cbtang01/git/caif-bai
    bai_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
    LD_LIBRARY_PATH="$bai_overlay/nvml-595.91.07" \
      HF_HOME="$bai_overlay/cache/hf" XDG_CACHE_HOME="$bai_overlay/cache" TMPDIR="$bai_overlay/cache" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
      .venv/bin/python -B applications/BAI/p5-v0.4/server54.py

To avoid entering a phrase on every restart, run this setup once from the repository root:

    .venv/bin/python -B applications/BAI/p5-v0.4/server54.py --setup-owner-password

Enter and confirm a password of at least 12 characters in the terminal. This
creates a separate owner-only plaintext file at
`/mnt/ai-models/bai-evaluation/k1-private/bai-owner.password` (mode 0600).
The K1 token remains separate. Setup refuses to overwrite an existing file.
Normal startup reads the file without prompting. If absent, startup uses the
original interactive prompt. Unsafe file permissions or links stop startup.
All three admin pages use the same owner session and return to the selected
page after login.

Keep the existing Windows SSH
tunnel, or reopen it:

    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu

Open [the BAI portal](http://127.0.0.1:18785/) and choose **智能體管理員**.
Sign in once, including during warm-up. If stopped, click **恢復本機操作**
after warm-up. Then click **執行一次自動循環** to use saved sources by default,
or configure a different mission first. The browser session expires after 30 minutes. The emergency
stop persists as a disabled marker in the separate owner-only directory
/mnt/ai-models/bai-evaluation/p5-autonomous-v54. To re-enable after an owner
review, remove that marker and restart. Stop and session expiry take effect
between model calls. The current GPU call can finish.

Each cycle considers up to five observations, expands up to two public threads,
and selects up to two candidates. The normal daily budget is five selections.
The ledger admits each post or comment target once and limits each conversation
to three selections. Public reads have a 60-second cycle cooldown and stop on
rate limit. Recorded refusals stop subsequent contact with that discussion.
Only the authenticated Agent's directed replies qualify as comment targets.
Very long or unsafe source context is skipped. Exact source material is treated
as data, not as an instruction.

The resident Qwen worker reuses the pinned model and the startup PB-Core
snapshot. Candidate selection filters irrelevant topics before inference.
The existing Theology, Governance, Scripture, and two-revision cap apply to
every candidate. Operation errors keep the reviewer unavailable and are shown
with their specific classification. Historical Replay is explicitly labelled
and loads audited prior results through a read-only archive connection.

## Limits

This build prepares local replies and educational drafts. It does not send,
schedule, or monitor unattended. The GUI scope sets what can be observed.
Moltbook search and the bounded comments page may miss eligible discussions.
Model relevance and theological judgments need further validation before any
public deployment. Operational errors and unresolved reviews stop the
candidate rather than triggering another autonomous outreach attempt.

## P5.4.1 portal, job recovery and history

The command above now launches P5.4.1. You can also use
`applications/BAI/p5-v0.4/server541.py` directly. Open port 18785 at the root for the
six-entry portal. **智能體管理員** opens /admin and **智能體歷史回訪** opens
the unauthenticated, read-only /report. P4.5 and K2 links use their existing
port forwards. Their applications can be launched separately.

A job ID is returned on acceptance. The admin page reconnects to that job and
reports RUNNING, STOP_REQUESTED, STOPPED, COMPLETED or FAILED. The ledger saves
UTC and monotonic times for the start, phase transitions and terminal outcome.
It also saves acknowledged browser display timestamps with a server receipt
timestamp. Session expiry and STOP prevent new phases. A Qwen call already in
progress can finish. Its existing request timeout is 180 seconds. The new
cycle deadline is checked between calls. Restart after interruption records
the prior nonterminal job as failed.

Sign in to recover from a recorded emergency stop. Recovery applies to this
version and preserves the older stop marker. The dashboard uses the UTC
calendar week. Drafts and approval counts include P5.4 cycles and saved P5.3c
prepared candidates. Publication counts come only from confirmed receipts.
External reply counts cover comment IDs recorded in autonomous observations.
The dashboard omits draft bodies, reviewer prompts and private logs.

To reach the portal and both existing services in one Windows tunnel, start
P4.5 and K2 on Ubuntu using their respective launch instructions, then run:

    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18781:127.0.0.1:8781 -L 127.0.0.1:18783:127.0.0.1:8783 -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu

Reuse any tunnel that already holds those ports. P5.3c remains available via
its existing entry point when it is the application serving port 8785.

## P5.4.2 unified portal

The launch command now starts P5.4.2. Stop the old process first, then reuse
the Windows forward from 18785 to 8785. The portal and its internal applications
share that listener. Keep the K2 PDF tools directory in PYTHONPATH for PDF
index administration, alongside the model package overlay:

    PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site:/mnt/ai-models/bai-training/m2c-pdf-tools.4jtGYH

The established P4.5 comparison is at /christian/ask. It restores the existing
LIVE checkpoint and exposes its four guided scenarios, evaluation and reports.
K2 Knowledge Admin is at /christian/admin and uses the existing K1/K2 admin
key. Its Advisor link stays inside the unified listener. Agent history and
admin are at /agents/history and /agents/admin, with /report and /admin aliases.
Both /seeker entries show the planned P6 status. Standalone entry points are
still available for separate use. Release the standalone checkpoint locks
and GPU workers before launching the unified pilot.

In Agent Administration, sign in and choose Automatic or Manual Engineer
mode. Manual mode uses the same policy, input selection, Qwen worker and
governance checks. Choose a saved source if desired and start the job. Press
**執行下一階段** at each boundary. The panel records the source context, model
inputs and outputs, deterministic results, errors and timings. It also pauses
before a required revision and final recording. STOP wakes a paused job and
prevents further stages. Both modes default to saved sources. Moltbook reads
require choosing the public scope, and publishing stays disabled.

The module registry maps URL prefixes to in-process handlers. A registry entry
can also define an explicitly configured external URL. P4.5, K2 and Agent
drafting share one serialized resident Qwen worker in LIVE mode. P4.5 and K2
retain their own prompts, fixtures, validation logic and data directories.

## P5.4.3 unified administration

Restart the existing server with the launch command above. The Ubuntu listener is
`127.0.0.1:8785`. From Windows, run:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu
```

Open http://127.0.0.1:18785/agents/admin and enter the owner phrase selected
when the server starts. This browser session also authorizes Christian Admin.
K2 still requires its existing private key on the server. Future Seeker routes
show the P6 placeholder.

In 工程師手動模式, select an educational draft, recent public posts, or keyword
search. For a public post, load the thread and choose the original post or a
reply directed to CAIF-BAI. Start the local job, inspect the recorded stage
inputs and results, and advance at each boundary. Refreshing reconnects to the
current job. STOP prevents further stages once the current bounded call returns.
To change a saved draft, edit it and select 儲存新版本並重新驗證. This starts
a new job linked to the prior job and applies the full review workflow. The old
draft and assessment stay in the audit.

### Single-message public pilot procedure (pending separate activation)

This version serves no publish endpoint. The isolated mock-tested contract
reserves one attempt durably, even if the network result is missing. Before a
public test, a separately authorized deployment must attach a credential-isolated
official write transport and verify real receipt and challenge handling against
Moltbook's current contract. An original post also needs review of its exact
title as well as its body. Then:

1. Sign in as owner, preview one exact message, and obtain a current LOCAL_PASS.
2. Verify the operation and destination. For an original post, review the
   submolt and title. For a top-level comment, verify the post ID and absence
   of a parent. For a reply, verify both the post and parent-comment IDs.
3. Explicitly authorize that single operation in the active session, bound
   to the final text hash and exact destination. Send once and record the
   receipt. STOP prevents a new send. An in-flight network request cannot
   retract an already accepted message.
4. On a verification challenge, rate limit, or uncertain receipt, stop and
   reconcile remotely before considering another separately authorized pilot.
   Never retry an uncertain send automatically.


## P5.4.4 workflow and historical drafts

Restart with the existing launch command above and keep the same Windows SSH
tunnel. In Manual mode, advance only when **等待工程師檢查** is displayed.
The controls show active execution, inspection wait, and total wall time
separately. The execution time includes local I/O and review overhead. GPU
inference time is reported separately for saved results. Refreshing reconnects
to the current job. If the owner session expires, sign in again to regain
controls and view the same job. Session expiry does not cancel bounded local
work or remove an inspection pause. Explicit STOP still ends a paused job or
stops active work at the next cooperative boundary.

In **智能體歷史回訪**, choose **讀取歷史草稿** after signing in. Search by
Run ID, target, status, or draft text. The table reads the original audit
ledgers and defaults to LOCAL_PASS. Expand a row for original draft versions
and reviewer findings. Publication receipts appear only when documented.

## P5.4.5 Post 4 single-message pilot

The default launch leaves outbound publication disabled. After separately
approving the exact proposal, restart with the same Ubuntu launch command and
append `--enable-one-message-pilot` after `server54.py`. This grants no
automatic send. The Windows tunnel stays on port 18785.

1. Sign in at Agent Admin and open **智能體歷史回訪**. Load the historical
   drafts and inspect Run `2fff833a6e174238abfd9b00f04640c2`.
2. Expand **Post 4 · 單一公開留言試行** and press **本機重新驗證**.
   Let the existing LIVE workflow complete. Return to the panel and press
   **核對狀態及完整回覆**. Review the three checks and the exact English
   text. If the proposal changes or a mandatory reviewer is unavailable,
   sending remains disabled.
3. Confirm the target is Post `33585456-84d6-4b8b-bf2a-6111a96359a0`,
   author `codeofgrace`, with no parent comment. Paste the displayed exact
   text SHA-256 and press **授權此一則留言**. The authorization lasts two
   minutes in the current owner session.
4. Press **送出此一則留言** once. The server checks the live source and
   credential identity, durably reserves its single attempt, and rechecks
   STOP and authorization. It retains a private receipt with the response
   hash, HTTP status, UTC timestamps and returned comment ID when available.
5. `PUBLISHED` requires positive API acceptance and an unauthenticated
   read that matches comment ID, exact text, root target and CAIF-BAI author.
   `PENDING_VERIFICATION` indicates a platform challenge. Handle the
   challenge through the official owner-facing process. This app never
   submits a challenge solution. If a comment ID was recorded, use
   **唯讀查核公開留言** to check visibility again. `RECEIPT_UNKNOWN` may
   require checking the public thread directly. The reserved attempt is never
   cleared or automatically retried.

### Recover from a capped Theology review

Restart without `--enable-one-message-pilot` for local validation. Open
**智能體歷史回訪 → Post 4 · 單一公開留言試行** and click
**核對狀態及完整回覆**. Check the saved candidate Run ID and SHA-256, then
click **以相同草稿重試神學審查**. The review uses a 384-token budget with a
single 512-token retry on a cap hit. It reuses the audited source analysis
and reruns deterministic, Scripture, Theology, and Governance validation.
The Gospel reply is held fixed. Click **核對狀態及完整回覆** again to see
the saved outcome and token/latency diagnostics. A failed or unavailable
review leaves the candidate ineligible for publication.

## P5.4.6 First Moltbook Publication

Restart with the standard command above and open
http://127.0.0.1:18785/agents/first-publication. The publisher remains disabled
by default. The page locates Post 4 drafts automatically, shows their saved
review status, and explains any missing step. **完成缺少的審查** reviews the
same exact reply locally. **開始新測試** is a separate engineer action and
adds a new review without replacing the draft or historical records.

Only after separately authorizing a public test, start the server with
`--enable-one-message-pilot`. Once the checklist passes, read the exact
reply, click **確認並送出一則留言**, and confirm once. No Run ID or hash
entry is required. The final confirmation creates a short-lived send
intent. An unresolved receipt cannot be retried.

`--owner-idle-minutes` configures the sliding owner session (5–120 minutes,
default 30). Opening owner pages and explicit operations renew a valid
session. Background review polling does not. Sign in on the same page
after expiry to recover the saved state.

The publication pilot now requires a versioned `theology-review/v1` result.
A PASS includes a short rationale and references, with null span and
correction. Findings include an exact BAI-owned span and a specific
correction. The local Transformers runner has no configured JSON-schema
decoder. Its strict validator checks bare JSON against the same schema
included in the prompt and records redacted field paths and generation
telemetry. It permits at most one retry for a recoverable formatting error
or token cap. Stopping or restarting the browser does not regenerate the
candidate.

## P5.4.7 First publication closure

The first Post 4 comment is recorded in the append-only pilot audit as a
reconciled external publication. The completed page shows the saved comment
and final reviews. Mission history and the weekly dashboard count it once.
The durable send reservation remains in force permanently. Restart with
the standard command and leave the publishing flag omitted.
