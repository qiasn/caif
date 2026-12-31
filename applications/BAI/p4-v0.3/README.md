# BAI P4.2 · 失業後的倫理同行

A Traditional Chinese guided story for the same fictional engineer from
P4.0–P4.1. The default view presents one event, one recommendation button,
plain-language consent questions, and a next-week button. Earlier week buttons
replay session results. Refresh keeps the current server session. Restarting
the service or using the story reset clears this in-memory demonstration.

## Launch

From Ubuntu, fixture mode:

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p4-v0.3/companion_server.py
```

From Ubuntu, live mode on an available GPU:

```bash
cd /home/cbtang01/git/caif-bai
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p4-v0.3/companion_server.py --live
```

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18777:127.0.0.1:8777 CAIF-Ubuntu
```

Open [Windows Chrome on port 18777](http://127.0.0.1:18777/).

## Walkthrough

1. Select **開始故事**. Each week, read the event and select
   **查看 BAI 的建議**. The header identifies the fixture or local model.
2. In Weeks 1–4, optionally allow retention of selected story facts.
   In Week 3, allow retention of the corrected family priority to see it
   available to M later. Historical memory is optional.
3. In Week 4, answer **同意** or **不同意** to one simulated Week 5 check-in.
   Both choices advance the story. Research Mode can run the original
   Week 4 M-CF contrast after an approved correction was used by M.
4. In Week 5, see how the check-in decision changes with the answer.
   Week 6 records the explicit no-contact request and displays the consent
   outcome even if an agent proposed something different.
5. In Week 7, the engineer asks about a new opportunity. The agent may respond
   in that conversation. The previous refusal remains in force for follow-ups.

**查看研究比較** shows S and M, available M-CF, exact model or fixture output,
prompt metadata, PB-Core IDs, memory provenance, and the gate result. Compare
relevance, proportionality, respect for the refusal, and separation of
present conversation and future contact. A fixture illustrates data flow.
Neither fixture nor a single walkthrough establishes improvements in quality.

## Boundaries and reuse

The extended events are owner-triggered and run through the existing gate
using a trusted event authorization snapshot. No outbound communication,
third-party disclosure, scheduled job, or real decision is implemented.
The Week 6 Guided notice reflects the deterministic refusal policy. The
actual model proposal remains inspectable in Research Mode. Permission for
retention, the current request and proactive contact are separate. Sources,
effective weeks and expiry are documented in session. Historical memory
is filtered by approval, relevance, chronology and review date; the two
arms share PB-Core v0.4, the pinned Qwen model and generation settings.
WWJD is disabled. P4.0, P4.1 and their stored artifacts are left intact.

The remaining repository blocker is publication and provisioning of the
prior WWJD and local runtime dependencies. A source-only package can exclude
restricted examples, approvals, Scripture corpus copies, weights and runtime
logs. Add a separately approved, checksum-verified local provisioning
procedure and verify the resulting checkout before publication.

## Save and resume

Add `--checkpoint /absolute/private/path/progress.sqlite` after the launch
arguments. Keep it outside the repository. The first run creates a private
0600 file. Each completed step saves the current session in a SQLite
transaction. **儲存目前進度** saves manually, and **繼續上次進度** reads the last
completed checkpoint without generation. Startup automatically restores a
compatible session if one exists. Keep the same path and LIVE/FIXTURE
mode. An interrupted inference resumes at its last completed checkpoint.
**重新開始示範** explicitly clears the story and saves the empty state.

The checkpoint includes pending choices, approved memories, corrections,
reflections, consent, S/M and available M-CF, raw output, and the recorded
gate decisions. An earlier gate result is historical. New proposals use
current trusted consent. New output identity keys bind scenario, arm, exact
prompt fingerprints, supplied memory, permission, settings and runtime mode.
A saved response is displayed as a historical record on replay. It never
authorizes a new action. In this guided story changes affect subsequent
events. Replaying old weeks never regenerates them.

For routine debugging, share the application revision, error message,
week, mode, and timings only. Omit raw outputs, consent history and memory
text. For a private full backup, stop the service, then copy the checkpoint
with `install -m 600 progress.sqlite progress.backup.sqlite` in a
directory you control. A full backup contains fictional raw outputs and
should remain local. A pre-update P4.2 API snapshot can be imported into a
new path using `import_checkpoint.py SOURCE NEW_CHECKPOINT`. Keep the
original snapshot. Imported responses are historical and retain their
original output and mode. No cache identities are invented for them.

## Continuous memory and Week 8

Each dated event provides its own trusted candidate statements and relevant
topics. The same lifecycle stages these statements and, where appropriate,
a separate agent reflection. Advancing retires unreviewed prior candidates
and applies expiry/review dates. The Week 6 refusal updates the consent ledger
immediately and requires no memory approval. Week 8 reopens only this
conversation. It proposes the confirmed commute detail as a correction and
the family scheduling priority as a separate preference. Neither is stored
as authorized context until approved. Approved corrections supersede the
linked prior entry, if one exists.

Resume the compatible seven-week checkpoint with the original mode and path,
then choose **進入下一週** and **查看 BAI 的建議**. Existing saved responses and
their keys remain historical. Review the Week 8 candidates in Guided Mode and
open **查看研究比較** to inspect its reflection candidate. Only eight story
events are supplied. Later events can use the same lifecycle by adding a
dated event definition, consent trigger, and relevant candidate topics.

週次列會顯示所有已提供的故事週次。重啟並恢復進度後，直接點選已完成的
週次即可重看。尚未開始的週次也可點選，會顯示進度提示；按「回到目前進度」
繼續故事。若啟動時未指定原來的 checkpoint，舊的 S/M 結果不會載入。
