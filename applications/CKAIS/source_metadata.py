"""Demo 2 source catalogue; application-local assertions, never evidence."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MetadataConfigurationError(ValueError):
    """Explicit catalogue/configuration failure, not an empty search."""


class LocalModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Support(LocalModel):
    basis: Literal['document', 'human_curated', 'configuration', 'unknown']
    pages: list[int] = Field(default_factory=list)
    review_status: Literal['document_supported', 'curated', 'unconfirmed']
    note: str = ''

    @model_validator(mode='after')
    def supported(self):
        if any(p < 1 for p in self.pages) or len(self.pages) != len(set(self.pages)):
            raise ValueError('Support pages must be distinct positive integers')
        expected = {'document': 'document_supported', 'human_curated': 'curated',
                    'configuration': 'curated', 'unknown': 'unconfirmed'}
        if self.review_status != expected[self.basis]:
            raise ValueError('Inconsistent support/review status')
        if self.basis == 'document' and not self.pages:
            raise ValueError('Document support requires page locators')
        return self


class Fact(LocalModel):
    value: str | None
    support: Support

    @model_validator(mode='after')
    def known(self):
        if (self.value is None) != (self.support.basis == 'unknown'):
            raise ValueError('Unknown facts must be null, known facts must have values')
        if self.value is not None and not self.value.strip():
            raise ValueError('Empty fact')
        return self


class Event(LocalModel):
    label: Fact
    date: Fact

    @model_validator(mode='after')
    def valid_date(self):
        if self.date.value is not None:
            parsed = date.fromisoformat(self.date.value)
            if parsed.isoformat() != self.date.value:
                raise ValueError('Date must use YYYY-MM-DD')
        return self


class Person(LocalModel):
    label: str = Field(min_length=1)
    role: Literal['credited_presenter', 'mentioned_person', 'credited_author']
    support: Support
    aliases: list[str] = Field(default_factory=list)
    alias_support: Support

    @model_validator(mode='after')
    def reviewed_person(self):
        if self.support.basis not in ('document', 'human_curated'):
            raise ValueError('Person roles need document or human support')
        if self.alias_support.basis != 'human_curated':
            raise ValueError('Lookup aliases need explicit human curation')
        if any(not value.strip() for value in [self.label, *self.aliases]):
            raise ValueError('Empty person label/alias')
        return self


class Topic(LocalModel):
    label: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    support: Support

    @model_validator(mode='after')
    def reviewed_topic(self):
        if self.support.basis != 'human_curated':
            raise ValueError('Topic labels/aliases need explicit human curation')
        if any(not value.strip() for value in [self.label, *self.aliases]):
            raise ValueError('Empty topic label/alias')
        return self


class Source(LocalModel):
    source_id: str = Field(pattern=r'^sha256:[0-9a-f]{64}$')
    display_title: Fact
    collection: Fact
    event: Event
    people: list[Person]
    topics: list[Topic]
    # Deliberately no inferred author/presenter: only explicit credited roles count.


class CatalogueFile(LocalModel):
    version: Literal['1.0']
    sources: list[Source]


def normalize(value):
    """Exact NFC/casefold/whitespace matching, no fuzzy identity inference."""
    return ' '.join(unicodedata.normalize('NFC', value).casefold().split())


def load_metadata(path, documents):
    """Absent file retains Demo 1. A present catalogue must match the full corpus."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        def unique_keys(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate JSON key')
                result[key] = value
            return result
        raw = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_keys)
        parsed = CatalogueFile.model_validate(raw)
        ids = [s.source_id for s in parsed.sources]
        known = {d['source_id']: d['pages'] for d in documents}
        if len(ids) != len(set(ids)) or set(ids) != set(known):
            raise ValueError('Catalogue must identify each configured source exactly once')
        data = parsed.model_dump()
        def check_pages(value, maximum):
            if isinstance(value, dict):
                if 'basis' in value and any(p > maximum for p in value['pages']):
                    raise ValueError('Support page outside document')
                for child in value.values():
                    check_pages(child, maximum)
            elif isinstance(value, list):
                for child in value:
                    check_pages(child, maximum)
        for source in data['sources']:
            check_pages(source, known[source['source_id']])
        return {s['source_id']: s for s in data['sources']}
    except (OSError, ValueError) as exc:
        raise MetadataConfigurationError(f'Invalid source metadata: {exc}') from exc


def select_sources(documents, *, scope=None, source_ids=None, person='', role='',
                   topic='', year=None, collection='', event=''):
    """AND across filters; OR across matching aliases/IDs, preserving ambiguity."""
    known = {d['source_id'] for d in documents}
    allowed = known if scope is None else set(scope)
    if not allowed <= known:
        raise ValueError('Unknown user source scope')
    selected = allowed if source_ids is None else set(source_ids)
    if not selected <= known:
        raise ValueError('Unknown source ID')
    if not selected <= allowed:
        raise ValueError('Requested sources exceed the explicit user scope')
    if role not in ('', 'credited_presenter', 'mentioned_person', 'credited_author'):
        raise ValueError('Unknown person role')
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        raise ValueError('Invalid event year')
    def label_match(text, item):
        return normalize(text) in {normalize(v) for v in [item['label'], *item['aliases']]}
    matches = []
    for doc in documents:
        if doc['source_id'] not in selected:
            continue
        meta = doc.get('metadata')
        if any((person, role, topic, year is not None, collection, event)):
            if meta is None:
                continue
            if (person or role) and not any(
                (not person or label_match(person, p)) and (not role or role == p['role'])
                for p in meta['people']):
                continue
            if topic and not any(label_match(topic, t) for t in meta['topics']):
                continue
            if collection and normalize(collection) != normalize(meta['collection']['value'] or ''):
                continue
            if event and normalize(event) != normalize(meta['event']['label']['value'] or ''):
                continue
            if year is not None and (meta['event']['date']['value'] or '')[:4] != str(year).zfill(4):
                continue
        matches.append(deepcopy(doc))
    return matches
