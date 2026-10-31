"""Synthetic source assertions only; no real Joshua content or model calls."""
from copy import deepcopy
import json

import pytest

from source_metadata import MetadataConfigurationError, load_metadata, select_sources


IDS = ['sha256:' + letter * 64 for letter in 'ab']


def support(basis='document', pages=None):
    return dict(basis=basis, pages=[1] if pages is None else pages,
                review_status={'document': 'document_supported', 'human_curated': 'curated',
                               'configuration': 'curated', 'unknown': 'unconfirmed'}[basis])


def fact(value, basis='document'):
    return dict(value=value, support=support(basis, [] if basis != 'document' else [1]))


def source(source_id, *, role='mentioned_person', year='2026-01-05'):
    return dict(source_id=source_id, display_title=fact('Synthetic title'),
        collection=fact('Joshua', 'configuration'),
        event=dict(label=fact('Synthetic event'), date=fact(year, 'unknown' if year is None else 'document')),
        people=[dict(label='Synthetic person', role=role, support=support(),
                     aliases=['Person A', 'Person Alias'], alias_support=support('human_curated', []))],
        topics=[dict(label='Synthetic topic', aliases=['Topic A'], support=support('human_curated'))])


def catalogue_file(tmp_path, sources):
    path = tmp_path / 'metadata.json'
    path.write_text(json.dumps(dict(version='1.0', sources=sources)), encoding='utf-8')
    return path


def documents():
    return [dict(source_id=key, pages=2, title='synthetic.pdf') for key in IDS]


def enriched(tmp_path):
    docs = documents()
    parsed = load_metadata(catalogue_file(tmp_path, [source(IDS[0]),
        source(IDS[1], role='credited_presenter', year=None)]), docs)
    return [dict(d, metadata=parsed[d['source_id']]) for d in docs]


def test_absent_catalogue(tmp_path):
    assert load_metadata(tmp_path / 'absent.json', documents()) is None


def test_aliases_preserve_candidates_and_roles(tmp_path):
    docs = enriched(tmp_path)
    assert len(select_sources(docs, person='  PERSON   alias  ')) == 2
    assert [d['source_id'] for d in select_sources(docs, person='Person A', role='credited_presenter')] == [IDS[1]]
    assert docs[0]['metadata']['people'][0]['role'] == 'mentioned_person'
    assert docs[1]['metadata']['event']['date']['value'] is None
    assert len(select_sources(docs, person='Person')) == 0  # no fuzzy identity inference


def test_filters_unknowns_and_empty_scope(tmp_path):
    docs = enriched(tmp_path)
    assert [d['source_id'] for d in select_sources(docs, year=2026, topic='Topic A', collection='joshua')] == [IDS[0]]
    assert select_sources(docs, year=2025) == []
    assert select_sources(docs, event='unrecorded') == []
    assert select_sources(docs, scope=[]) == []
    assert select_sources(docs, source_ids=[]) == []
    assert select_sources(documents(), person='Person A') == []


@pytest.mark.parametrize('filters', [dict(scope=['sha256:'+'c'*64]),
    dict(source_ids=['sha256:'+'c'*64]), dict(scope=[IDS[0]], source_ids=[IDS[1]]),
    dict(role='speaker'), dict(year=True), dict(year=10000)])
def test_invalid_filter_or_scope_rejected(tmp_path, filters):
    with pytest.raises(ValueError):
        select_sources(enriched(tmp_path), **filters)


@pytest.mark.parametrize('change', ['duplicate', 'missing', 'unknown', 'page', 'date', 'extra',
                                     'status', 'null', 'bad_role', 'boolean_page'])
def test_invalid_catalogue_is_configuration_error(tmp_path, change):
    sources = [source(IDS[0]), source(IDS[1])]
    if change == 'duplicate': sources[1] = deepcopy(sources[0])
    elif change == 'missing': sources.pop()
    elif change == 'unknown': sources[1]['source_id'] = 'sha256:'+'c'*64
    elif change == 'page': sources[0]['people'][0]['support']['pages'] = [3]
    elif change == 'date': sources[0]['event']['date']['value'] = '2026-02-30'
    elif change == 'extra': sources[0]['automatic_author'] = 'inferred'
    elif change == 'status': sources[0]['display_title']['support']['review_status'] = 'curated'
    elif change == 'null': sources[0]['display_title']['value'] = None
    elif change == 'bad_role': sources[0]['people'][0]['role'] = 'inferred_speaker'
    elif change == 'boolean_page': sources[0]['people'][0]['support']['pages'] = [True]
    with pytest.raises(MetadataConfigurationError):
        load_metadata(catalogue_file(tmp_path, sources), documents())


@pytest.mark.parametrize('text', ['{', '{"version":"1.0","version":"1.0","sources":[]}'])
def test_malformed_json(tmp_path, text):
    path = tmp_path / 'metadata.json'
    path.write_text(text)
    with pytest.raises(MetadataConfigurationError):
        load_metadata(path, documents())


def test_filtering_does_not_mutate_metadata(tmp_path):
    docs = enriched(tmp_path)
    original = deepcopy(docs)
    selected = select_sources(docs)
    selected[0]['metadata']['people'][0]['role'] = 'credited_presenter'
    assert docs == original


@pytest.mark.parametrize('field', ['unknown_role_support', 'unknown_alias_support', 'empty_alias', 'unknown_topic_support'])
def test_unsupported_labels_and_roles_are_configuration_errors(tmp_path, field):
    sources = [source(IDS[0]), source(IDS[1])]
    person = sources[0]['people'][0]
    if field == 'unknown_role_support': person['support'] = support('unknown', [])
    elif field == 'unknown_alias_support': person['alias_support'] = support('unknown', [])
    elif field == 'empty_alias': person['aliases'] = [' ']
    else: sources[0]['topics'][0]['support'] = support('unknown', [])
    with pytest.raises(MetadataConfigurationError):
        load_metadata(catalogue_file(tmp_path, sources), documents())
