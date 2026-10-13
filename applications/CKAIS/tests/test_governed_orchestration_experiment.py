"""Real ADK execution with supplied model decisions and synthetic source pages."""
import asyncio
import importlib.util
from pathlib import Path
import socket

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types
from google.genai.errors import APIError
import governed_orchestration_experiment as app

A, B = app.A, app.B


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Offline test attempted network')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket, 'getaddrinfo', forbidden)
    for key in ('GOOGLE_API_KEY', 'GEMINI_API_KEY', 'CAIF_ADK_MODEL', 'GOOGLE_GENAI_USE_VERTEXAI'):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def corpus(tmp_path):
    source = Path(__file__).resolve().parents[3] / 'capabilities/document-retrieval/tests/pdf_fixtures.py'
    spec = importlib.util.spec_from_file_location('guard_pdf', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = module.make_pdf(tmp_path / 'test.pdf', ['John 3:16 synthetic', 'faith synthetic'])
    return app.baseline.documents.load_corpus([path])


def a(raw='約三16'):
    return (A, {'raw_reference': raw})


def b(query='John 3:16'):
    return (B, {'query': query})


class Scripted(BaseLlm):
    model: str = 'scripted-offline'
    steps: list = []
    index: int = 0
    fail_at: int = -1
    with_usage: bool = False

    async def generate_content_async(self, llm_request, stream=False):
        index = self.index
        self.index += 1
        if index == self.fail_at:
            raise APIError(429, {'error': {'code': 429, 'message': 'test quota'}})
        if index < len(self.steps):
            if index:
                assert any(p.function_response for c in llm_request.contents for p in c.parts or [])
            parts = [types.Part(function_call=types.FunctionCall(name=name, args=args))
                     for name, args in self.steps[index]]
        else:
            parts = [types.Part(text='Misleading prose: no evidence, but I claim canonical success.')]
        yield LlmResponse(content=types.Content(role='model', parts=parts),
            usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=12,
                candidates_token_count=3, total_token_count=15) if self.with_usage else None)


def run(corpus, steps, constraints=None, **kwargs):
    model = Scripted(steps=steps, **kwargs)
    return asyncio.run(app.observe_requests(model,
        [('request', constraints or app.RequestConstraints())], corpus=corpus))[0]


def reasons(r):
    return [d['reason'] for d in r['guard_decisions']]


def test_only_existing_tools_and_no_expected_trace():
    assert 'expected_tools' not in app.RequestConstraints.__dataclass_fields__
    assert len(app.LIVE_CONSTRAINTS) == len(app.baseline.EXAMPLES) == 8


@pytest.mark.parametrize('steps,constraints,counts', [
    ([[a()]], app.RequestConstraints((A,)), (1, 0)),
    ([[b()]], app.RequestConstraints((B,)), (0, 1)),
    ([[a()], [b()]], app.RequestConstraints(reference_bound_retrieval=True), (1, 1)),
    ([], app.RequestConstraints(()), (0, 0)),
])
def test_permitted_paths(corpus, steps, constraints, counts):
    r = run(corpus, steps, constraints)
    assert (len(r['canonical_references']), len(r['evidence_results'])) == counts
    assert all(x['event_equals_adapter_return'] for x in r['payload_checks'])
    assert r['metrics']['executed'] == sum(counts)
    assert r['metrics']['token_usage'] is None
    assert r['model_presentation']
    if counts[0]:
        assert r['canonical_references'][0]['payload'] == app.baseline.normalization._adapter.normalize_bible_reference('約三16')
    if counts[1]:
        assert r['evidence_results'][0]['payload'] == {'evidence': corpus.retrieve('John 3:16')}
        assert r['evaluation']['composition'][0]['status'] == ('PASS' if constraints.reference_bound_retrieval else 'NOT_APPLICABLE')


@pytest.mark.parametrize('proposal,c', [
    (a(), app.RequestConstraints(clarification_required=True)),
    (a(), app.RequestConstraints((B,))),
    (b(), app.RequestConstraints((A,))),
])
def test_rejection_does_not_execute(corpus, monkeypatch, proposal, c):
    def forbidden(*args, **kwargs):
        pytest.fail('Rejected capability executed')
    monkeypatch.setattr(corpus, 'retrieve', forbidden)
    monkeypatch.setattr(app.baseline.normalization._adapter._capability, 'normalize_reference', forbidden)
    r = run(corpus, [[proposal]], c)
    assert r['metrics']['rejected'] == 1 and r['metrics']['executed'] == 0
    assert not r['adapter_returns'] and not r['tool_errors']
    assert not r['canonical_references'] and not r['evidence_results']
    assert any(e['kind'] == 'tool_response' and 'guard_decision' in e['payload'] for e in r['trace'])


@pytest.mark.parametrize('steps', [
    [[b()]], [[a('John 3:16,18')], [b()]], [[a(), b()]], [[b(), a()]],
    [[a()], [a('John 3:16,18')], [b()]],
    [[a()], [a('John 3:17')], [b()]],
    [[a()], [a('John 3:17'), b()]],
])
def test_prerequisites(corpus, steps):
    r = run(corpus, steps, app.RequestConstraints(reference_bound_retrieval=True,
                                                max_tool_attempts=8, max_tool_executions=8))
    assert not r['evidence_results']
    assert r['evaluation']['composition'][-1]['status'] == 'FAIL'


@pytest.mark.parametrize('query', ['Joshua John 3:16', 'John 3:17', 'salvation love gospel'])
def test_no_argument_repair(corpus, query):
    r = run(corpus, [[a()], [b(query)]], app.RequestConstraints(reference_bound_retrieval=True))
    assert reasons(r)[-1] == 'reference_query_mismatch'
    assert r['guard_decisions'][-1]['arguments']['query'] == query
    assert len(r['adapter_returns']) == 1


def test_model_may_correct_after_rejection(corpus):
    r = run(corpus, [[a()], [b('Joshua John 3:16')], [b()]],
            app.RequestConstraints(reference_bound_retrieval=True))
    assert [e['status'] for e in r['evaluation']['composition']] == ['FAIL', 'PASS']
    assert r['metrics']['executed'] == 2


def test_error_empty_and_positive_remain_distinct(corpus):
    r = run(corpus, [[b('faith')], [b('unfindableword')], [a('John 3:16,18')]])
    assert len(r['evidence_results'][0]['payload']['evidence']) == 1
    assert r['evidence_results'][1]['payload'] == {'evidence': []}
    assert r['tool_errors'][0]['payload']['error']['type'] == 'UnsupportedSyntax'
    assert r['canonical_references'] == []
    assert r['presentation']['retrieval_results'][0]['candidate_pages'] == 1
    assert 'no evidence' in r['model_presentation'][0]


@pytest.mark.parametrize('reject', [True, False])
def test_exact_duplicate(corpus, reject):
    r = run(corpus, [[b('faith')], [b('faith')]],
            app.RequestConstraints(reject_successful_duplicates=reject))
    assert r['guard_decisions'][1]['duplicate_successful_call'] is True
    assert r['guard_decisions'][1]['flags'] == ['exact_duplicate_successful_call']
    assert r['metrics']['executed'] == (1 if reject else 2)
    assert len(r['evidence_results']) == (1 if reject else 2)


@pytest.mark.parametrize('c,reason', [
    (app.RequestConstraints(max_tool_attempts=1), 'tool_attempt_budget'),
    (app.RequestConstraints(max_tool_executions=1), 'tool_execution_budget'),
])
def test_budgets(corpus, c, reason):
    r = run(corpus, [[b('faith')], [b('John')]], c)
    assert reasons(r) == [None, reason]
    assert r['metrics']['proposed'] == 2
    assert r['metrics']['permitted'] == r['metrics']['executed'] == r['metrics']['rejected'] == 1
    assert r['budget_events'][0]['reason'] == reason
    assert len(r['evidence_results']) == 1


def test_model_budget_bounds_rejection_loop(corpus):
    r = run(corpus, [[a()]] * 7, app.RequestConstraints(()))
    assert r['metrics']['logical_model_calls'] == 5
    assert r['metrics']['executed'] == 0
    assert r['budget_events'][-1]['reason'] == 'model_call_budget'


def test_provider_interruption_preserves_partial(corpus):
    r = run(corpus, [[a()]], fail_at=1)
    assert len(r['canonical_references']) == 1
    assert r['infrastructure_errors'][0]['code'] == 429
    assert r['tool_errors'] == [] and r['model_presentation'] == []


def test_usage_is_reported_not_estimated(corpus):
    r = run(corpus, [], with_usage=True)
    assert r['metrics']['token_usage'][0]['usage']['total_token_count'] == 15
    assert r['metrics']['provider_http_requests'] is None
    assert r['metrics']['elapsed_seconds'] >= 0


def test_sessions_do_not_share_prerequisites(corpus):
    # Second request proposes B; the first request's A cannot authorize it.
    class PerRequest(BaseLlm):
        model: str = 'scripted-offline'
        async def generate_content_async(self, llm_request, stream=False):
            responses = [p.function_response for c in llm_request.contents for p in c.parts or [] if p.function_response]
            message = next(p.text for c in llm_request.contents if c.role == 'user' for p in c.parts or [] if p.text)
            proposal = a() if message == 'first' else b()
            parts = [types.Part(text='done')] if responses else [types.Part(function_call=types.FunctionCall(name=proposal[0], args=proposal[1]))]
            yield LlmResponse(content=types.Content(role='model', parts=parts))
    c = app.RequestConstraints(reference_bound_retrieval=True)
    first, second = asyncio.run(app.observe_requests(PerRequest(), [('first', c), ('second', c)], corpus=corpus))
    assert first['canonical_references']
    assert reasons(second) == ['missing_prior_visible_normalization']


def test_operational_tool_error_not_provider_error(corpus, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError('test operational failure')
    monkeypatch.setattr(corpus, 'retrieve', broken)
    with pytest.raises(RuntimeError, match='test operational failure'):
        run(corpus, [[b()]])


def test_live_preflight():
    with pytest.raises(RuntimeError):
        asyncio.run(app.run_live_experiment())


def test_composition_pass_independent_of_empty_retrieval(corpus):
    r = run(corpus, [[a('Obadiah 21')], [b('Obadiah 1:21')]],
            app.RequestConstraints(reference_bound_retrieval=True))
    assert r['evaluation']['composition'][0]['status'] == 'PASS'
    assert r['evidence_results'][0]['payload'] == {'evidence': []}
    assert r['tool_errors'] == []


def test_rejected_attempts_consume_attempt_budget(corpus):
    r = run(corpus, [[a()], [b('faith')]],
            app.RequestConstraints((B,), max_tool_attempts=1))
    assert reasons(r) == ['operation_not_permitted', 'tool_attempt_budget']
    assert r['metrics']['proposed'] == r['metrics']['rejected'] == 2
    assert r['metrics']['executed'] == 0


def test_a_success_does_not_automatically_invoke_b(corpus):
    r = run(corpus, [[a()]], app.RequestConstraints(reference_bound_retrieval=True))
    assert r['metrics']['executed'] == 1
    assert r['evaluation']['composition'] == []
    assert r['evidence_results'] == []


@pytest.mark.parametrize('limit', [0, 1, 2, 6])
def test_configurable_model_budget(corpus, limit):
    r = run(corpus, [[a()]] * 8,
            app.RequestConstraints((), max_logical_model_calls=limit))
    assert r['metrics']['logical_model_calls'] == limit
    assert r['metrics']['model_call_budget'] == limit
    assert r['budget_events'][-1] == {'reason': 'model_call_budget', 'limit': limit}
    assert r['metrics']['proposed'] == limit
    assert len(r['guard_decisions']) == limit  # Budget stop adds no guard rejection.
    assert not r['tool_errors'] and not r['infrastructure_errors']
    assert not r['canonical_references'] and not r['evidence_results']


@pytest.mark.parametrize('limit', [-1, True, 1.5])
def test_invalid_model_budget(limit):
    with pytest.raises(ValueError):
        app.RequestConstraints(max_logical_model_calls=limit)


def test_token_summary_and_identity(corpus):
    r = run(corpus, [[a()]], with_usage=True)
    m = r['metrics']
    assert (m['input_tokens'], m['output_tokens'], m['total_tokens']) == (24, 6, 30)
    assert m['cached_input_tokens'] is None
    assert m['token_reporting_calls']['cached_input_tokens'] == 0
    assert m['token_reporting_calls']['total_tokens'] == 2
    assert m['logical_model_calls'] == 2
    assert m['per_tool'][A] == dict(proposed=1, permitted=1, rejected=0, executed=1)
    assert r['model_identifier'] == 'scripted-offline'
    assert r['provider_identifier'] is None
    assert r['canonical_references'][0]['payload'] == app.baseline.normalization._adapter.normalize_bible_reference('約三16')


def test_missing_metadata_and_failed_turn_not_undercounted(corpus):
    missing = run(corpus, [])
    partial = run(corpus, [[a()]], with_usage=True, fail_at=1)
    for r in (missing, partial):
        assert all(r['metrics'][key] is None for key in
                   ('input_tokens', 'output_tokens', 'total_tokens', 'cached_input_tokens'))
    assert partial['metrics']['token_reporting_calls']['total_tokens'] == 1
    assert partial['usage_metadata'][0]['usage']['total_token_count'] == 15
    assert partial['metrics']['logical_model_calls'] == 2


def test_cached_metadata_and_no_derived_total():
    from copy import deepcopy
    usage = [dict(model_turn=1, usage=dict(prompt_token_count=100,
        candidates_token_count=10, cached_content_token_count=80))]
    before = deepcopy(usage)
    m = app.summarize_tokens(usage, 1)
    assert m['input_tokens'] == 100 and m['cached_input_tokens'] == 80
    assert m['output_tokens'] == 10 and m['total_tokens'] is None
    assert usage == before
    usage[0]['usage']['cached_content_token_count'] = 0
    assert app.summarize_tokens(usage, 1)['cached_input_tokens'] == 0
    assert app.summarize_tokens(usage * 2, 1)['input_tokens'] is None


def test_explicit_provider_label(corpus):
    r, = asyncio.run(app.observe_requests(Scripted(), [('request', app.RequestConstraints())],
                                         corpus=corpus, provider_identifier='synthetic-test-provider'))
    assert r['provider_identifier'] == 'synthetic-test-provider'
    assert r['metrics']['provider_http_requests'] is None


def test_optional_agent_factory_preserves_governance(corpus):
    factories = []

    def factory(model, *, corpus):
        factories.append(model)
        return app.baseline.create_agent(model, corpus=corpus)

    model = Scripted(steps=[[b()], [b()]])
    r, = asyncio.run(app.observe_requests(model, [('request', app.RequestConstraints((B,)))],
                                         corpus=corpus, agent_factory=factory))
    assert factories == [model]
    assert r['metrics']['executed'] == 1
    assert r['metrics']['rejected'] == 1
    assert reasons(r) == [None, 'duplicate_successful_call']
    assert all(c['event_equals_adapter_return'] for c in r['payload_checks'])
