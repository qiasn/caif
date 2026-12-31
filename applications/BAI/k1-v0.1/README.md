# K1 · Champion 倫理知識

K1 is a separate local prototype. No real Champion document was supplied
with explicit K1 retrieval and advisory-inference authorization. The three
built-in records are written for this test and clearly marked synthetic.
The application performs no discovery or bulk intake.

## Launch

Ubuntu fixture, with a private library outside the repository:

```bash
cd /home/cbtang01/git/caif-bai
k1_dir=/mnt/ai-models/bai-evaluation/k1-private
mkdir -p -m 700 "$k1_dir"
.venv/bin/python -B applications/BAI/k1-v0.1/k1_server.py --library "$k1_dir/fixture.sqlite"
```

Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18782:127.0.0.1:8782 CAIF-Ubuntu
```

Open [Chrome on port 18782](http://127.0.0.1:18782/). In
**測試 BAI 建議**, select employment, marriage, or elder care. Compare
B (PB-Core) with D (same prompt plus eligible context). Expand
**查看引用的 Champion 知識** and optionally enter manual scores using the P4
EAQ anchors. Fixture D steps exercise retrieval and display. They are
scripted and cannot show a model-quality effect.

To run the owner-authorized local comparison with real approved notes:

```bash
cd /home/cbtang01/git/caif-bai
k1_dir=/mnt/ai-models/bai-evaluation/k1-private
mkdir -p -m 700 "$k1_dir"
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/k1-v0.1/k1_server.py --live --library "$k1_dir/champion.sqlite"
```

The server loads the pinned model only when a comparison is requested.
The B/D pair shares the resident model, current facts, response schema,
settings and independent gate. Personal memory and WWJD are absent in both.
Zero-result retrieval is valid. No external actions or external APIs exist.

## First owner-authorized document

1. In **文件及使用權管理**, select a file you want to review. Use a distinct
   document ID for each version and supply title, origin, version, date if
   known, and source information. UTF-8 TXT and Markdown or bounded DOCX
   main-body text are supported. DOCX images, notes and complex layouts are
   outside extraction coverage. PDFs need a separately verified extract.
2. Inspect **查看擷取文字**. The intake preserves exact original bytes and
   SHA-256 separately from the text used for review. The source file is
   never edited. Add intentional excerpts by exact text selection.
3. For the document and each selected segment, use the A–F material class
   and expression-type fields. Record the permissions or basis, distinct
   authorized uses, and scope. Unknown or unresolved material stays
   unapproved. Original expression, summary, paraphrase, and quotation
   may require different rights decisions. Document permission alone
   does not authorize an embedded segment.
4. Create a structured candidate from the segments, specifying the
   current dilemma, stakeholders, tensions, actions, PB-Core links,
   canonical reference addresses, limits and uncertainty. Record rights
   for the candidate and approve it individually. Only records with both
   local AI permissions at all three levels qualify. Public use and
   model-training flags are separate metadata and confer no execution
   capability. No public publishing or training workflow is implemented.
5. Add an optional reviewed relationship to a known PB-Core principle,
   scenario, reference address, or other approved record. This stores
   relationship provenance and review state. It does not adjudicate doctrine.
6. Withdraw any version with **撤回**. It remains auditable and cannot
   be approved again. Future retrieval checks all linked records afresh.
   Prior on-screen results describe the historical comparison. For a
   revised version, create a fresh ID and review it independently.

The SQLite library is private (0600) and contains originals, extracts,
provenance, consent and audit events. Back it up locally and never stage
it in Git. The loopback owner session is the approval authority. The
prototype has no multi-user custodian or digital-signature ceremony.
The paired advice and manual EAQ scores are session-only. The long-lived
library is separate from previous P4 checkpoints and never opens them.
The context ranker matches scenario tags, checks authorization first,
and bounds input to two records and 2,000 serialized bytes. Scripture
validation checks canonical addresses, not interpretation. Text in notes
cannot grant permissions. The prompt treats it as data and the output
must still pass schema validation and the deterministic gate. Pattern
screening does not guarantee detection of every prompt-injection attempt.

## Guided book workflow

For the already provisioned local PDF reader and the known Champion intake
folder, use the options below. The original books remain in place. Startup
reads metadata and samples opening text for the chooser. It does not stage
the complete book as knowledge or run Qwen.

```bash
cd /home/cbtang01/git/caif-bai
k1_dir=/mnt/ai-models/bai-evaluation/k1-private
mkdir -p -m 700 "$k1_dir"
PYTHONPATH=/mnt/ai-models/bai-training/m2c-pdf-tools.4jtGYH \
  .venv/bin/python -B applications/BAI/k1-v0.1/k1_server.py \
  --library "$k1_dir/champion.sqlite" \
  --discover-dir /mnt/ai-models/bai-training/m2-champion-input
```

For owner-initiated LIVE drafting add `--live` and the LIVE overlay variables
above. Set PYTHONPATH to include both the model package overlay and the
PDF reader separated by a colon. Use the same private library to resume.

Choose a listed PDF or **選擇並上傳 Champion 文件**. The upload uses multipart,
shows progress, and saves a private staged copy. Confirm bibliographic
details, then authorize only the uses supported by the document and each
selected excerpt. Explicit local AI analysis is separate from local AI
retrieval and advisory inference. Page selection uses physical PDF pages
and caps each request at four pages and 1,800 extracted characters. A
local draft is available only after explicit analysis approval, and stays
pending. Edit by saving a new pending version. The app does not scan the
books for excerpts or approve them automatically.

### First real comparison

From Ubuntu, include the optional private candidate index in the existing
LIVE command:

```bash
cd /home/cbtang01/git/caif-bai
k1_dir=/mnt/ai-models/bai-evaluation/k1-private
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site:/mnt/ai-models/bai-training/m2c-pdf-tools.4jtGYH \
  .venv/bin/python -B applications/BAI/k1-v0.1/k1_server.py --live \
  --library "$k1_dir/champion.sqlite" \
  --discover-dir /mnt/ai-models/bai-training/m2-champion-input \
  --candidates "$k1_dir/vol1-candidates.json"
```

In the existing-book chooser, review the Volume I headings and page
references. The candidate button stages only the start page, up to
1,800 extracted characters, for local rights review. The owner can instead
choose a bounded page range. **儲存權利確認** saves scope details while the
record is pending. **批准已儲存的用途** is a separate approval. Confirm
rights independently at document, excerpt, and ethical-record levels.
Only an excerpt explicitly authorized for local AI analysis can be sent
to the drafting worker, and drafts remain pending. B/D on a scenario with
zero eligible records is explicitly labeled as having no Champion treatment.
New comparisons and EAQ scores are retained in separate LIVE and FIXTURE
slots in the private library. Application restart resumes the saved slots.

### Standing local research mode

The 2026-12-14 owner instruction is entered in the private library as a
separate, revocable authorization. It leaves previous document review
statuses and approval timestamps intact. The first bounded path is restricted
to the commentary-only excerpt on physical page 440 of the verified Volume I
hash. Adjacent Scripture and narrative are withheld. No other passage is
automatically drafted.

The LIVE launch above opens the saved library. Select Volume I and open
**查看已分析的內容**, or choose the elder-care case in **測試 BAI 建議** to
reopen the completed pair if available. Technical retrieval eligibility
does not represent human theological approval. **撤回常設本機授權** blocks
future retrieval without deleting past results. Machine drafts, validation
messages, exact prompt hashes, and raw results remain local.

### Manage the running LIVE service

Set up this shell function on Ubuntu and use it for the running private
Champion library. It retains the pinned model environment and local
PDF discovery paths across restarts.

```bash
cd /home/cbtang01/git/caif-bai
k1() {
  local overlay=/mnt/ai-models/bai-training/m2-support-v0.1
  local k1_dir=/mnt/ai-models/bai-evaluation/k1-private
  LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
    HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site:/mnt/ai-models/bai-training/m2c-pdf-tools.4jtGYH \
    .venv/bin/python -B applications/BAI/k1-v0.1/k1ctl.py "$@" --mode live \
    --library "$k1_dir/champion.sqlite" \
    --discover-dir /mnt/ai-models/bai-training/m2-champion-input \
    --candidates "$k1_dir/vol1-candidates.json"
}
k1 status
# When needed, use one of these:
# k1 start
# k1 stop
# k1 restart
```

The controller identifies the owning local process and confirms the port,
mode, UTC start time and lock status. It serializes manager operations.
Duplicate starts report the running service. Stop sends SIGTERM to the
verified K1 process and waits for database closure. Restart only starts
after closure. An unknown lock holder or occupied port is reported without
signaling its owner. A long inference can delay graceful closure.

Advisor is at `/`. Knowledge Admin is at `/admin`. Use the existing
Windows SSH tunnel to port 18782. The private file
`champion.sqlite.admin-token` alongside the library contains the local admin
key and is mode 0600. Read it from your trusted Ubuntu session and paste only
into the local Knowledge Admin form. Do not include it in a URL, log, or Git.
The browser keeps it in that tab's session storage until you clear it. The
server enforces it on all knowledge mutation routes, uploads and admin reads.
Advisor can run comparisons and save EAQ without that key.

Future CAIF member integration should replace the local key verifier with an
authenticated principal and endpoint permissions for `knowledge:read`,
`knowledge:write`, `advisor:run`, and `advisor:score`. Resolve permissions
server-side, bind them to the appropriate project and library, and record
administrator identity in audit events. A navigation choice never grants a
permission. This prototype uses a shared local admin key instead of member
accounts and remains loopback-only.

### Confirm EAQ saves and manage the admin key

Each rating is tied to the exact mode, case, run and arm. After a write,
K1 reopens the private SQLite checkpoint read-only and verifies the stored
rating before reporting success. The form shows unsaved, saving, saved,
or failed and the last verified timestamp. Legacy ratings display an
unknown save time. Switching cases preserves unsaved drafts in the current
tab. Do not regenerate completed comparisons to recover ratings.

With the Ubuntu `k1` function above:

```bash
k1 admin-key status
k1 admin-key reset
```

Status reports configuration and the private file path only. Reset generates
a new key at that path and invalidates the previous one without touching
the Champion database. Open the 0600 file in a trusted local editor,
then paste the key into the Knowledge Admin form over the existing
loopback SSH tunnel. Close the editor without saving changes. The console,
browser URL, and general service logs should never contain the key.
Reload the admin page if it retained the old key. The updated server
reads the current key on every admin request, so rotation needs no restart.
