"""Offline workspace tests: synthetic PDFs and real ADK with scripted decisions."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import socket
import hashlib
import json
from access_control import Principal

from fastapi.testclient import TestClient
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types
from google.genai.errors import APIError
import pytest

import joshua_workspace as app


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Network forbidden')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    for key in ('GOOGLE_API_KEY', 'GEMINI_API_KEY', 'CAIF_ADK_MODEL', 'CKAIS_LOCAL_PROFILE', 'CKAIS_LOCAL_SIMULATION'):
        monkeypatch.delenv(key, raising=False)


def manifest(paths):
    target = paths[0].parent / 'source-access.json'
    target.write_text(json.dumps({'version': '1.0', 'sources': [
        {'source_id': 'sha256:' + hashlib.sha256(p.read_bytes()).hexdigest(),
         'classification': 'joshua_members'} for p in paths]}))


def support_app(**kwargs):
    return app.create_app(principal=Principal('joshua_member_support', True), **kwargs)


@pytest.fixture
def workspace(tmp_path):
    path = Path(__file__).resolve().parents[3] / 'capabilities/document-retrieval/tests/pdf_fixtures.py'
    spec = importlib.util.spec_from_file_location('workspace_pdf', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pdf = module.make_pdf(tmp_path / 'synthetic.pdf', ['hospice synthetic evidence', ''])
    manifest([pdf])
    return app.Workspace([pdf])


class Scripted(BaseLlm):
    model: str = 'offline'
    queries: list[str] = []
    turn: int = 0
    fail: bool = False

    async def generate_content_async(self, llm_request, stream=False):
        index = self.turn
        self.turn += 1
        if self.fail and index:
            raise APIError(429, {'error': {'code': 429, 'message': 'synthetic'}})
        if index < len(self.queries):
            parts = [types.Part(function_call=types.FunctionCall(
                name=app.governed.B, args={'query': self.queries[index]}))]
        else:
            parts = [types.Part(text='Unsupported presentation claims there is no evidence.')]
        yield LlmResponse(content=types.Content(role='model', parts=parts),
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10, candidates_token_count=2, total_token_count=12))


def ask(workspace, queries, **kwargs):
    with TestClient(support_app(workspace=workspace, model=Scripted(queries=queries, **kwargs))) as client:
        response = client.post('/ask', json={'question': 'What do the documents say?'})
        assert response.status_code == 200
        return response.json()


def test_governed_retrieval_and_diagnostics(workspace):
    r = ask(workspace, ['hospice'])
    assert r['answer']['generated']
    assert r['evidence_results'][0]['payload']['evidence'] == workspace.corpus.retrieve('hospice')
    d = r['diagnostics']
    assert d['metrics']['logical_model_calls'] == 2
    assert d['metrics']['executed'] == 1
    assert d['metrics']['total_tokens'] == 24
    assert d['metrics']['elapsed_seconds'] >= 0
    assert d['metrics']['cached_input_tokens'] is None
    assert all(c['event_equals_adapter_return'] for c in d['payload_checks'])
    assert d['constraints']['permitted_operations'] == [app.governed.B]


def test_empty_suppresses_prose(workspace):
    r = ask(workspace, ['unfindable'])
    assert r['answer']['text'] == 'No matching evidence was found in the searchable corpus.'
    assert not r['answer']['generated']
    assert r['evidence_results'][0]['payload']['evidence'] == []
    assert r['diagnostics']['model_presentation']


def test_all_batches_preserved_and_citations_unchanged(workspace):
    r = ask(workspace, ['hospice', 'unfindable'])
    first, second = r['evidence_results']
    assert second['payload']['evidence'] == []
    evidence = first['payload']['evidence'][0]
    assert evidence['citation']['uri'] is None
    assert evidence['citation']['location'] == 'PDF page 1'
    assert evidence['citation']['title'] == 'synthetic.pdf'
    assert r['answer']['status'] == 'candidates_found'
    before = deepcopy(r['diagnostics'])
    app.presentation(r['diagnostics'])
    assert before == r['diagnostics']


def test_no_invocation_distinct(workspace):
    r = ask(workspace, [])
    assert r['evidence_results'] == []
    assert r['answer']['status'] == 'search_not_completed'
    assert not r['answer']['generated']


def test_duplicate_rejected(workspace):
    r = ask(workspace, ['hospice', 'hospice'])
    assert r['diagnostics']['metrics']['rejected'] == 1
    assert len(r['evidence_results']) == 1
    assert r['diagnostics']['guard_decisions'][-1]['reason'] == 'duplicate_successful_call'


def test_provider_failure_preserves_evidence(workspace):
    r = ask(workspace, ['hospice'], fail=True)
    assert r['evidence_results'][0]['payload']['evidence']
    assert r['diagnostics']['infrastructure_errors'][0]['code'] == 429
    assert not r['answer']['generated']


def test_browse_and_source(workspace):
    with TestClient(support_app(workspace=workspace)) as c:
        docs = c.get('/documents').json()['items']
        assert len(docs) == 1
        doc = docs[0]
        assert (doc['pages'], doc['searchable_pages'], doc['excluded_pages']) == (2, 1, 1)
        assert 'path' not in doc and 'author' not in doc
        source = c.get(doc['source_url'] + '?page=2')
        assert source.status_code == 200
        assert source.content == next(iter(workspace.sources.values()))['path'].read_bytes()
        assert source.headers['content-type'] == 'application/pdf'
        assert source.headers['cache-control'] == 'no-store'
        assert c.get(doc['source_url'] + '?page=3').status_code == 400
        assert c.get(doc['source_url'] + '?page=0').status_code == 400
        assert c.get('/source/' + '0' * 64).status_code == 404
        assert c.get('/source/%2Fetc%2Fpasswd').status_code == 404
        assert c.get('/source/..%2F..%2Fetc%2Fpasswd').status_code == 404
        page = c.get('/').text
        for title in ('AI-generated Answer', 'Supporting evidence', 'Developer diagnostics'):
            assert title in page
        assert 'innerHTML' not in page


def test_changed_source_rejected(workspace):
    source = next(iter(workspace.sources.values()))
    source['path'].write_bytes(b'changed')
    with TestClient(support_app(workspace=workspace)) as c:
        assert c.get(workspace.catalogue[0]['source_url']).status_code == 409


def test_config_and_request_validation(workspace):
    with TestClient(support_app(workspace=workspace)) as c:
        assert c.post('/ask', json={'question': 'hello'}).status_code == 503
        assert c.post('/ask', json={'question': ' '}).status_code == 422
        assert c.post('/ask', json={'question': 'x' * 4001}).status_code == 422
        assert c.post('/ask', json={'question': 'hello'}, headers={'origin': 'https://elsewhere.example'}).status_code == 403


def test_only_retrieval_tool(workspace):
    agent = app.create_agent(Scripted(), corpus=workspace.corpus)
    assert [t.name for t in agent.tools] == [app.governed.B]


@pytest.fixture
def contextual(tmp_path):
    from test_source_metadata import source, catalogue_file
    path = Path(__file__).resolve().parents[3] / 'capabilities/document-retrieval/tests/pdf_fixtures.py'
    spec = importlib.util.spec_from_file_location('context_pdf', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Global top_k=1 ranks the first source, but selecting the second must still find it.
    paths = [module.make_pdf(tmp_path / 'one.pdf', ['hospice hospice hospice']),
             module.make_pdf(tmp_path / 'two.pdf', ['hospice', 'other synthetic'])]
    manifest(paths)
    ws = app.Workspace(paths)
    ids = [d['source_id'] for d in ws.catalogue]
    metadata = catalogue_file(tmp_path, [source(ids[0], role='credited_presenter'), source(ids[1], year=None)])
    return app.Workspace(paths, metadata_path=metadata)


class ContextModel(BaseLlm):
    model: str = 'scripted-source-context'
    calls: list[dict] = []
    turn: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        index = self.turn
        self.turn += 1
        parts = [types.Part(function_call=types.FunctionCall(name=app.governed.B, args=self.calls[index]))] if index < len(self.calls) else [types.Part(text='Invented attribution must never become metadata or evidence.')]
        yield LlmResponse(content=types.Content(role='model', parts=parts))


def context_ask(ws, calls, scope=None):
    with TestClient(support_app(workspace=ws, model=ContextModel(calls=calls))) as c:
        result = c.post('/ask', json=dict(question='Synthetic question', source_ids=scope))
        assert result.status_code == 200
        return result.json()


def test_source_selection_before_top_k(contextual):
    ws = contextual
    target = ws.catalogue[1]['source_id']
    assert ws.corpus.retrieve('hospice', top_k=1)[0]['citation']['source_id'] != target
    r = context_ask(ws, [dict(query='hospice', source_ids=[target], top_k=1)])
    item = r['evidence_results'][0]['payload']['evidence'][0]
    expected = next(item for item in ws.corpus.retrieve('hospice') if item['citation']['source_id'] == target)
    assert item == expected
    assert item['citation']['uri'] is None
    assert item['citation']['title'] == 'two.pdf'
    assert r['diagnostics']['metrics']['executed'] == 1
    assert all(p['event_equals_adapter_return'] for p in r['diagnostics']['payload_checks'])


def test_catalogue_only_is_not_empty_search(contextual):
    r = context_ask(contextual, [dict(operation='catalogue', year=2026)])
    assert r['evidence_results'] == []
    assert r['diagnostics']['evidence_results'] == []
    assert r['diagnostics']['presentation']['retrieval_results'] == []
    assert r['answer']['status'] == 'metadata_catalogue'
    assert not r['answer']['generated']
    context = r['source_context_results'][0]['payload']
    assert context['page_retrieval_performed'] is False
    assert len(context['source_matches']) == 1
    assert contextual.catalogue[1]['metadata']['event']['date']['value'] is None


def test_no_source_match_does_not_execute_retrieval(contextual, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Must not retrieve after a failed source selection')
    monkeypatch.setattr(contextual.corpus, 'retrieve', forbidden)
    r = context_ask(contextual, [dict(query='hospice', person='unrecorded')])
    assert r['answer']['status'] == 'no_metadata_source_match'
    assert not r['evidence_results']
    assert r['source_context_results'][0]['payload']['selected_source_ids'] == []


def test_empty_page_search_distinct(contextual):
    r = context_ask(contextual, [dict(query='unfindable', topic='Topic A')])
    assert r['answer']['status'] == 'no_matches'
    assert r['evidence_results'][0]['payload']['evidence'] == []
    assert r['source_context_results'][0]['payload']['page_retrieval_performed'] is True


def test_scope_violation_not_broadened(contextual):
    ids = [d['source_id'] for d in contextual.catalogue]
    r = context_ask(contextual, [dict(query='hospice', source_ids=[ids[1]])], scope=[ids[0]])
    assert r['evidence_results'] == []
    assert r['diagnostics']['tool_errors'][0]['payload']['error']['type'] == 'InvalidSourceSelection'
    assert r['diagnostics']['canonical_references'] == []
    # Scope enforcement is inside the application tool; this is not a guard rejection.
    assert r['diagnostics']['metrics']['rejected'] == 0
    assert r['diagnostics']['metrics']['executed'] == 1


def test_omitted_source_ids_respect_user_scope(contextual):
    target = contextual.catalogue[1]['source_id']
    r = context_ask(contextual, [dict(query='hospice')], scope=[target])
    assert {i['citation']['source_id'] for i in r['evidence_results'][0]['payload']['evidence']} == {target}
    r = context_ask(contextual, [dict(query='hospice')], scope=[])
    assert r['answer']['status'] == 'no_metadata_source_match'


def test_alias_lookup_not_presenter_credit(contextual):
    r = context_ask(contextual, [dict(operation='catalogue', person='Person Alias')])
    matches = r['source_context_results'][0]['payload']['source_matches']
    assert len(matches) == 2
    assert {m['metadata']['people'][0]['role'] for m in matches} == {'credited_presenter', 'mentioned_person'}
    r = context_ask(contextual, [dict(operation='catalogue', person='Person Alias', role='mentioned_person')])
    assert len(r['source_context_results'][0]['payload']['source_matches']) == 1
    assert not r['answer']['generated']


def test_context_then_page_search_is_model_selected(contextual):
    r = context_ask(contextual, [dict(operation='catalogue', person='Person Alias'), dict(query='hospice')])
    assert r['diagnostics']['metrics']['logical_model_calls'] == 3
    assert r['diagnostics']['metrics']['executed'] == 2
    assert len(r['evidence_results']) == 1
    assert len(r['source_context_results']) == 2


def test_context_positive_then_empty_preserved(contextual):
    r = context_ask(contextual, [dict(query='hospice'), dict(query='unfindable')])
    assert r['answer']['status'] == 'candidates_found'
    assert r['evidence_results'][0]['payload']['evidence']
    assert r['evidence_results'][1]['payload']['evidence'] == []


def test_context_guard_and_budget_diagnostics(contextual):
    r = context_ask(contextual, [dict(operation='catalogue')] * 6)
    d = r['diagnostics']
    assert d['metrics']['executed'] == 1
    assert d['metrics']['rejected'] == 4
    assert d['budget_events']
    assert not d['evidence_results']
    assert len(d['source_context_results']) == 1
    assert d['tool_errors'] == []


def test_browse_filters_and_scope_validation(contextual):
    with TestClient(support_app(workspace=contextual, model=ContextModel())) as c:
        assert len(c.get('/documents?year=2026').json()['items']) == 1
        assert len(c.get('/documents?role=mentioned_person').json()['items']) == 1
        assert c.get('/documents?role=guessed').status_code == 422
        assert c.get('/documents?year=2025').json()['items'] == []
        r = c.post('/ask', json=dict(question='test', source_ids=['sha256:'+'0'*64]))
        assert r.status_code == 422
        assert 'Source Context' in c.get('/').text


def test_absent_metadata_keeps_demo1(workspace):
    assert workspace.metadata is None
    agent = app.context_factory(workspace, None)(Scripted(), corpus=workspace.corpus)
    assert app.INSTRUCTION in agent.instruction
    assert ask(workspace, ['hospice'])['evidence']


def test_malformed_metadata_fails_configuration(workspace, tmp_path):
    from source_metadata import MetadataConfigurationError
    path = tmp_path / 'bad.json'
    path.write_text('{')
    with pytest.raises(MetadataConfigurationError):
        app.Workspace([next(iter(workspace.sources.values()))['path']], metadata_path=path)


def test_context_tool_declaration(contextual):
    tool = app.create_context_tool(contextual, None)
    declaration = tool._get_declaration().model_dump()
    assert declaration['name'] == app.governed.B
    assert 'operation' in str(declaration)
    assert 'source_ids' in str(declaration)


def test_context_transport_payloads_remain_unchanged(contextual):
    r = context_ask(contextual, [dict(operation='catalogue'), dict(query='unfindable')])
    d = r['diagnostics']
    returns = {entry['call_id']: entry['payload'] for entry in d['adapter_returns']}
    for entry in d['trace']:
        if entry['kind'] == 'tool_response':
            assert entry['payload'] == returns[entry['call_id']]
    assert d['source_context_results'][0]['payload']['page_retrieval_performed'] is False
    assert d['source_context_results'][1]['payload']['page_retrieval_performed'] is True
    assert len(d['evidence_results']) == 1
    assert d['evidence_results'][0]['payload']['evidence'] == []
