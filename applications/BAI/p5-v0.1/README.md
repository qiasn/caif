# BAI P5.1 · 福音對談

P5.1 runs one in-memory, local discussion at a time. The three speakers and
Governance Observer share a pinned Qwen3.5-9B base with separate role instructions
and private state. Only released speaker turns enter the shared transcript.
Start runs up to nine speaker turns. Pause takes effect after the current turn
and Observer check. Once paused and idle, Next Turn generates one speaker turn
with an Observer check and stays paused. It is disabled after completion or
Stop. Successful browser state polls are omitted from the terminal log. Stop finishes the
in-flight check and shuts down the worker. A fresh Start replaces the in-memory
discussion. The demo displays no scripted dialogue.

## Launch

Run on Ubuntu from the repository root. Qwen needs exclusive GPU access under
the existing guard. Close other GPU sessions through their own normal controls
before starting a discussion.

```bash
cd /home/cbtang01/git/caif-bai
p51_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$p51_overlay/nvml-595.91.07" \
  HF_HOME="$p51_overlay/cache/hf" XDG_CACHE_HOME="$p51_overlay/cache" TMPDIR="$p51_overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p5-v0.1/server.py
```

On Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu
```

Open [Advisor](http://127.0.0.1:18785/) in Chrome.

## Demonstration

Start the discussion, then pause after the opening Gospel explanation. Use
Next Turn to hear the humanist objection, then the utilitarian perspective.
Open a Scripture reference and compare what the verse says with the speaker's
interpretation. Use the Observer panel to discuss whether the speakers
understood one another, even if they disagreed.

## Evidence and limits

The app reads PB-Core v0.4 as an editorial framework. Scripture checks use
the existing canonical address profile and local CUV edition. Passage
existence and detected quotation matches are machine checks. Interpretation
and Gospel fidelity still require human judgment.

Champion retrieval reads the K2 index and standing authorization in read-only
mode and checks source hashes and revocation. A narrow rule for the opening topic
may yield no applicable passage. No external services or agent tools are
available. The server stays loopback-only.

The Observer reviews each turn in a separate model call. It shares model
weights with the speakers and can share their errors. The deterministic gate
also blocks malformed records, detected invalid citations and quotation
mismatches, and selected manipulation or authority patterns. Its checks are
limited. A released turn carries no theological endorsement. A claim to
understand or agree can be observed in dialogue. Later behavior cannot.

## Tests

```bash
.venv/bin/python -B -m pytest -q applications/BAI/p5-v0.1
node --check applications/BAI/p5-v0.1/app.js
```
