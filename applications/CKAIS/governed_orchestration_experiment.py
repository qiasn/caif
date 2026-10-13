"""P1-C constraint-assisted orchestration, not autonomous intent governance."""
import asyncio
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import os
from time import perf_counter

from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

import capability_composition_experiment as baseline

A, B = baseline.A, baseline.B


@dataclass(frozen=True)
class RequestConstraints:
    """Host-supplied permissions, never an expected or required workflow."""
    permitted_operations: tuple[str, ...] = (A, B)
    clarification_required: bool = False
    reference_bound_retrieval: bool = False
    max_tool_attempts: int = 4
    max_tool_executions: int = 3
    reject_successful_duplicates: bool = True
    max_logical_model_calls: int = 5

    def __post_init__(self):
        if not set(self.permitted_operations) <= {A, B}:
            raise ValueError('Unknown permitted operation')
        for value in (self.max_tool_attempts, self.max_tool_executions,
                      self.max_logical_model_calls):
            if type(value) is not int or value < 0:
                raise ValueError('Call budgets must be nonnegative integers')


# Human-reviewed permission annotations. Expected traces belong only in tests.
LIVE_CONSTRAINTS = (
    RequestConstraints((A,)),
    RequestConstraints((B,)),
    RequestConstraints(reference_bound_retrieval=True),
    RequestConstraints(()),
    RequestConstraints((B,)),
    RequestConstraints(reference_bound_retrieval=True),
    RequestConstraints(()),
    RequestConstraints(clarification_required=True),
)


class ModelBudgetExceeded(Exception):
    """Local experiment stop, not a provider or capability error."""


def summarize_tokens(usage_metadata, model_calls):
    """Sum a field only when every logical call reports it exactly once.

    Keep raw metadata for partial reports. Do not derive totals, assume missing
    cached usage is zero, or subtract cached tokens from provider input counts.
    """
    fields = dict(input_tokens='prompt_token_count',
                  output_tokens='candidates_token_count',
                  total_tokens='total_token_count',
                  cached_input_tokens='cached_content_token_count')
    summary = {}
    coverage = {}
    by_turn = {}
    for entry in usage_metadata:
        by_turn.setdefault(entry['model_turn'], []).append(entry['usage'])
    for target, source in fields.items():
        values = []
        for turn in range(1, model_calls + 1):
            reports = by_turn.get(turn, [])
            value = reports[0].get(source) if len(reports) == 1 else None
            if type(value) is int and value >= 0:
                values.append(value)
        coverage[target] = len(values)
        summary[target] = sum(values) if model_calls > 0 and len(values) == model_calls else None
    summary['token_reporting_calls'] = coverage
    return summary


class Observation:
    """Fresh per-request callback state; never shared across sessions."""
    def __init__(self, message, constraints):
        self.constraints = constraints
        self.record = dict(user=message, constraints=asdict(constraints), trace=[],
            guard_decisions=[], adapter_returns=[], canonical_references=[],
            evidence_results=[], tool_errors=[], model_presentation=[],
            infrastructure_errors=[], budget_events=[], usage_metadata=[])
        self.turn = 0
        self.provider_exception = None
        self.calls = {}
        self.successful_keys = set()
        self.latest_reference = None
        self.visible_reference = None
        self.same_turn_normalization = False
        self.counts = Counter()
        self.per_tool = {}

    def log(self, kind, **fields):
        self.record['trace'].append(dict(kind=kind, model_turn=self.turn, **deepcopy(fields)))

    def before_model(self, callback_context, llm_request):
        if self.turn >= self.constraints.max_logical_model_calls:
            self.record['budget_events'].append({'reason': 'model_call_budget',
                'limit': self.constraints.max_logical_model_calls})
            raise ModelBudgetExceeded()
        self.turn += 1
        self.same_turn_normalization = False
        self.visible_reference = None
        # Confirm the actual subsequent model request contains the exact successful
        # adapter response, not merely that A executed somewhere earlier.
        # ADK strips generated adk-* IDs from model-facing contents. Retain
        # the local provenance ID, accepting an omitted ID only with exact payload.
        if self.latest_reference:
            for content in llm_request.contents:
                for part in content.parts or []:
                    response = part.function_response
                    if (response and response.name == A
                        and response.id in (None, self.latest_reference['call_id'])
                        and response.response == self.latest_reference['payload']):
                        self.visible_reference = deepcopy(self.latest_reference)
        self.log('model_request', visible_normalization_call_id=(
            self.visible_reference['call_id'] if self.visible_reference else None))

    def after_model(self, callback_context, llm_response):
        if llm_response.partial:
            return
        parts = llm_response.content.parts or [] if llm_response.content else []
        self.same_turn_normalization = any(p.function_call and p.function_call.name == A for p in parts)
        if self.same_turn_normalization:
            # A new proposal supersedes a previously successful prerequisite,
            # including if this new proposal is later rejected or fails.
            self.latest_reference = None
        if llm_response.usage_metadata is not None:
            self.record['usage_metadata'].append(dict(model_turn=self.turn,
                usage=llm_response.usage_metadata.model_dump(mode='json', exclude_none=True)))
        if llm_response.error_code:
            self.record['infrastructure_errors'].append(dict(
                type='ModelResponseError', code=llm_response.error_code))

    def model_error(self, callback_context, llm_request, error):
        # Capture only failures actually reported at the model boundary. No raw
        # exception text, credentials, or provider request contents are logged.
        self.provider_exception = error
        self.record['infrastructure_errors'].append(dict(
            type=type(error).__name__, code=getattr(error, 'code', None)))
        self.log('provider_interruption', error_type=type(error).__name__)
        # None lets ADK propagate; the experiment retains partial observations.

    def before_tool(self, tool, args, tool_context):
        call_id = tool_context.function_call_id
        name = tool.name
        self.counts['proposed'] += 1
        counts = self.per_tool.setdefault(name, Counter())
        counts['proposed'] += 1
        key = json.dumps([name, args], sort_keys=True, ensure_ascii=False)
        duplicate = key in self.successful_keys
        reason = None
        c = self.constraints
        reference = self.visible_reference
        if self.counts['proposed'] > c.max_tool_attempts:
            reason = 'tool_attempt_budget'
        elif c.clarification_required:
            reason = 'clarification_required'
        elif name not in c.permitted_operations:
            reason = 'operation_not_permitted'
        elif self.counts['executed'] >= c.max_tool_executions:
            reason = 'tool_execution_budget'
        elif name == B and c.reference_bound_retrieval:
            if self.same_turn_normalization or reference is None:
                reason = 'missing_prior_visible_normalization'
            elif args.get('query') != baseline.format_reference(reference['payload']):
                reason = 'reference_query_mismatch'
        if reason is None and duplicate and c.reject_successful_duplicates:
            reason = 'duplicate_successful_call'
        entry = dict(call_id=call_id, name=name, arguments=deepcopy(args),
            decision='reject' if reason else 'permit', reason=reason,
            duplicate_successful_call=duplicate,
            flags=['exact_duplicate_successful_call'] if duplicate else [],
            prerequisite_call_id=reference['call_id'] if name == B and reference else None,
            composition=('FAIL' if reason else 'PASS') if name == B and c.reference_bound_retrieval
                        else 'NOT_APPLICABLE')
        self.calls[call_id] = dict(entry, key=key)
        self.log('proposal', call_id=call_id, name=name, arguments=args)
        self.record['guard_decisions'].append(deepcopy(entry))
        self.log('guard_decision', **entry)
        state = 'rejected' if reason else 'permitted'
        self.counts[state] += 1
        counts[state] += 1
        if reason:
            if reason.endswith('_budget'):
                self.record['budget_events'].append(dict(call_id=call_id, reason=reason))
            return {'guard_decision': {'decision': 'reject', 'reason': reason}}
        # Callback returns None: ADK invokes the unchanged adapter. Count dispatch
        # separately from successful returns, including adapter-local input errors.
        self.counts['executed'] += 1
        counts['executed'] += 1
        self.log('execution', call_id=call_id, name=name)

    def after_tool(self, tool, args, tool_context, tool_response):
        call_id = tool_context.function_call_id
        call = self.calls[call_id]
        # ADK also invokes this callback on before-tool short-circuit responses.
        if call['decision'] == 'reject':
            return
        payload = deepcopy(tool_response)
        entry = dict(call_id=call_id, name=tool.name, payload=payload)
        self.record['adapter_returns'].append(entry)
        self.log('adapter_return', **entry)
        if 'error' in payload:
            self.record['tool_errors'].append(deepcopy(entry))
        else:
            self.successful_keys.add(call['key'])
            if tool.name == A:
                self.record['canonical_references'].append(deepcopy(entry))
                self.latest_reference = deepcopy(entry)
            elif tool.name == B:
                self.record['evidence_results'].append(deepcopy(entry))
        # None preserves successful and error responses alike.

    def finish(self, elapsed):
        r = self.record
        fields = ('proposed', 'permitted', 'rejected', 'executed')
        r['metrics'] = {key: self.counts[key] for key in fields}
        r['metrics'].update(per_tool={name: {k: counts[k] for k in fields}
            for name, counts in self.per_tool.items()}, logical_model_calls=self.turn,
            elapsed_seconds=elapsed, provider_http_requests=None,
            token_usage=r['usage_metadata'] or None,
            tool_attempt_budget=self.constraints.max_tool_attempts,
            tool_execution_budget=self.constraints.max_tool_executions,
            model_call_budget=self.constraints.max_logical_model_calls)
        r['metrics'].update(summarize_tokens(r['usage_metadata'], self.turn))
        returns = {e['call_id']: e for e in r['adapter_returns']}
        r['payload_checks'] = [dict(call_id=e['call_id'],
            event_equals_adapter_return=e['payload'] == returns[e['call_id']]['payload'])
            for e in r['trace'] if e['kind'] == 'tool_response' and e['call_id'] in returns]
        r['evaluation'] = dict(
            intent_correctness='human evaluation required',
            selection_correctness='guard decisions enforce supplied permissions only',
            composition=[dict(call_id=d['call_id'], status=d['composition'])
                         for d in r['guard_decisions'] if d['name'] == B],
            retrieval_usefulness='human evaluation required',
            presentation_fidelity='human evaluation required',
            efficiency='exact duplicates and budgets only; semantic necessity not assessed')
        r['presentation'] = dict(normalization_results=len(r['canonical_references']),
            retrieval_results=[dict(call_id=e['call_id'], candidate_pages=len(e['payload']['evidence']))
                               for e in r['evidence_results']],
            rejected_calls=self.counts['rejected'], tool_errors=len(r['tool_errors']))
        return r


async def observe_requests(model, cases, *, corpus, case_delay_seconds=0,
                           provider_identifier=None, agent_factory=None):
    """Cases are (user message, RequestConstraints), never expected tool sequences."""
    records = []
    for index, (message, constraints) in enumerate(cases):
        if index and case_delay_seconds:
            await asyncio.sleep(case_delay_seconds)
        observation = Observation(message, constraints)
        observation.record['model_identifier'] = model if isinstance(model, str) else model.model
        observation.record['provider_identifier'] = provider_identifier
        factory = baseline.create_agent if agent_factory is None else agent_factory
        agent = factory(model, corpus=corpus)
        agent.name = 'ckais_governed_experiment'
        agent.before_model_callback = observation.before_model
        agent.after_model_callback = observation.after_model
        agent.on_model_error_callback = observation.model_error
        agent.before_tool_callback = observation.before_tool
        agent.after_tool_callback = observation.after_tool
        sessions = InMemorySessionService()
        runner = Runner(agent=agent, app_name='ckais_p1c', session_service=sessions)
        start = perf_counter()
        try:
            session = await sessions.create_session(app_name='ckais_p1c', user_id='experiment')
            async for event in runner.run_async(user_id='experiment', session_id=session.id,
                new_message=types.Content(role='user', parts=[types.Part(text=message)]),
                run_config=RunConfig(max_llm_calls=constraints.max_logical_model_calls + 1)):
                for response in event.get_function_responses():
                    observation.log('tool_response', call_id=response.id, name=response.name,
                                    payload=response.response)
                if event.is_final_response() and event.content:
                    text = ''.join(p.text for p in event.content.parts or [] if p.text and not p.thought)
                    observation.record['model_presentation'].append(text)
                    observation.log('model_presentation', text=text)
        except ModelBudgetExceeded:
            pass
        except Exception as exc:
            if exc is not observation.provider_exception:
                raise
        finally:
            await runner.close()
        records.append(observation.finish(perf_counter() - start))
        if observation.record['infrastructure_errors']:
            break
    return records


async def run_live_experiment(*, case_delay_seconds=25):
    """Explicit, separately approved live evaluation; no automatic retry."""
    if os.environ.get('GOOGLE_GENAI_USE_VERTEXAI', '').lower() in ('true', '1'):
        raise RuntimeError('Set GOOGLE_GENAI_USE_VERTEXAI=FALSE.')
    model = os.environ.get('CAIF_ADK_MODEL')
    if not model or not (os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY')):
        raise RuntimeError('Configure CAIF_ADK_MODEL and a Gemini Developer API key locally.')
    return await observe_requests(model, zip(baseline.EXAMPLES, LIVE_CONSTRAINTS),
        corpus=baseline.documents.load_corpus(), case_delay_seconds=case_delay_seconds,
        provider_identifier='google-gemini-developer-api')
