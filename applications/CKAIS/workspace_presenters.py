"""Explicit browser projections; canonical evidence remains unchanged internally."""
from copy import deepcopy


def project(result, catalogue, principal):
    sources = {d['source_id']: d for d in catalogue}
    evidence = []
    for batch in result['evidence_results']:
        for item in batch['payload']['evidence']:
            citation = item['citation']
            evidence.append(dict(excerpt=item['content'], citation=deepcopy(citation),
                                 source=deepcopy(sources[citation['source_id']])))
    listings = []
    seen = set()
    for batch in result['source_context_results']:
        if batch['payload']['operation'] != 'catalogue':
            continue
        for source in batch['payload']['source_matches']:
            if source['source_id'] not in seen:
                listings.append(deepcopy(source))
                seen.add(source['source_id'])
    output = dict(answer=result['answer'], evidence=evidence, sources=listings)
    if principal.support:
        # Operational exception text and raw runtime objects are never serialized.
        record = result['diagnostics']
        fields = ('metrics', 'constraints', 'guard_decisions', 'budget_events',
                  'payload_checks', 'evidence_results', 'source_context_results',
                  'presentation', 'canonical_references', 'trace', 'adapter_returns', 'model_presentation',
                  'usage_metadata', 'model_identifier', 'provider_identifier')
        diagnostics = {key: deepcopy(record[key]) for key in fields if key in record}
        diagnostics['infrastructure_errors'] = [dict(code=e.get('code'), type=e.get('type', 'ProviderError'))
                                               for e in record['infrastructure_errors']]
        diagnostics['tool_errors'] = deepcopy(record['tool_errors'])
        output['diagnostics'] = diagnostics
        output['evidence_results'] = deepcopy(result['evidence_results'])
        output['source_context_results'] = deepcopy(result['source_context_results'])
    return output
