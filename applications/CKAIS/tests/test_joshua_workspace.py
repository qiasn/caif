"""Offline workspace tests: synthetic PDFs and real ADK with scripted decisions."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import socket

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
    for key in ('GOOGLE_API_KEY', 'GEMINI_API_KEY', 'CAIF_ADK_MODEL'):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def workspace(tmp_path):
    path = Path(__file__).resolve().parents[3] / 'capabilities/document-retrieval/tests/pdf_fixtures.py'
    spec = importlib.util.spec_from_file_location('workspace_pdf', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pdf = module.make_pdf(tmp_path / 'synthetic.pdf', ['hospice synthetic evidence', ''])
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
    with TestClient(app.create_app(workspace=workspace, model=Scripted(queries=queries, **kwargs))) as client:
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
    with TestClient(app.create_app(workspace=workspace)) as c:
        docs = c.get('/documents').json()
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
        for title in ('AI-generated Answer', 'Canonical Evidence', 'P1-C+ Diagnostics'):
            assert title in page
        assert 'innerHTML' not in page


def test_changed_source_rejected(workspace):
    source = next(iter(workspace.sources.values()))
    source['path'].write_bytes(b'changed')
    with TestClient(app.create_app(workspace=workspace)) as c:
        assert c.get(workspace.catalogue[0]['source_url']).status_code == 409


def test_config_and_request_validation(workspace):
    with TestClient(app.create_app(workspace=workspace)) as c:
        assert c.post('/ask', json={'question': 'hello'}).status_code == 503
        assert c.post('/ask', json={'question': ' '}).status_code == 422
        assert c.post('/ask', json={'question': 'x' * 4001}).status_code == 422
        assert c.post('/ask', json={'question': 'hello'}, headers={'origin': 'https://elsewhere.example'}).status_code == 403


def test_only_retrieval_tool(workspace):
    agent = app.create_agent(Scripted(), corpus=workspace.corpus)
    assert [t.name for t in agent.tools] == [app.governed.B]
