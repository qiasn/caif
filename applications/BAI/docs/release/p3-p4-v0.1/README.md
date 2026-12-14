# BAI P3–P4 source-only release candidate

The two manifests list exact paths for the research baseline and K1 source
commit. Omitted data remains local. This package includes synthetic P4 events,
the synthetic retrieval benchmark, the structural P3.3 EAQ rubric, and the
redacted R1 report. Earlier tracked P3.0 and PB-Core commits are prerequisites.

A CPU environment requires Python 3.12 and jsonschema. Tests also require
pytest and use Node.js for JavaScript checks where present. K1 PDF support
requires an explicitly provisioned local pypdf. Text, Markdown and bounded
DOCX do not require PDF support. Start any CPU fixture server on loopback.
For example, from the checkout root:

```sh
python -B applications/BAI/p4-v0.7/longitudinal_server.py
mkdir -p -m 700 ~/bai-local
python -B applications/BAI/k1-v0.1/k1_server.py --library ~/bai-local/fixture.sqlite
```

P4.5 uses port 8781 and K1 uses 8782. Use only a loopback SSH forward for
remote browser access. The source-only CPU suite does not use any private
WWJD record, protected evaluation bank, frozen model output, Scripture
edition database, or owner checkpoint.

The source preserves the earlier local LIVE paths. Connecting LIVE requires
the original pinned Qwen snapshot, verified manifest, local runtime packages
and GPU setup. P2 Scripture text requires a separately licensed local
database. P3.2, P3.2.1, and Lite retain their original private WWJD resources
and frozen input contracts. Provision those separately under authorized
local access. Missing files are a prerequisite failure for those paths.
P3.3 formal preregistration inputs and earlier experiment logs are excluded.

The following are excluded from both commits: actual Champion books,
selected extracts, rights evidence, original WWJD records and approval
manifests, held-out inquiries and answers, raw comparison records, private
SQLite files, model binaries, Python environments and caches. Do not copy
them into a public checkout. The staging manifests include only reviewed
source and explicitly synthetic data. Public release remains subject to
owner confirmation of the destination and the redacted research report.

## Validation in a clean export

Run the historical P3.1 and P3.1 revision suites in separate pytest
processes because their modules share top-level names.

```sh
python -B -m pytest -q applications/BAI/p3-v0.2
python -B -m pytest -q applications/BAI/p3-v0.3
python -B -m pytest -q applications/BAI/p3-v0.1 applications/BAI/p4-v0.{1,2,3,4,5,6,7} applications/BAI/k1-v0.1
```

K1 accepts explicit multipart uploads to a private directory. A separately
configured local directory can expose existing document metadata in the
chooser. Add `--discover-dir /path/to/authorized/local/intake` to opt in.
PDF metadata and page extraction require the optional pypdf module.
Document intake or metadata confirmation does not authorize retrieval.
