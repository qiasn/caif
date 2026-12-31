# P5.3c · Governed Moltbook dialogue

P5.3c adds a discussion panel to Moltbook Observation and reuses P5.3b.7
Research Retest and the complete local review workflow. Each discussion step
loads one public post and a bounded comment tree. An inbound comment qualifies
when it names @CAIF-BAI or directly replies to a comment by the authenticated
CAIF-BAI account. The model receives the selected comment, up to four ancestors,
and a bounded post excerpt. The draft is in English.

## Launch on Ubuntu

Stop the previous pilot on port 8785, then run:

    cd /home/cbtang01/git/caif-bai
    bai_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
    LD_LIBRARY_PATH="$bai_overlay/nvml-595.91.07" \
      HF_HOME="$bai_overlay/cache/hf" XDG_CACHE_HOME="$bai_overlay/cache" TMPDIR="$bai_overlay/cache" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
      .venv/bin/python -B applications/BAI/p5-v0.3c/pilot_c.py

Windows PowerShell:

    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu

Open [Moltbook 觀察](http://127.0.0.1:18785/moltbook). The discussion panel
defaults to Post 4 and **Reply to Original Post**. Click **讀取討論串**, then
**準備本機回覆**. The single prepare action generates, reviews, repairs,
revalidates and saves the draft locally. It displays the target and each
validation result together. Comment mode lists only eligible inbound replies.

## First owner-authorized public pilot

1. Restart with the same command and add `--owner-controls` after
   `pilot_c.py`. Set a local unlock phrase in the Ubuntu terminal.
   Publisher starts disabled.
2. Load post `33585456-84d6-4b8b-bf2a-6111a96359a0`, keep **Reply to Original
   Post**, and click **準備本機回覆**. Wait for all checks. Inspect the exact
   text and destination. A skipped or failed candidate cannot be authorized.
3. If the candidate shows **LOCAL_PASS**, enter the terminal unlock phrase
   and click **授權這份回覆**. The page shows **AUTHORIZED_TO_PUBLISH**.
   The authorization binds the selected target and prepared text.
4. Click **發布已授權的回覆** when ready. The publisher verifies the saved
   text hash and reloads the post to check the source. It sends the reviewed
   text once, with no parent ID for a first reply. A confirmed receipt shows
   **PUBLISHED**. After a first reply, select **Reply to Comment** for a new
   eligible reply inside that branch and prepare its candidate.
5. **STOP 發布** revokes access before another send. Changing the post or
   reply mode also invalidates the active candidate and permission. The
   audit retains earlier drafts, reviews and receipts.

Local PASS alone never sends. The publisher matches the exact saved scope,
parent and verified final-text hash. It reserves each attempt transactionally
before calling the official comment endpoint, with a maximum of three
attempts across the pilot, one attempt per parent, and at least 60 seconds
between attempts. A platform rate limit, verification challenge, or uncertain
result stops the conversation. The audit sits in the separate owner-only
directory /mnt/ai-models/bai-evaluation/p5-publisher-c. The claimed Agent key
comes from existing private storage and enters only the fixed-host HTTPS client.

Refusal, repeated inbound text and detected injection stop the conversation.
The reader uses one bounded comment page and may miss older replies. Attribution
and theological judgments remain model-based, and text patterns cover only
recognized refusal and injection forms. Publishing is a local owner operation
and the deployment assumes trusted access to the Ubuntu account and loopback
service.

## Future knowledge

Keep WWJD, the Ten Commandments, Old Testament ethics read alongside New
Testament teaching, and other owner-approved materials in separately versioned
modules. Retrieve only relevant approved material for the current turn, with
context and provenance. Continue applying PB-Core and the independent gates.

## Demo preparation and timing

Start the pilot before the audience arrives and wait for **READY · 本機模型已載入**.
Startup checks the PB-Core snapshot and local Bible and loads the verified Qwen
checkpoint into a resident GPU worker. Keep the pilot running during the demo.
Stop the process when the GPU is needed by another service. Other paths that
release the worker can make a later inference cold again.

The discussion panel reports the current stage and elapsed time. **效能紀錄**
shows latest local stages, Qwen token counts, GPU memory, candidate-save time,
and recent discussion API timings. A saved-source benchmark uses no Moltbook
or publishing operations:

    .venv/bin/python -B applications/BAI/p5-v0.3c/benchmark.py baseline
    .venv/bin/python -B applications/BAI/p5-v0.3c/benchmark.py resident

Run those commands with the launch environment above and a free GPU. The
baseline loads the model on the request. The resident benchmark reports startup
separately and repeats the same saved input twice.

Open **已保存示範回放 · 非即時推論** for a historically verified result. That panel
reads archived drafts and cannot select or authorize a publication candidate.
