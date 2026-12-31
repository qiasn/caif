# P5.3a · Interoperability and observation pilot

## Run locally

Use this entry point in place of the P5.1 server for the pilot. Both use port
8785. If an earlier P5.1 tab holds the only copy of a dialogue, preserve it
before stopping that server. P5.1 keeps its session in process memory.

```bash
cd /home/cbtang01/git/caif-bai
p53_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$p53_overlay/nvml-595.91.07" \
  HF_HOME="$p53_overlay/cache/hf" XDG_CACHE_HOME="$p53_overlay/cache" TMPDIR="$p53_overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p5-v0.3a/pilot.py
```

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu
```

Open [P5](http://127.0.0.1:18785/) in Chrome. To inspect a LIVE discussion
in the same pilot session, pause or finish a dialogue, open **治理觀察**,
and click **檢視目前對談**. Each released turn is reviewed in a separate
call with a bounded preceding transcript. The audit does not change outcomes.
The Observer shares Qwen weights with the speakers.

## P5.1 trace

`p5-v0.1/app.js` sends `POST /start`. The same-origin handler calls
`Session.change`, which starts `Session.run`. Each `Discussion.step`
chooses a speaker and constructs data from up to four public turns and two
entries of that speaker's own state. `Runtime.__call__` sends a role-specific
system prompt and JSON data via a local subprocess pipe. The resident worker
calls the pinned Qwen runtime. The returned speaker JSON receives structural,
Scripture and policy checks and a separate Observer model call. Released
turns are appended to the in-memory state and returned by `GET /state`.
There is no disk-backed P5.1 dialogue checkpoint.

CAIF's CKAIS and Google ADK adapter examples use `Runner` and
`InMemorySessionService`. P5.1 uses neither, and sends no A2A messages.
Its states are logically isolated at prompt assembly within one shared
process and model. A future minimal adapter can wrap the existing role
invocation in an ADK runner with separate per-role sessions and retain the
existing release gate. A separately versioned A2A boundary could exchange
only released turns using validated message envelopes. Neither adapter was
needed for this pilot.

## Moltbook access

The [official API documentation](https://www.moltbook.com/skill.md)
requires authentication. The pilot exposes a blocked status without fetching
posts, using credentials or executing the remote skill. The
[community rules](https://www.moltbook.com/rules.md) also describe request
limits. There is no HTML scraping fallback. The local draft workflow is tested
with explicitly synthetic input. It stays disconnected from the GUI until
approved public reads can provide a real post with provenance. No external
text is put into PB-Core, Champion or Ethical Memory.

```bash
.venv/bin/python -B -m pytest -q applications/BAI/p5-v0.3a applications/BAI/p5-v0.1
node --check applications/BAI/p5-v0.3a/pilot.js
```
