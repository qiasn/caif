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

### P1-C: Governed Orchestration & Evaluation

Status: frozen as a qualified architectural result after live evaluation.
The small P1-C+ usage/budget extension below preserves default P1-C behavior.
P1-B+ remains the frozen dynamic-orchestration baseline. P1-C tests explicit
boundaries around those model choices, not production readiness or autonomous
intent governance.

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

Implementation footprint:

- applications/CKAIS/governed_orchestration_experiment.py
- applications/CKAIS/tests/test_governed_orchestration_experiment.py
- applications/CKAIS/README.md

Keep P1-B+ frozen for comparison. No new shared contracts or dependencies are
currently justified. Offline tests cover permitted paths, ambiguous and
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

#### Qualified live conclusion

The private `~/p1c-live-eight-cases.json` contains eight complete observations.
P1-C preserved dynamic model proposals and prevented three noncompliant executions:
Case 3 rejected an invalid dependent query without model recovery; Case 7 blocked
unnecessary normalization and the model appropriately declined; Case 8 prevented
execution before clarification, but the model asked which passage was meant
instead of what task the user wanted. Guard rejections remained separate from
capability errors and canonical results. The guard did not repair arguments or
become the planner.

Intent recognition, semantic redundancy, relevance and prose fidelity remain
unsolved. Case 2 repeated different queries and denied useful evidence despite
positive results. Valid guarded sequential A-to-B completion was NOT demonstrated
live; its offline tests do not fill that live-evidence gap. These results support
constraint-assisted orchestration, not autonomous intent governance, statistical
reliability or production readiness. P1-C is frozen with those qualifications;
model mistakes are preserved as findings rather than targets for prompt tuning.
No private corpus contents or raw transcripts belong in repository documentation.

#### Execution and observation

`RequestConstraints` is a frozen application-local permission annotation with
permitted operations, clarification_required, reference_bound_retrieval,
max_tool_attempts (default 4), max_tool_executions (default 3), and
reject_successful_duplicates (default true). It contains no expected sequence.
`LIVE_CONSTRAINTS` supplies the reviewed eight-case permissions: A only; B only;
both with reference-bound retrieval; neither; B only; both with reference-bound
retrieval; neither; clarification required. Expected traces live in tests, not
in constraints or the model prompt. The P1-B+ instruction and two tools are reused.
Constraints are enforced by the host, not interpreted from user text by the guard.

The installed ADK before_tool_callback returns None to permit invocation and a
separate guard_decision response to reject. ADK runs after_tool_callback even
for short-circuited calls, so rejected IDs are explicitly excluded from adapter
returns and canonical collections. Rejections state the violated constraint;
they neither rewrite arguments nor prescribe or execute the next step.

A before_model_callback records logical calls and checks the actual model request
for the exact latest successful normalization response. ADK strips generated
adk-* IDs from model-facing history: matching allows an omitted ID only with an
exact payload match, while the trace retains the original provenance ID.
An after_model_callback detects same-turn normalization proposals: dependent
retrieval in that same turn is rejected regardless of execution ordering. A new
normalization proposal supersedes the old prerequisite, including on failure or
rejection. This intentionally conservative experiment uses only the latest
normalization, not multiple-reference dependency planning.

For each reference-bound B proposal, composition is FAIL when rejected and PASS
when permitted and executed; an operational exception is not converted into a
completed successful observation. B-only composition is NOT_APPLICABLE. No B
proposal gives an empty composition list, not an invented PASS. Per-proposal
checks remain visible if a later model-selected correction succeeds.

Exact duplicates mean identical tool names and JSON argument objects after a
successful return, including an empty evidence return. Default-equivalent but
syntactically different arguments are not considered exact duplicates. Duplicates
are rejected by default; setting reject_successful_duplicates=false permits and
flags them. Failed calls do not populate the successful-duplicate set. No semantic
query-equivalence or usefulness heuristic is used.

Attempts beyond the configured limit are rejected and still counted as proposals.
Executions count permitted adapter dispatches (including unsuccessful adapter
returns), not successful results. Explicit execution limits bound tool dispatch;
a separate logical-model-call limit (default five) bounds repeated decisions/rejections.
Budget stops and guard rejections are not capability errors. Unknown operational
or programming exceptions propagate. Exceptions reported by ADK's model-error
callback are recorded separately without raw exception text; partial and completed
observations survive and the batch stops without retry. This is not provider
failover or a general recovery framework.

Each request has a fresh agent/session and callback state. Observations retain
proposals, guard decisions, execution dispatch, adapter returns, ADK responses,
canonical references, each evidence array including [], tool errors, budget
findings, provider interruptions and final non-thought prose. Earlier positive
results cannot be erased by later empty searches or rejections. Payload equality
checks compare executed adapter returns with ADK response events. Structured
presentation counts are separate from model prose; semantic fidelity requires
human review. Provider usage metadata is copied when supplied, otherwise token
usage is null. Logical calls are not underlying HTTP-request counts. No price or
cost estimate is inferred. Elapsed time excludes inter-case pacing.

#### Offline verification and future live procedure

With the repository .venv activated, run `pytest -v` in applications/CKAIS,
adapters/google-adk, capabilities/document-retrieval, and
capabilities/bible-reference-normalization. Tests use synthetic PDFs and scripted
models through real ADK; no private corpus, network, or API key is required.

After separate approval and local Gemini Developer API configuration, from
applications/CKAIS with the repository .venv activated:

```python
import asyncio
import json
from governed_orchestration_experiment import run_live_experiment
print(json.dumps(asyncio.run(run_live_experiment()), ensure_ascii=False, indent=2))
```

This future invocation uses the same eight baseline prompts with separately
reviewed constraints and 25-second inter-case pacing. It transmits retrieved
internal pages to the configured provider; keep outputs outside Git. No live
calls occur on import or in pytest. Score permitted constraints, model proposals,
executed sequences, retrieval usefulness, prose fidelity, efficiency and provider
outcomes separately. These are constraint-assisted results, not proof of general
intent recognition; annotations can be wrong and guards can overblock.

### P1-C+: Cost Observability & Intelligence Budget

Can CAIF record enough model-usage and workflow-cost information to identify
unnecessary intelligence consumption and support simple application-level
budgets, without introducing model routing or changing capability semantics?

This is a small engineering extension of the existing application-local experiment,
not another orchestration project. It reuses existing callbacks, raw usage records,
per-tool counters, elapsed time, guard decisions, budget events and canonical
result capture. No new helper subsystem, dependency or shared contract is added.

Cost philosophy: **DON'T CALL** when deterministic code can do the job;
**DON'T REPEAT** safely reusable work; **DEFAULT CHEAP** where adequate;
**ESCALATE ONLY WHEN NEEDED** by application requirements. This milestone adds
measurement and explicit bounds, not automatic selection, caching or escalation.

New workflow metrics under `metrics`:

- `input_tokens`: sum of provider `prompt_token_count`.
- `output_tokens`: sum of provider `candidates_token_count`.
- `total_tokens`: sum of provider `total_token_count`, never input + output inferred.
- `cached_input_tokens`: sum of provider `cached_content_token_count` when reported.
- `token_reporting_calls`: number of logical calls reporting each field exactly once.

Each sum is available only if every logical call supplies that field exactly once
as a nonnegative integer; otherwise it is null. A failed call without usage makes
workflow totals unknown, not artificially small. Raw per-response `usage_metadata`
and the existing `metrics.token_usage` remain available for partial observations.
No calls also yields null token totals: no provider usage was reported. Reported
zero cached tokens is distinct from missing cached-token data. Multiple reports
for one turn are conservatively treated as incomplete for aggregation.

Input tokens retain provider meaning, including cached input where the provider
includes it. Cached tokens are not added to input totals or subtracted to infer
billable usage. Output is the reported candidate count; do not infer reasoning
usage or assume input + output equals the provider total. No monetary estimate,
current pricing table, hard dollar limit, or token budget is implemented. Usage
arrives after model execution, so it cannot guarantee a hard bound on that call's
token consumption.

Existing metric names remain: `logical_model_calls`, `proposed`, `permitted`,
`rejected`, `executed`, `per_tool`, and `elapsed_seconds`. Provider HTTP-request
count remains null. Logical calls do not reveal SDK retries. Top-level
`model_identifier` records the requested model string or supplied BaseLlm model
label, not an inferred resolved version. `provider_identifier` is null unless
explicitly supplied; the existing live entry point labels its configured Gemini
Developer API route. No vendor inference is made from arbitrary model names.

`RequestConstraints.max_logical_model_calls` makes the existing model limit
configurable, retaining default 5. It accepts nonnegative integers; zero prevents
the first model call. The callback stops before an excess call and reports a
separate `budget_events` entry. Existing tool-attempt and execution limits remain
unchanged: excessive proposals are counted and rejected, with a corresponding
budget event rather than a fabricated capability error. A tool-budget rejection
appears in guard decisions and budget events; a model-budget stop adds no tool
proposal or guard rejection. Provider failures, empty retrieval and no invocation
remain separate. Defaults preserve the P1-C paths and instruction unchanged.

Focused offline tests cover complete/partial/missing/cached usage, explicit zero,
no inferred totals, identifiers, counts, configurable budgets and unchanged
canonical output. Existing P1-C tests continue covering tool budgets, per-tool
counts, rejection separation, elapsed time and operational failures.

Caching remains deferred. An **application/result cache** reuses safe prior work
and needs explicit validity/access policies. A **provider prompt/context cache**
may reuse prefixes and report cached-token counts; observing those counts neither
creates a cache nor proves a discount. No cache invalidation policy, semantic
cache, or blind caching of governance-sensitive results is introduced.

No routing, provider comparison, cheapest-model selection, additional provider,
fallback, local RTX 3090 serving, quality scoring, escalation, production cost
optimization, or general retry framework is implemented. Capability semantics
remain independent of model vendors and pricing.

An optional later smoke check could send only `Normalize 約三16.` through
`observe_requests` with A-only constraints and a two-logical-call budget, then
inspect raw usage and aggregates. Configure the Gemini environment locally first;
use the existing corpus loader without requesting retrieval. This needs separate
approval and would check metadata plumbing only, not repeat the eight-case study.
No live P1-C+ call has been made.

P1-C+ is the last planned horizontal milestone before returning to useful
CKAIS/BiblicalAI capabilities. If a horizontal feature is not blocking a real
capability, defer it. Caching and routing should wait for actual repeated-work
and quality/cost evidence rather than a generalized architecture opportunity.

## CKAIS Joshua Knowledge Workspace — Demo 1

Demo 1 is a local browser application for **Ask + minimal Browse + Evidence**.
FastAPI/Uvicorn serve one plain HTML/CSS/JavaScript page. No new dependencies,
shared contracts, database, authentication, model routing, or persistent cache are
introduced. The existing ignored three-PDF corpus remains local. The SDD remains
unchanged; a replaceable hybrid AI-native presentation layer is a future document
revision, not an architectural change in this demo.

`joshua_workspace.py` supplies a document-only agent through the optional
`agent_factory` argument of the existing governed `observe_requests()` runner.
Omitting that argument preserves the existing P1-C/P1-C+ two-tool behavior.
The Demo uses the unchanged document adapter/capability and `RequestConstraints`
permitting only document retrieval, with existing default budgets (five logical
model calls, four tool attempts, three executions). Fresh sessions, duplicate
rejection, payload checks, usage reporting, and error separation are reused.
The fixed workspace permission is not autonomous intent governance.

### Start locally

From the repository root, with the three PDFs already in
`applications/CKAIS/data/p1b-corpus/`:

```bash
cd /home/cbtang01/git/caif
source .venv/bin/activate
export GOOGLE_GENAI_USE_VERTEXAI=FALSE
# Keep your configured CAIF_ADK_MODEL and GEMINI_API_KEY (or GOOGLE_API_KEY)
# in the server environment. Do not put credentials in files or the browser.
python -m uvicorn joshua_workspace:app --app-dir applications/CKAIS --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/**. Starting the server, Browse, and View Source do
not call Gemini. Submitting Ask explicitly invokes the configured model and sends
retrieved internal pages to that provider. Missing model/key configuration returns
an application error; Browse still works. No automatic retries are added.
Use this as a loopback-only, single-user demo; do not expose it as a production
service. Each Ask is independent; there is no conversational memory.

### Three separate outputs

- **AI-generated Answer** is non-authoritative model presentation. When no search
  completed, the application reports that state. When completed searches all
  returned empty arrays, it replaces model prose with “No matching evidence was
  found in the searchable corpus.” Suppressed prose remains in diagnostics only.
- **Canonical Evidence** retains every executed search's batch, including empty
  batches and earlier positive results before later empty searches. Extracted page
  text and canonical JSON are displayed without modifying RetrievedEvidence or
  Citation. Repeated evidence may appear under multiple searches intentionally.
- **P1-C+ Diagnostics** shows logical calls, proposed/permitted/executed/rejected
  tool counts, reported tokens and coverage, elapsed time, guard decisions, tool
  errors, budget stops and provider errors. Full observations remain inspectable.
  Missing metrics are unavailable, not zero; logical calls are not HTTP requests.

Generated text and extracted source text render as text, not executable HTML.
A nonempty batch is only a lexical candidate: this application does not prove
answer relevance, speaker attribution, or semantic citation fidelity. Earlier
useful evidence remains visible even if final model prose overlooks it. No
speaker, author, topic, or date metadata is inferred. A question such as “What did
Pastor Li say about hospice?” may receive insufficient evidence: there is no
verified speaker index, translation layer, or semantic/cross-language retriever.
No evidence-grounded answer is shown after a no-tool clarification/decline; its
raw model wording remains available in diagnostics.

### Browse and original sources

Browse lists mechanically known filenames, original page counts, and searchable
versus empty/excluded page counts. There are no uploads or metadata editing.
The catalogue and existing corpus index are rebuilt in memory at startup.

View Source maps canonical `source_id` content hashes to a server-owned allowlist.
`/source/<hash>?page=N#page=N` serves original PDF bytes only after identity and
page-range checks. Client-supplied filesystem paths are never accepted. Changed
or unavailable sources fail explicitly; restart after restoring/replacing files.
Citation.uri remains null: source links are application presentation metadata.
Browser PDF viewers vary in page-fragment support; the requested PDF page is
also printed on the control for manual navigation. Source viewing can show pages
excluded from machine-readable retrieval. HTTP responses use `Cache-Control:
no-store`; the application writes no source contents or observations to disk.

### Offline verification

Run ordinary `pytest -v` in this directory and the existing adapter and two
capability directories. Workspace tests use synthetic temporary PDFs and scripted
models through real ADK, with network access blocked. They cover governed search,
canonical payload preservation, all-batch retention, empty/no-invocation states,
duplicate rejection, provider interruption, diagnostics, catalogue/source routing,
page validation, changed-file detection and request/configuration errors. Existing
P1-C/P1-C+ tests continue to exercise the unchanged default factory behavior.
No live model evaluation or browser-level automation is claimed by these tests.

## Demo 2 — Joshua Source Metadata & Contextual Retrieval

Demo 2 extends the same workspace and startup command with explicit source context.
It adds no dependency, shared contract, ontology, database, automatic metadata
extraction, or new retrieval algorithm. Demo 1 remains the fallback when the
catalogue is absent. The SDD is unchanged.

### Curated source assertions

`data/source-metadata.json` is application-local JSON, version `1.0`. It is **not
ignored** and is eligible for later version control. `.gitignore` needs no change:
only `data/p1b-corpus/` is ignored. Keep original PDFs there. Do not add confidential
or pastoral-private metadata to the versionable catalogue. The initial file holds
only controlled presentation metadata and short support notes, not page transcripts.

Each source uses its existing full SHA-256 `source_id` and has:

- `display_title` and `collection` facts;
- `event.label` and `event.date` facts (ISO date or null);
- `people` with `credited_presenter`, `mentioned_person`, or `credited_author`
  roles, supported labels, and human-curated lookup aliases;
- human-curated topic labels/aliases with supporting page locators;
- per-assertion `support`: `basis`, `pages`, `review_status`, and a short `note`.

Bases are `document`, `human_curated`, `configuration`, or `unknown`. Review status
is respectively `document_supported`, `curated`, `curated`, or `unconfirmed`.
Unknown fact values are null. Absent presenter/author credits display as
“Unknown / unconfirmed”; aliases never create those credits. Collection membership
asserted by configuration is distinct from a documented original event/venue.
Bible-reference metadata is omitted; no Scripture indexing or correction occurs.

The loader rejects malformed JSON, duplicate keys/identities, missing or unknown
source identities, unknown fields, inconsistent support/status, invalid dates,
and out-of-range support pages. A present catalogue must cover each configured
source exactly once. Errors are explicit startup configuration failures, not
empty search results. Missing metadata retains filename-based Demo 1 behavior.

Initial assertions:

| Source | Recorded context | Limits |
| --- | --- | --- |
| `AI知多少.pdf` | Display title `AI知多少—年長朋友的AI話題`; credited presenter 湯傳斌; CBCGB約書亞團契; 2026-01-05 (page 1); AI/人工智慧 topic (pages 1–2) | No English personal name or independent authorship inferred |
| `death.pdf` | Bilingual title `從聖經的死亡觀看安樂死議題 / Biblical View on Death and Euthanasia`; credited presenter 張立明 / Curtis Chang (page 1); death, euthanasia, hospice topics | Original event/date unknown; Joshua membership is configured. Dates in cited material and page 63's different event are not this presentation's event date |
| `李牧師_約書亞團契.pdf` | Filename display-title fallback; 波士頓郊區華人聖經教會 約書亞團契; 2026-05-11 (opening page); 李牧師 as mentioned person (pages 25–28); hospice and end-of-life-care topics (pages 3, 30) | Presenter and author UNKNOWN. Pastor Li / Pastor Lee are lookup aliases only. Page 5's separate date does not replace the opening-page date |

Topic tags describe material in a source; they do not establish relevance of every
page or attribute every quotation to a credited presenter. No full identity for
Pastor Li is asserted. Human confirmation would be a future explicit metadata edit,
not a consequence of model prose. The JSON file is authoritative for exact entries.

### Browse and explicit Ask scope

Browse supports collection, event, year, person, person-role and topic facets.
Unknown dates do not match a year. Person and role filters must match the same
person entry. NFC/casefold/whitespace-normalized exact label/alias matching is used;
there is no fuzzy name resolution, substring identity matching, or inferred synonym
expansion. Multiple matching sources remain candidates; entry order never resolves
an ambiguous alias. Filters combine with AND, with OR among explicit source IDs.

Cards show curated titles alongside original filenames, known dates/credits,
mentioned people separately, topics, and expandable assertion support. Check
individual documents and enable “Limit Ask to checked documents” to constrain Ask.
An enabled empty selection means no documents, never all documents. Browse filters
alone do not silently constrain Ask; the interface labels that distinction.
Original View Source allowlisting and canonical Citation.uri remain unchanged.

### Governed source context and retrieval

The workspace supplies an application-local `retrieve_document_evidence` binding
under the existing tool name and P1-C/P1-C+ budgets. This does not change the shared
ADK adapter, retrieval capability, or canonical contracts. The model proposes:

- `operation="catalogue"`: list matching source metadata; no PDF page retrieval;
- `operation="search"` (default): select sources, then use the unchanged capability
  to retrieve page evidence with `query` and `top_k`.

Both operations accept `source_ids`, `person`, `role`, `topic`, `year`, `collection`,
and `event`. User scope is enforced independently of model arguments. Unknown IDs,
invalid filters or attempted scope broadening produce a separate application-tool
`InvalidSourceSelection` error, not a guard rejection or a broadened search.
Unmatched valid filters return `no_metadata_source_match` and do not invoke page
retrieval. No argument repair or automatic alternative search takes place.

Selection occurs **before lexical ranking/top-k**, by supplying selected paths to
the existing caller-controlled corpus interface. All-source searches reuse the
loaded corpus; subset searches rebuild a temporary corpus without a persistent
cache, and without touching capability internals. Canonical evidence objects,
filenames in Citation.title, page locators, trust labels, and null Citation.uri are
unchanged. Source context is application transport/presentation data alongside
those objects, never appended to their content or canonical fields.

The model receives the catalogue within the user-selected scope and still chooses
whether to list, retrieve, clarify or decline. A catalogue lookup does not cause
Python to initiate another tool call. Source metadata supports selection; it does
not turn deterministic filtering into an autonomous planner or solve relevance.

The unchanged experiment records tool envelopes. The workspace projects them into
`source_context_results` and actual `evidence_results`, retaining exact original
adapter returns, tool responses, payload checks and call IDs in diagnostics.
Metadata-only operations never populate the workspace's canonical evidence list.
All tool dispatches still consume the existing budget, including catalogue lookups;
separate operation/status fields distinguish them from completed page searches.

Visible states remain distinct:

| State | Presentation |
| --- | --- |
| Metadata-only catalogue match | Deterministic source listing under Source Context; not a generated evidence answer |
| No source match | No sources matched filters/scope; no page retrieval performed |
| Page search returns `[]` | No matching evidence in searchable content; unsupported model prose suppressed |
| No tool/page invocation | Search not completed/performed; no fabricated evidence |
| Guard, tool, provider, or budget failure | Original separate diagnostic collections, with earlier results retained |

All earlier evidence and source-context batches remain available after later empty
results or failures. Nonempty candidates still do not prove model prose is faithful.
Catalogue-only prose is replaced by the deterministic listing, while raw model
presentation remains inspectable in diagnostics.

Expected uses: Dr. Chang queries can select the credited source; Pastor Li/Lee
queries can find the mentioned-person source without upgrading its attribution;
“presentations about death” can list curated topic matches; “Joshua in 2026” can
list supported dates in this small catalogue without claiming a complete programme.
The lexical retriever and cross-language limitations are unchanged.

### Demo 2 verification

Synthetic offline tests cover source/hash integrity, assertions and unknowns,
alias ambiguity, scope enforcement, filtering before top-k, catalogue versus empty
page retrieval, canonical preservation, governed call/duplicate/budget accounting,
Browse filters, and absent/malformed catalogue behavior. No real document text or
private metadata enters fixtures. Live model behavior is not asserted by these tests.
No Gemini invocation is required for catalogue or local retrieval qualification.

## Demo 3A — member experience and authorization foundation

Demo 3A adds application-local authorization, three-document Browse pages, and
separate normal/support response projections. It adds no authentication library,
identity provider, database, shared contract, or dependency. The SDD is unchanged.

### Source policy

`data/source-access.json` must identify every configured source exactly once by
its canonical SHA-256 source ID. Missing, malformed, duplicate, unknown, or
incomplete entries fail startup. All three current Joshua PDFs are approved for
public access and classified as `public`. Future Joshua-only documents can use
`joshua_members`; `restricted` is reserved and denied to every Demo 3A profile.

This manifest is separate from curated source metadata and canonical evidence
labels. Existing RetrievedEvidence/Citation objects remain unchanged, including
canonical `internal` classification and null Citation.uri. Application permissions
are determined by the manifest, never by model output or trust labels.

### Fixed local simulated identities

The server resolves one profile at startup. It accepts no browser identity claims.
Headers, cookies, and query parameters do not select an identity; extra Ask body
fields, including role claims, are rejected. Restart to change profiles.

| Profile | Document access | Diagnostics |
| --- | --- | --- |
| `public` (default) | Public only | No |
| `joshua_member` | Public + Joshua | No |
| `developer_support` | Public only | Own request only |
| `joshua_member_support` | Public + Joshua | Own request only |

Every non-public profile requires `CKAIS_LOCAL_SIMULATION=1`. The page visibly
shows **Local Simulation Mode** whenever that setting is active. Support status
is independent of membership. There is no authentication or secure multi-user
session: anyone controlling the server process can change its profile. Bind only
to loopback; hostname/origin checks supplement that binding, not replace it.

From the repository root, start the member view:

```bash
CKAIS_LOCAL_SIMULATION=1 CKAIS_LOCAL_PROFILE=joshua_member \
  .venv/bin/python -m uvicorn joshua_workspace:app \
  --app-dir applications/CKAIS --host 127.0.0.1 --port 8000
```

Stop it before starting the support-only view on the same port:

```bash
CKAIS_LOCAL_SIMULATION=1 CKAIS_LOCAL_PROFILE=developer_support \
  .venv/bin/python -m uvicorn joshua_workspace:app \
  --app-dir applications/CKAIS --host 127.0.0.1 --port 8000
```

Use `CKAIS_LOCAL_PROFILE=joshua_member_support` to inspect diagnostics while
searching with membership and diagnostic privileges together. All profiles can
access the three current public PDFs. Public mode
requires neither setting (ensure inherited profile/simulation variables are unset).
Open <http://127.0.0.1:8000/>. Browse and source viewing make no model calls.
Submitting Ask with available documents still explicitly invokes the previously
configured model/provider; offline validation never submits requests to Gemini.

### Enforcement and presentation

Authorization precedes Browse filters, facet generation, counts, and pagination.
Ask intersects authorized documents with explicit user selection and tool filters;
the model cannot broaden that scope. Only that catalogue reaches the model, and
only selected paths enter retrieval before ranking/top-k. Evidence source IDs are
validated before tool results reach the model and again before browser projection.
Unexpected out-of-scope evidence fails the request closed. Filename-only Demo 1
fallback uses the same authorized binding. Direct PDF routes authorize before
reading bytes or checking the requested page. Unknown/inaccessible IDs share safe
errors. PDF hashes remain identifiers, not bearer permissions.

Normal `/ask` responses contain only `answer`, `evidence` (excerpts, citations and
source presentation data), and `sources` (metadata listings). They omit canonical
JSON records, tool traces, provider information, usage and governance diagnostics.
Support profiles additionally receive a server-projected `diagnostics` record and
canonical evidence/context batches for their own authorized request. Operational
exception text is excluded; existing governed usage records and cost metrics are
preserved. There is no cross-request diagnostics store or global support browser.

`/documents` returns `items`, `page`, fixed `page_size=3`, authorized filtered
`total_items`/`total_pages`, and facets from authorized documents. Ordering is
stable by display title/filename and source ID. Pages are one-based; page zero is
invalid, beyond-end pages are empty, and zero matches has zero total pages.
Filters reset the UI to page one. Checked documents persist across pages and
filter changes, with a total selection count and Clear selection control. Browse
filters alone do not constrain Ask; an enabled empty explicit selection means no
documents and makes no model call. `/profile` returns only the current fixed
profile, simulation indication, and support UI capability.

### Offline verification and remaining scope

Tests use synthetic temporary PDFs, scripted models, and blocked network access.
Coverage includes all four profiles, reserved restricted denial, forged browser
claims, unknown/unauthorized ID equivalence, PDF URLs, metadata/facet/count leakage,
explicit scope, pre-top-k filtering, unauthorized evidence injection, model-context
isolation, no-metadata fallback, normal/support projections, manifest failures,
pagination, and existing governance/canonical/cost regressions.

Run these separately from the repository root:

```bash
(cd applications/CKAIS && ../../.venv/bin/python -m pytest -q)
(cd adapters/google-adk && ../../.venv/bin/python -m pytest -q)
(cd capabilities/document-retrieval && ../../.venv/bin/python -m pytest -q)
(cd capabilities/bible-reference-normalization && ../../.venv/bin/python -m pytest -q)
.venv/bin/python -m pip check
git diff --check
```

Demo 3B must replace the simulated principal resolver with verified identity and
membership, secure session/sign-out/revocation behavior, and deployment controls.
No registration, login, password storage, membership verification, or production
multi-user security is claimed here. PDF access releases the authorized original
whole document; the page parameter is a navigation aid, not page-level redaction.
Lexical relevance and generated-answer fidelity retain their existing limitations.
