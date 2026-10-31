"""Application-local policy. No browser claim is an identity authority."""
from dataclasses import dataclass
import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from typing import Literal


@dataclass(frozen=True)
class Principal:
    profile: str
    simulation: bool = False

    def __post_init__(self):
        if self.profile not in ('public', 'joshua_member', 'developer_support', 'joshua_member_support'):
            raise ValueError('Unknown local profile')
        if self.profile != 'public' and not self.simulation:
            raise ValueError('Privileged profiles require explicit local simulation mode')

    @property
    def roles(self):
        roles = {'public'}
        if self.profile in ('joshua_member', 'joshua_member_support'):
            roles.add('joshua_member')
        if self.profile in ('developer_support', 'joshua_member_support'):
            roles.add('developer_support')
        return frozenset(roles)

    @property
    def support(self):
        return 'developer_support' in self.roles

    @property
    def grants(self):
        return {'public', 'joshua_members'} if 'joshua_member' in self.roles else {'public'}


def startup_principal():
    return Principal(os.environ.get('CKAIS_LOCAL_PROFILE', 'public'),
                     os.environ.get('CKAIS_LOCAL_SIMULATION', '') == '1')


class Entry(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    source_id: str
    classification: Literal['public', 'joshua_members', 'restricted']


class Manifest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    version: Literal['1.0']
    sources: list[Entry]


def load_access(path, catalogue):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate access configuration key')
            result[key] = value
        return result
    try:
        parsed = Manifest.model_validate(json.loads(Path(path).read_text(), object_pairs_hook=unique))
        entries = {e.source_id: e.classification for e in parsed.sources}
        if len(entries) != len(parsed.sources) or set(entries) != {d['source_id'] for d in catalogue}:
            raise ValueError('Access manifest must cover configured sources exactly once')
        return entries
    except (OSError, ValueError) as exc:
        raise ValueError('Invalid source access configuration') from exc


def allowed_ids(workspace, principal):
    return {sid for sid, label in workspace.access.items() if label in principal.grants}


class EvidenceAccessViolation(Exception):
    """Fail the entire request if a lower layer returns out-of-scope content."""


def validate_evidence(items, scope):
    if any(item.get('citation', {}).get('source_id') not in scope for item in items):
        raise EvidenceAccessViolation()
