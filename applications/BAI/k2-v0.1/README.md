# K2 · Champion 本機知識索引

K2 reads the original PDFs and checks the existing K1 standing authorization
and administrator key without writing to the K1 library. The first index and
its B/D comparisons live in a separate owner-only directory. Do not put that
directory, the PDF cache or the original books in Git.

## Start, stop, restart and status

Ubuntu Bash, from the repository root:

```bash
cd /home/cbtang01/git/caif-bai
k2() {
  local overlay=/mnt/ai-models/bai-training/m2-support-v0.1
  LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
    HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site:/mnt/ai-models/bai-training/m2c-pdf-tools.4jtGYH \
    .venv/bin/python -B applications/BAI/k2-v0.1/k2ctl.py "$@" --live \
    --root /mnt/ai-models/bai-evaluation/k2-private \
    --k1-library /mnt/ai-models/bai-evaluation/k1-private/champion.sqlite \
    --books /mnt/ai-models/bai-training/m2-champion-input \
    --cache /mnt/ai-models/bai-training/m2c-champion-v0.1
}
k2 start
# k2 status
# k2 stop
# k2 restart
```

From Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18783:127.0.0.1:8783 CAIF-Ubuntu
```

- [Advisor](http://127.0.0.1:18783/) reopens saved B/D by scenario and retains
  scoring in the separate K2 library. Select the workplace-honesty case.
- [Knowledge Admin](http://127.0.0.1:18783/admin) accepts the existing K1 admin
  key. It shows progress, searchable commentary, source pages and exclusions.
  Start Stage B or C deliberately. Pause or cancel stops after the current
  checked unit. Resume continues from the saved cursor. Startup runs no job.
  A server shutdown requests a pause. Full indexing uses CPU extraction.

## Schema and lifecycle

`passage` binds volume, PDF SHA-256, original devotional ID, title, physical
page, exact page-text span, text SHA-256, classification, topics, permission,
and withdrawal state. FTS5 indexes only eligible passage text.
`ethical` links the passage to an attributed, rule-generated structured aid.
It gives a dilemma, stakeholders, responsibilities, PB-Core associations,
addresses when verifiable, a possible action and limits. It remains
provisional. The LIVE demonstration supplies the original eligible
commentary, not the provisional draft. `jobs` stores the cursor and status.
`events` records indexed, excluded, duplicate and failed units without leaving
rejected source text in the search table. IDs derive from hash and source span.
A content checksum prevents duplicate passages.

Stage A checks previously indexed devotional boundaries against fresh PDF
text, using a bounded single-page span. Full indexing can examine up to the
first five page spans associated with one devotional. Repeated headers,
quotation markers, attribution, and uncertain segment boundaries do not
become prompt content. Only an intact, relevant sentence inside a verified
reflection is selected. This conservative technical classification can miss
usable content. It is not a copyright determination or theological review.
Keyword and topic ranking caps retrieval at two passages and can return zero.
The original source hash and active K1 authorization are rechecked before use.

## Backup and change control

After stopping K2, privately copy `index-v1.sqlite` and
`comparisons-v1.sqlite` with mode 0600. Keep their directory at mode 0700.
The original private K1 library and key remain authoritative and separate.
When changing the index schema, create a new versioned database and rebuild
from verified sources; preserve the old index and its outputs as historical
data. A K2 record withdrawal disables future retrieval. Revoking the K1
standing authorization likewise stops K2 retrieval. Historical outcomes
retain the provenance that applied at the time. No approval, training or
publication is implied.

## Preview revised retrieval and compare

After deploying the update, run `k2 restart` and refresh Advisor. Select a
case and use **預覽目前 Champion 來源（不生成建議）** to see the proposed
D-arm sources. **研究檢視：原文與篩選理由** shows the passage, PDF page,
relevance classification and limits. A preview does not run Qwen.

In LIVE mode, **執行新版本 B / D 比較** starts a separate comparison.
The previous outputs, source IDs and EAQ scores remain under **先前 LIVE 比較**.
The new D panel lists the source IDs actually supplied. A comparison with
zero sources supplies no Champion treatment.
