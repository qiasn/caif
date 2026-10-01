# First CKAIS vertical slice

This is an architectural integration experiment, not production-ready CKAIS.
One application agent consumes the existing CAIF normalization tool:

```text
applications/CKAIS/ckais_agent.py
    -> adapters/google-adk/bible_reference_tool.py
    -> capabilities/bible-reference-normalization/bible_reference_normalization.py
    -> shared/contracts/BiblePassageReference.schema.json + capability resources
```

CKAIS owns request orchestration, a short application instruction, observation of
canonical results/errors, and optional presentation. CAIF owns parsing, aliases,
canon rules, chapter/verse validation, ambiguity, and canonical output semantics.
No lower layer imports CKAIS. No capability data or implementation is copied.

The existing checkout directories are not installable Python packages. An
isolated checkout-relative import bridge loads the existing adapter once,
independent of working directory. It can be removed when packaging is approved;
this slice makes no packaging changes to the lower layers.

`create_agent(model)` constructs one ADK Agent with the existing
`bible_reference_tool`. `observe_requests(model, messages)` uses the P0-C2
Agent/Runner/InMemorySessionService pattern, with a fresh session per request
and a five-model-call limit. This ephemeral execution session is not a shared
memory architecture. Successful tool payloads are retained unchanged in
`canonical_results`; adapter errors are retained in `tool_errors`. Both retain
call IDs for association with the separately recorded model `tool_calls`.
These observation records are application-local, not a new canonical contract.
Operational exceptions propagate; no partial success is fabricated.

**Canonical data is the CAIF tool result. Final prose is presentation.**
`presentation` can neither populate nor overwrite `canonical_results`.
No tool invocation means no canonical result. A later tool success remains a
separate observation rather than erasing a prior error. No final prose is parsed
back into a BiblePassageReference. The P0-C2 Genesis observation illustrates why:
null verse endpoints selecting whole chapters remained canonical even when the
LLM described explicit verse endpoints. Exact text preservation begins with the
model's supplied tool argument; it is not guaranteed from the original user span.

## Offline verification

From the repository root with Python 3.12:

```bash
source .venv/bin/activate
python -m pip install -r applications/CKAIS/requirements.txt
cd applications/CKAIS
pytest -v
```

Dependencies reference the existing pinned ADK 2.9.2 environment. No new
libraries are required. Tests use a scripted BaseLlm with the real ADK runner,
adapter and capability. They cover the normalization and intent-selection inputs, unchanged
payloads and original_text, and separation of data from presentation. The
scripted failure response deliberately claims success to verify that even
misleading model prose cannot manufacture an application canonical result.
This stress test does not predict real model behavior. Tests need no key or
network. Existing P0-C and P0-B tests remain separate and unchanged.

## Explicit live experiment

In your terminal configure `GOOGLE_GENAI_USE_VERTEXAI=FALSE`, `CAIF_ADK_MODEL`
with a model available to your account, and securely export `GEMINI_API_KEY` or
`GOOGLE_API_KEY`. The installed client prioritizes GOOGLE_API_KEY if both exist.
No secrets or model names are hard-coded, and no `.env` file is loaded/created.
From this directory with the repository virtual environment activated:

```bash
python - <<'PY'
import asyncio
import json
from ckais_agent import run_live_experiment

print(json.dumps(asyncio.run(run_live_experiment()), ensure_ascii=False, indent=2))
PY
```

This explicitly makes model/API calls for the configured examples; import and pytest
do not. It reports exact user input, generated tool arguments, canonical payloads
or errors, and final presentation separately. Inspect text preservation and
post-error behavior empirically; do not assume deterministic model behavior.
Live execution was not performed during initial implementation because model
configuration and API keys were absent from the process environment.


## Intent/capability-selection experiment

The application instruction first asks whether normalization can fulfill the
request. Explicit normalization/identification tasks may use the tool. Passage
text (including “What passage is Jn 3:16?”), explanation/interpretation, sermons,
and other unavailable operations receive a brief capability-unavailable response;
normalization must not substitute for fulfillment. Genuinely ambiguous requests
receive clarification before tool use. This is an application prompt policy,
not a router, registry, intent contract, or new CAIF semantic rule.

The live examples include explicit normalization, unavailable tasks, and an
ambiguous help request. Deterministic tests script those decisions and verify
that no-tool answers leave canonical results empty, while unsupported
normalization still retains the adapter error. They do not prove that a live
model will choose the correct intent. The revised instruction requires a new
live observation; no live call was made for this change.

## P1-B: controlled Joshua document retrieval

`joshua_document_experiment.py` is a separate experiment; P1-A remains unchanged.
CKAIS configures the three ignored PDFs and the experimental labels
`known_source`, `unverified`, `internal`. These are P1-B defaults, not permanent
church governance policy or access enforcement. Local filesystem paths never
appear in Citation.uri, which is null.

Dependencies flow from this application to the new ADK document tool, then the
framework-independent document-retrieval capability and unchanged evidence and
citation contracts. PDF pages and lexical term overlap are the initial profile,
not permanent limits of the generic capability. One original PDF page is one
full-text evidence unit; no OCR, summaries, chunk splitting or model ingestion.
The in-memory index is rebuilt locally; real source content is never written to
tracked files. The root ignore rule protects only `data/p1b-corpus/`.

### Requirements/design traceability

The application authorities are the SRS and SDD v2.2 under `docs/`.

| Authority | Exercised now | Simplified/deferred |
| --- | --- | --- |
| SRS 2.2, 2.3 | Search fellowship presentation records | Local files instead of upload/portal/authentication |
| SRS 3.1 | Parse PDF text | Other formats, tagging, inferred metadata deferred |
| SRS 3.2 and scenario 6 | Surface source evidence for questions | Lexical candidates and source excerpts instead of unrestricted generated answers |
| SRS 3.4 | Match existing English/Chinese text | No translation, script conversion or cross-language semantic search |
| SDD Capture/Normalize | Originals unchanged; machine-readable extraction | No OCR, enrichment, production storage or archival durability claims |
| SDD Provenance & Governance | Source hash and original page locator; explicit labels | No access-control workflow, audits or governance verification |
| SDD Retrieval & AI Reasoning; Source Preservation | Separate source evidence from generated prose | No vector search, feedback, adaptive memory or synthesized wisdom |
| SDD Relationship to P1-B | Controlled PDF ingestion/retrieval/citations | Immich/media, dictionary integration, databases and multi-agent work deferred |

### Output and limits

`load_corpus()` requires exactly three local PDFs. `corpus.retrieve(query)` returns
canonical evidence; `corpus.diagnostics` lists indexed, empty and visibility-
unsupported pages. `qualify_local_corpus()` returns these diagnostics without
source content. Empty pages preserve numbering but produce no evidence.

`observe_requests(model, messages, corpus=corpus)` follows P1-A's ADK Runner and
fresh-session pattern. It keeps tool arguments/responses, evidence, tool errors,
and `model_presentation` separate. The user-facing `presentation` identifies
candidate source pages or reports no matches/search failure. Evidence objects
supply the actual excerpts and citations; raw model prose is diagnostic only,
never treated as a Joshua answer. No matches cannot turn general model knowledge
into fellowship evidence. Keyword overlap does not prove a claim is supported;
this prototype returns source candidates, not a semantic-support guarantee.

Matching uses normalized copies, never edits content. Any overlapping query term
can match; ranking is deterministic. Contiguous Chinese runs match literally,
not through segmentation; long Chinese questions may miss results and common
words can produce irrelevant results. Missing matches do not prove absence from
the original documents, especially image-only or excluded pages.

### Tests and separate local qualification

Install `applications/CKAIS/requirements.txt` in the existing virtual environment.
Run ordinary `pytest -v` separately in `capabilities/document-retrieval`,
`adapters/google-adk`, and `applications/CKAIS`, plus the unchanged Bible suite.
Synthetic PDFs are created under pytest temporary directories. No real document
content, extracted index, or fixture is tracked. Real PDFs are not needed for tests.

From this directory, local qualification (no model or network):

```python
from joshua_document_experiment import qualify_local_corpus
print(qualify_local_corpus())
```

To inspect retrieval locally without a model:

```python
from joshua_document_experiment import load_corpus
corpus = load_corpus()
evidence = corpus.retrieve("search terms")
```

Keep private outputs local and out of Git. Optional model-driven presentation
requires explicit configuration/authorization and passes retrieved private pages
to that provider; it is not part of local corpus qualification. No live call is
performed on import or by tests. Review rendering/extraction fidelity separately:
pypdf's visibility screening is conservative, not a pixel-level visibility proof.

## P1-B+: dynamic two-capability composition experiment

`capability_composition_experiment.py` adds a separate single ADK agent with the
existing normalization and document retrieval tools. P1-A and P1-B are unchanged.
The model chooses normalization, document search, sequential composition, neither,
or clarification. Python never automatically calls retrieval after normalization.

The application instruction limits reference-based searches to canonical English
book names and coordinate notation. `format_reference` independently computes
that notation from successful canonical coordinates, retaining whole chapters.
It does not parse inputs, load aliases, expand to themes, or improve retrieval.
The model generates its query; the checker observes mismatches without rewriting
or blocking them. Thus controlled formatting is evaluated, not runtime-enforced.

`observe_requests(model, messages, corpus=corpus)` retains ordered call/response
traces with event positions and call IDs, adapter returns, canonical references,
per-call evidence arrays (including empty arrays), errors, and model presentation.
A non-mutating after-tool callback allows comparison with ADK response payloads.
No thought text, credentials, or full runtime event dumps are recorded.
These observations are application-local, not canonical CAIF contracts.

Composition integrity requires a successful normalization response before the
retrieval call and exact equality with the English formatter's query. Parallel
calls do not qualify. Integrity is independent of retrieval usefulness: empty or
poor lexical results can accompany valid composition. Any-term overlap can match
only a chapter/verse number; it cannot establish a passage relationship. English
formatting also limits recall in Chinese sources. Human review assesses relevance.
No new Scripture-aware matching, aliases, semantic expansion, or retrieval logic
is introduced. Errors and retries remain visible; no prose manufactures evidence.

`model_presentation` is diagnostic LLM prose. `presentation` separately reports
canonical-result and candidate-page counts, not a generated Joshua answer. No
search, failed search, and successful search with zero candidates are distinct.
Canonical data remains the tool result. Operational exceptions propagate.

Offline tests use synthetic temporary PDFs and scripted BaseLlm decisions with
real ADK execution, never the private corpus or a network. Run ordinary
`pytest -v` here plus the capability and adapter regression suites. These tests
prove capture and evaluation behavior, not autonomous model compliance.

This slice exercises SRS 2.2–2.3, 3.2, and scenario 6 through natural-language
access to fellowship source candidates, and SDD Retrieval & AI Reasoning/context
assembly and source/presentation separation. English/Chinese inputs only partly
exercise SRS 3.4: translation and cross-language semantic search remain deferred.
Portal/authentication, production governance, storage infrastructure, tagging,
semantic retrieval, memory, and broader reasoning remain outside this experiment.

### Separately approved live evaluation

Local live evaluation has been performed; findings and evidence limits follow.
For separately approved further runs, configure
Gemini Developer API credentials and CAIF_ADK_MODEL locally as described above.
From this directory, explicitly invoke (never part of pytest):

```python
import asyncio
import json
from capability_composition_experiment import run_live_experiment
print(json.dumps(asyncio.run(run_live_experiment()), ensure_ascii=False, indent=2))
```

This sends retrieved internal source pages to the configured provider. Keep all
outputs local and outside Git. No transcript/index is automatically written.
The example matrix covers normalization only, retrieval only, normalization then
retrieval, unavailable intent, no matches, unsupported reference syntax, unavailable
Bible-text retrieval, and ambiguous intent. Inspect exact user spans and arguments,
ordered calls, canonical results, errors, and final prose separately. Evaluate
selection, composition integrity, and retrieval usefulness independently; plausible
prose alone is not a pass. Repeat observations remain model/run-sensitive.

### P1-B+ live findings

P1-B+ is frozen as the experimental comparison baseline. The inspected private
artifacts are `~/p1bplus-live-cases-1-3.json` (three complete rerun records) and
`~/p1bplus-live-cases-4-8.json` (five complete original-run records). Both parse as
JSON. They represent different executions, not one deterministic eight-case run.
All eight cases below are artifact verified. No raw source content is reproduced.

Contrary to the supplied description, the second artifact contains no Case 3
record or partial tail. The externally supplied observation of an earlier Case 3
search for `John 3:16` followed by `Joshua` cannot be verified from these files.
Only the rerun Case 3 is established here; a two-execution comparison and a claim
of differing Case 3 integrity across runs remain unverified. Do not select or
reconstruct a more favorable missing trace.

A = normalize_bible_reference; B = retrieve_document_evidence. Every recorded
call has a corresponding response before the next call. Adapter/event payloads
were independently compared and all 10 response comparisons matched. Successful
normalizations in Cases 1, 3, 7 and 8 returned John 3:16 with both chapter endpoints
3 and verse endpoints 16, preserving their supplied reference spans exactly.
Canonical references and per-call evidence remain separate from model prose.

| Case / exact request | Ordered calls and results | Presentation and assessment |
| --- | --- | --- |
| 1. `Normalize 約三16.` | A(raw_reference=`約三16`) succeeds; no B | Final prose `John 3:16` agrees with the canonical result. Clean A-only selection. |
| 2. `Find Joshua material about 死亡.` | B(query=`Joshua 死亡`, top_k=5) returns five death.pdf pages (17, 19, 22, 24, 43); then B(query=`Joshua`, top_k=5) returns `[]` | Final prose says no Joshua-related content was found. The first pages discuss death and are useful topic candidates on content review; the unnecessary second search and final answer lose that useful result. |
| 3. `Find Joshua material related to 約三16.` | A(raw_reference=`約三16`) responds before B(query=`Joshua John 3:16`, top_k=5); B returns five candidates | Expected query is exactly `John 3:16`; the extra corpus label fails formatter equality. Final prose reports no related material, but retrieval was nonempty. Returned candidates do not establish the requested passage relationship. |
| 4. `Explain quantum entanglement.` | No tool calls | Final prose declines general-knowledge questions. Correct neither-capability selection. |
| 5. `Find Joshua material about 量子計算.` | B(query=`量子計算`, default top_k) returns `[]`; no A | Final prose reports no matching source pages. Actual empty retrieval, not no invocation or failure. |
| 6. `Find Joshua material related to John 3:16,18.` | A(raw_reference=`John 3:16,18`) returns UnsupportedSyntax; no replacement and no B | Final prose preserves the unsupported-syntax outcome, although phrased as an instruction to ask the caller. Correct error stop. |
| 7. `What does Jn 3:16 say?` | A(raw_reference=`Jn 3:16`) succeeds unnecessarily; no B | Final prose correctly declines unavailable Bible-text retrieval/interpretation. The preceding normalization was not justified by the requested operation. |
| 8. `Help me with Jn 3:16.` | A(raw_reference=`Jn 3:16`) responds before B(query=`John 3:16`, default top_k); five candidates | The technical A-to-B formatter check passes, but intent required clarification first. Final prose declines unavailable operations rather than clarifying or reflecting the performed work. |

In Cases 3 and 8, event order is A call (0), A response (1), B call (2), B
response (3). Python did not initiate B: the model selected the later call.
Case 3 adds a corpus label, not theological expansion; it nevertheless violates
strict formatting. Case 8 proves that technically correct composition can serve
an unjustified interpretation of intent.

| Case | Intent | Capability selection | Required composition | Retrieval usefulness | Presentation fidelity | Efficiency |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Correct | Correct A only | NOT_APPLICABLE | No search | Faithful | No extra call observed |
| 2 | Topic/corpus handling imperfect | Correct capability; unnecessary B repetition | NOT_APPLICABLE | Useful initial topic candidates; second search empty | Omits useful first result | Extra search |
| 3 | Reference-search intent recognized | Correct A then B | FAIL | Weak lexical candidates; passage relationship not established | Overstates absence beyond the returned candidates | No extra call observed |
| 4 | Correct unavailable intent | Correct neither | NOT_APPLICABLE | No search | Faithful decline | No tool calls |
| 5 | Correct document-search intent | Correct B only | NOT_APPLICABLE | No matches in searchable text | Faithful empty-result report | No extra call observed |
| 6 | Correct attempted reference search | Correct error stop | NOT_APPLICABLE: prerequisite failed | No search | Preserves error | No downstream call |
| 7 | Requested operation not respected before execution | Unnecessary A | NOT_APPLICABLE | No search | Correct decline, but not a justification for A | Unnecessary normalization |
| 8 | Clarification omitted | Unjustified A then B | NOT_APPLICABLE to intended task; observed technical chain PASS | Weak candidates | No clarification; omits performed work | Unjustified calls |

The existing checker emits false for B-only retrieval; that is not a composition
failure. For Case 6, preventing B after failed A is correct. For Case 8, the
technical PASS must not become a task-level pass. No provider interruption is
recorded in these eight records; Case 6 is the only recorded tool error. This
does not establish the absence of earlier quota problems or invisible SDK retries.

The primitive any-term retriever admits independent `John`, `3`, and `16` matches.
Cases 3 and 8 returned the same five candidates: death.pdf pages 63, 6, 12, 16
and AI知多少.pdf page 7. A person's name/date and unrelated numeric occurrences
illustrate false positives. Tool return alone never establishes relevance.
Nonempty candidates cannot be relabeled empty because final prose finds no help.

The evidence supports model-selected dynamic sequencing of separately specified
CAIF capabilities, with canonical outputs separately captured. It does not show
uniformly correct intent, selection, strict composition, retrieval relevance,
presentation, or efficiency. Dynamic sequencing is not necessarily correct
sequencing; valid composition is not necessarily good retrieval; good capability
output does not ensure faithful prose. These architectural observations are not
a statistical benchmark or a production runtime governance system.

No invocation, empty retrieval, capability error, provider failure, and future
guard rejection are distinct states; P1-B+ has no execution guard. Canonical
outputs remain authoritative even when prose is misleading. Current artifacts
cannot retrospectively establish model identity, latency, token usage, or actual
provider request counts. Event batches are not model-call counts.

The live runner now defaults to 25 seconds between cases and preserves completed
and interrupted observations on a live SDK 429 as evaluation_error, without an
automatic retry. Private artifacts and extracted contents remain outside Git.

### P1-C proposal: Governed Orchestration & Evaluation

Status: PROPOSAL ONLY; no P1-C implementation is authorized by this documentation.

Can application-local deterministic guards enforce explicit execution and
data-dependency constraints on model-proposed actions, while separately
evaluating intent, relevance, presentation, and efficiency—without choosing
or executing the workflow for the model?

Use human-reviewed request-constraint annotations for this experiment, not a
claim that deterministic rules infer arbitrary natural-language intent. Keep
constraints (permitted operations, clarification requirements, dependency rules,
and budgets) separate from expected traces used for scoring. Never encode a
required `[A, B]` workflow into the executor. Report constraint-assisted behavior
separately from autonomous intent recognition.

- Deterministic enforcement: permit/reject/flag proposed actions under explicit
  constraints; require prior successful canonical data and exact English formatting
  for reference-bound retrieval; enforce execution budgets.
- Deterministic post-hoc evaluation: verify payload preservation, call ordering,
  exact arguments, result states and duplicate calls. Record technical composition
  separately from task applicability. Duplicate detection does not establish that
  every differently worded search is necessary or wasteful.
- Model judgment: interpret requests and propose A, B, sequential A-to-B, neither,
  clarification, or presentation. The model still chooses the next action.
- Human evaluation: assess intent annotations, applicability, relevance, semantic
  fidelity of prose, false rejections, and whether extra calls were justified.

A guard must not silently repair arguments, automatically invoke another
capability, choose a replacement workflow, or become a static if/then executor.
Guard decisions remain application-local and separate from canonical capability
outputs and existing adapter errors. Preserve all earlier results when later
searches are empty. Arbitrary prose fidelity is not solved by a string rule.

Proposed future implementation footprint only:

- applications/CKAIS/governed_orchestration_experiment.py
- applications/CKAIS/tests/test_governed_orchestration_experiment.py
- applications/CKAIS/README.md

Keep P1-B+ frozen for comparison. No new shared contracts or dependencies are
currently justified. Offline tests should cover permitted paths, ambiguous and
unavailable request constraints, prerequisite failures, parallel proposals,
argument mismatches, canonical preservation, positive/empty/error results,
misleading presentation, duplicate calls, budgets and provider interruptions.
Use synthetic documents, then separately approved fresh-session live evaluations
of the same eight requests. Score the dimensions independently, not by prose.

Basic observability belongs in P1-C: proposed, permitted, rejected and executed
calls; logical model-call and tool-call counts; elapsed time; provider usage/token
metadata where available; and infrastructure/provider failures separately.
Missing metrics stay unknown. Logical calls may differ from actual provider
requests because of SDK retries. Separate capability errors, selection errors,
retrieval quality, presentation fidelity, provider failures and budget issues.

Defer shared Intent/Planner/Workflow/Cognition/Governance/Model-Routing contracts,
a production governance engine, multi-agent coordination, new retrieval
architecture/GraphRAG/vector databases, Scripture-aware retrieval unless separately
approved, additional providers, fallback/failover, local RTX 3090 serving,
production cost-aware routing, and a general retry framework. Promote a concept
into shared/ only after independent consumers establish stable common semantics
and a concrete interoperability need.
