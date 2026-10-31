"""Synthetic, offline negative tests for the application authorization boundary."""
from copy import deepcopy
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import joshua_workspace as app
from access_control import Principal, load_access, startup_principal
from test_joshua_workspace import workspace, contextual, offline, Scripted, ContextModel, manifest


def client(ws, profile='public', model=None):
    return TestClient(app.create_app(workspace=ws, model=model,
                     principal=Principal(profile, profile != 'public')))


@pytest.mark.parametrize('profile,visible,support', [
    ('public', False, False), ('joshua_member', True, False),
    ('developer_support', False, True), ('joshua_member_support', True, True)])
def test_profile_matrix(workspace, profile, visible, support):
    with client(workspace, profile, Scripted(queries=['hospice'])) as c:
        assert bool(c.get('/documents').json()['items']) == visible
        result = c.post('/ask', json={'question': 'hospice'}).json()
        assert bool(result['evidence']) == visible
        assert ('diagnostics' in result) == (support and visible)
        assert c.get('/profile').json()['support'] == support


@pytest.mark.parametrize('profile', ['public', 'developer_support'])
def test_pdf_and_selection_existence_hidden(contextual, profile):
    sid = contextual.catalogue[0]['source_id']
    with client(contextual, profile) as c:
        unknown = 'sha256:' + '0' * 64
        for suffix in ('', '?page=999', '?page=0'):
            denied = c.get('/source/' + sid[7:] + suffix)
            absent = c.get('/source/' + unknown[7:] + suffix)
            assert denied.status_code == absent.status_code == 404
            assert denied.content == absent.content
            assert denied.headers['cache-control'] == 'no-store'
        a = c.post('/ask', json={'question': 'x', 'source_ids': [sid]})
        b = c.post('/ask', json={'question': 'x', 'source_ids': [unknown]})
        assert a.status_code == b.status_code == 422
        assert a.content == b.content
        text = c.get('/documents').text
        for doc in contextual.catalogue:
            assert doc['source_id'] not in text
            assert doc['title'] not in text
        assert c.get('/documents').json()['total_items'] == 0
        assert all(not v for v in c.get('/documents').json()['facets'].values())


def test_forged_claims_ignored_or_rejected(workspace):
    with client(workspace) as c:
        headers = {'X-Role': 'joshua_member_support', 'X-User': 'admin',
                   'Authorization': 'Bearer developer_support',
                   'Cookie': 'role=joshua_member; profile=joshua_member_support'}
        assert c.get('/documents?profile=joshua_member&roles=developer_support', headers=headers).json()['items'] == []
        assert c.get('/profile', headers=headers).json()['profile'] == 'public'
        for claim in ('roles', 'profile', 'is_developer', 'principal'):
            assert c.post('/ask', headers=headers, json={'question': 'x', claim: 'joshua_member_support'}).status_code == 422
        assert c.post('/ask?role=joshua_member', headers=headers, json={'question': 'x'}).json()['evidence'] == []


def test_explicit_empty_and_mixed_scope(contextual):
    sid = contextual.catalogue[0]['source_id']
    model = ContextModel(calls=[{'query': 'hospice'}])
    with client(contextual, 'joshua_member', model) as c:
        assert c.post('/ask', json={'question': 'x', 'source_ids': []}).json()['evidence'] == []
        assert c.post('/ask', json={'question': 'x', 'source_ids': [sid, 'sha256:'+'0'*64]}).status_code == 422
        assert model.turn == 0


@pytest.mark.parametrize('operation', ['catalogue', 'search'])
def test_model_cannot_broaden_scope(contextual, operation):
    ids = [d['source_id'] for d in contextual.catalogue]
    contextual.access[ids[0]] = 'public'
    model = ContextModel(calls=[{'operation': operation, 'query': 'hospice', 'source_ids': [ids[1]]}])
    with client(contextual, 'developer_support', model) as c:
        result = c.post('/ask', json={'question': 'x'}).json()
        assert not result['evidence'] and not result['sources']
        assert ids[1] not in json.dumps(result['sources'])
        assert result['diagnostics']['tool_errors'][0]['payload']['error']['message'] == 'Invalid or unavailable document selection'


def test_no_metadata_filters_before_ranking(contextual):
    contextual.metadata = None
    for doc in contextual.catalogue:
        doc.pop('metadata')
    target = contextual.catalogue[1]['source_id']
    contextual.access[target] = 'public'
    model = ContextModel(calls=[{'query': 'hospice', 'top_k': 1}])
    with client(contextual, model=model) as c:
        result = c.post('/ask', json={'question': 'x'}).json()
        assert [x['citation']['source_id'] for x in result['evidence']] == [target]
        assert 'diagnostics' not in result


@pytest.mark.parametrize('profile', ['public', 'joshua_member', 'developer_support', 'joshua_member_support'])
def test_reserved_restricted_denied(workspace, profile):
    sid = workspace.catalogue[0]['source_id']
    workspace.access[sid] = 'restricted'
    with client(workspace, profile) as c:
        assert c.get('/documents').json()['items'] == []
        assert c.get(workspace.catalogue[0]['source_url']).status_code == 404
        assert c.post('/ask', json={'question': 'x', 'source_ids': [sid]}).status_code == 422


def test_injected_evidence_blocked_before_next_model(workspace, monkeypatch):
    injected = deepcopy(workspace.corpus.retrieve('hospice')[0])
    injected['citation']['source_id'] = 'sha256:'+'0'*64
    injected['content'] = 'FORBIDDEN_SENTINEL'
    monkeypatch.setattr(workspace.corpus, 'retrieve', lambda *a, **k: [injected])
    model = Scripted(queries=['hospice'])
    with client(workspace, 'joshua_member_support', model) as c:
        response = c.post('/ask', json={'question': 'x'})
        assert response.status_code == 500
        assert 'FORBIDDEN_SENTINEL' not in response.text
        assert model.turn == 1


def test_final_evidence_check(workspace, monkeypatch):
    original = app.presentation
    def inject(record):
        result = original(record)
        result['evidence_results'][0]['payload']['evidence'][0]['citation']['source_id'] = 'sha256:'+'0'*64
        return result
    monkeypatch.setattr(app, 'presentation', inject)
    with client(workspace, 'joshua_member', Scripted(queries=['hospice'])) as c:
        assert c.post('/ask', json={'question': 'x'}).status_code == 500


def test_normal_projection_and_provider_error(workspace):
    with client(workspace, 'joshua_member', Scripted(queries=['hospice'], fail=True)) as c:
        result = c.post('/ask', json={'question': 'x'}).json()
        assert set(result) == {'answer', 'evidence', 'sources'}
        for forbidden in ('diagnostics', 'metrics', 'token', 'guard_decisions', 'tool_errors', 'model_identifier', 'evidence_results', 'access_classification'):
            assert forbidden not in json.dumps(result)
        assert result['evidence'][0]['citation']['uri'] is None


def test_startup_profiles(monkeypatch):
    assert startup_principal().profile == 'public'
    monkeypatch.setenv('CKAIS_LOCAL_PROFILE', 'joshua_member')
    with pytest.raises(ValueError):
        startup_principal()
    monkeypatch.setenv('CKAIS_LOCAL_SIMULATION', '1')
    assert startup_principal().grants == {'public', 'joshua_members'}
    monkeypatch.setenv('CKAIS_LOCAL_PROFILE', 'forged')
    with pytest.raises(ValueError):
        startup_principal()


@pytest.mark.parametrize('kind', ['missing', 'malformed', 'unknown', 'duplicate', 'uncovered', 'extra', 'duplicate_key'])
def test_manifest_fail_closed(workspace, tmp_path, kind):
    path = tmp_path/'access.json'
    sid = workspace.catalogue[0]['source_id']
    data = {'version': '1.0', 'sources': [{'source_id': sid, 'classification': 'public'}]}
    if kind == 'malformed':
        path.write_text('{')
    elif kind == 'duplicate_key':
        path.write_text('{"version":"1.0","version":"1.0","sources":[]}')
    elif kind != 'missing':
        if kind == 'unknown': data['sources'][0]['classification'] = 'members'
        if kind == 'duplicate': data['sources'] *= 2
        if kind == 'uncovered': data['sources'] = []
        if kind == 'extra': data['sources'].append({'source_id': 'sha256:'+'0'*64, 'classification': 'public'})
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='Invalid source access configuration'):
        load_access(path, workspace.catalogue)


def test_pagination_and_authorized_totals(workspace, tmp_path):
    from test_joshua_workspace import importlib
    # Reuse the synthetic PDF writer loaded by the workspace fixture.
    spec = importlib.util.spec_from_file_location('pagination_pdf', Path(__file__).resolve().parents[3]/'capabilities/document-retrieval/tests/pdf_fixtures.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    paths = [module.make_pdf(tmp_path/f'{i}.pdf', [f'page {i}']) for i in range(7)]
    manifest(paths)
    ws = app.Workspace(paths)
    ws.access[ws.catalogue[-1]['source_id']] = 'restricted'
    with client(ws, 'joshua_member') as c:
        first = c.get('/documents').json()
        second = c.get('/documents?page=2').json()
        assert first['page_size'] == 3 and first['total_items'] == 6 and first['total_pages'] == 2
        assert len(first['items']) == len(second['items']) == 3
        assert not {x['source_id'] for x in first['items']} & {x['source_id'] for x in second['items']}
        assert c.get('/documents?page=3').json()['items'] == []
        assert c.get('/documents?page=0').status_code == 422
        assert c.get('/documents?year=2026').json()['total_items'] == 0


def test_model_context_contains_only_authorized_scope(contextual):
    from pydantic import PrivateAttr
    class Capturing(ContextModel):
        _requests: list = PrivateAttr(default_factory=list)

        async def generate_content_async(self, llm_request, stream=False):
            self._requests.append(llm_request.model_dump_json())
            async for response in super().generate_content_async(llm_request, stream=stream):
                yield response

    allowed, denied = [d['source_id'] for d in contextual.catalogue]
    contextual.access[allowed] = 'public'
    model = Capturing(calls=[{'operation': 'catalogue'}, {'query': 'hospice'}])
    with client(contextual, model=model) as c:
        result = c.post('/ask', json={'question': 'hospice'}).json()
        assert result['evidence']
        serialized = json.dumps(model._requests)
        assert allowed in serialized
        assert denied not in serialized
        assert 'two.pdf' not in serialized
        assert denied not in json.dumps(result)
        assert str(next(iter(contextual.sources.values()))['path']) not in json.dumps(result)


def test_explicit_selection_limits_model_context(contextual):
    target = contextual.catalogue[1]['source_id']
    agent = app.context_factory(contextual, [target])(Scripted(), corpus=contextual.corpus)
    assert target in agent.instruction
    assert contextual.catalogue[0]['source_id'] not in agent.instruction


def test_support_projection_no_provider_exception_text(workspace):
    with client(workspace, 'joshua_member_support', Scripted(queries=['hospice'], fail=True)) as c:
        result = c.post('/ask', json={'question': 'x'}).json()
        assert result['diagnostics']['infrastructure_errors'] == [{'code': 429, 'type': 'APIError'}]
        assert 'usage_metadata' in result['diagnostics']
        assert 'model_identifier' in result['diagnostics']
        assert 'message' not in result['diagnostics']['infrastructure_errors'][0]


def test_distinct_apps_do_not_share_identity(workspace):
    with client(workspace, 'joshua_member') as member, client(workspace) as visitor:
        assert member.get('/documents').json()['total_items'] == 1
        assert visitor.get('/documents').json()['total_items'] == 0
