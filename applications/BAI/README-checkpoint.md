# BAI pre-demo checkpoint

[P5.4.7](p5-v0.4/README.md) combines owner administration, governed drafting,
theology and Scripture checks, history and the closed one-comment pilot.
[P6](p6-v0.1/README.md) adds bilingual seeker Q&A, conversation recovery,
a scripted welcome, speech and owner-managed room media. K1/K2 support
local knowledge retrieval. PB-Core v0.4 supplies policy.

## First publication

The local 24-event audit chain verified offline. One reconciled PUBLISHED
record identifies the Post 4 comment created 2026-12-19 10:47:35 UTC.

- Post ID `33585456-84d6-4b8b-bf2a-6111a96359a0`
- Comment ID `bf77cd7e-35b3-4a79-972d-efe4db93374b`
- Draft SHA-256 `ffe7a5d2c4d8e1891a7e6e52563af5a6a00731db396c5050deed10bb9c41b123`

Keep the original private audit and permanent send reservation on the host.
These identifiers cannot restore them. Never replay the publication.

## Offline checks from the repository root

Tested with Python 3.12, pytest 9.2.0, jsonschema 4.26.0 and Node 26.13.1.
The startup test uses temporary owner and K1 state, skips the prior P4
session import and binds an ephemeral loopback port. No training is needed.

```sh
timeout 90 .venv/bin/python -B -m pytest -q applications/BAI/p5-v0.4
(cd applications/BAI/p5-v0.4 && node --test test*.js)
(cd applications/BAI/p6-v0.1 && node --test test*.js)
```

## Restart on the prepared demo host

Stop the previous foreground server with Ctrl-C. Keep the existing private
P4 progress, K1 credentials, owner password, K2 library, publication ledger,
local model and inference overlay in place. Follow the [launch block](p5-v0.4/README.md#launch)
to configure the shell and run the following command without publishing flags.

```sh
.venv/bin/python -B applications/BAI/p5-v0.4/server54.py
```

Open http://127.0.0.1:8785/ and /seeker/ask. Confirm Publisher DISABLED.
For CPU-only use append `--fixture`. The CLI still requires private host
state. A clean checkout supports the offline tests. Live inference and
browser voices depend on host resources and browser support.

Live environment names are `LD_LIBRARY_PATH`, `HF_HOME`, `XDG_CACHE_HOME`,
`TMPDIR`, `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE` and `PYTHONPATH`.
Optional media override is `BAI_SEEKER_MEDIA_ROOT`.

## Research

Evaluate a Morality Model against human-reviewed conflicts, uncertainty
and abstention cases. Explore a world model that compares predicted
consequences across turns against held-out synthetic scenarios. Keep private
conversations out of both studies.
