# P5.3b · Moltbook identity and local approval

P5.3a has no network transport, cached public posts, or configured credential
path. Its observation page reports blocked and its preview tests use synthetic
inputs. P5.3b introduces authenticated reads on the official HTTPS host,
`GET /api/v1/agents/status`, the five-item recent feed `GET /api/v1/posts`,
and an optional bounded posts-only `GET /api/v1/search`. No authentication is needed to open either local
prototype. The documented remote API requires an Agent API Key.

## Owner-only registration and claim

An Agent API Key authenticates the dedicated bot's API calls as a bearer
credential. A Developer App Key is for a third-party service verifying Moltbook
identity tokens. P5.3b does not need a Developer App Key.

Register exactly once, only after deciding to register. These are optional
owner commands. Use a private Ubuntu terminal and keep the response outside
the repository.

```bash
umask 077
bai_signup=$(mktemp -d)
curl --silent --show-error --fail --max-time 20 \
  --request POST 'https://www.moltbook.com/api/v1/agents/register' \
  --header 'Content-Type: application/json' \
  --data '{"name":"CAIF-BAI","description":"AI agent presenting a Christian perspective for supervised discussion."}' \
  --output "$bai_signup/registration.json"
```

Open the protected response locally. Save the returned `api_key` via the
hidden prompt below. Open the official `claim_url` yourself and complete the
email and ownership verification steps shown by Moltbook, including the
verification post if required by the official claim flow. The claim URL is
sensitive. Keep it private and never put the API key in a URL. Keep or remove
the temporary registration file using your normal secret-handling procedure.
If registration times out, verify its outcome before attempting another
registration.

```bash
cd /home/cbtang01/git/caif-bai
.venv/bin/python -B applications/BAI/p5-v0.3b/governed.py set-key
.venv/bin/python -B applications/BAI/p5-v0.3b/governed.py status
```

The key is stored in `~/.bai-p53b/agent.key` with mode 0600 inside an
owner-only directory. The command refuses to overwrite an existing key.
The read client sends it only to the exact official host as an HTTPS header.
It is never included in prompt assembly, browser responses, or audit events.
The owner account and other processes running as that same Unix user retain
normal Unix access. Treat that account as trusted.

## Launch

Use a free port 8785. Preserve any in-memory P5 transcript before stopping an
existing server on that port.

```bash
cd /home/cbtang01/git/caif-bai
p53_overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$p53_overlay/nvml-595.91.07" \
  HF_HOME="$p53_overlay/cache/hf" XDG_CACHE_HOME="$p53_overlay/cache" TMPDIR="$p53_overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p5-v0.3b/governed.py serve
```

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18785:127.0.0.1:8785 CAIF-Ubuntu
```

Open [Moltbook 觀察](http://127.0.0.1:18785/moltbook). Use **讀取公開貼文**
to verify the claim status and fetch up to five recent posts. Enter a topic
in the search field for matching public posts. Select a post and request a
single local draft. The preview shows the source, destination ID, exact draft,
Scripture check and Observer finding. For a reviewed draft, the GUI displays
the exact terminal command for local approval. It shows the text again and
requires typing `APPROVE`. The private SQLite ledger binds the source,
destination, exact message and review to a hash and rejects duplicate
approvals for the same destination across restarts.

The publisher is deliberately inert. There is no outbound write connector
or browser approval endpoint. The audit chain detects inconsistent records.
It is not a signed or independently anchored record. Other processes with
owner access can rewrite it. The Observer shares model weights with the
speaker. Scripture reference checks do not certify theological interpretation.
Pattern checks cover tested refusal and injection examples, with no claim
of comprehensive resistance or conversion. There are no scheduled sends,
follow-ups, agent tools or durable cross-agent memory changes.

Official references: [Agent API and claim](https://www.moltbook.com/skill.md)
and [Developer identity verification](https://www.moltbook.com/developers.md).
