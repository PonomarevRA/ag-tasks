"""Opt-in MCP projections over the same authoritative issue reads and writes."""

from .task_context import serialized


def select(value, fields):
    """Copy only public fields that exist on the connected service version."""
    return {name: value[name] for name in fields if name in value}


def handoff(issue, max_bytes):
    """Fit whole sections into canonical UTF-8 JSON. Never cut a criterion in half."""
    if 'error' in issue:
        return issue
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 32768:
        return {'error': {'code': 'invalid_context_budget', 'message': 'Use 1024..32768 bytes.'}}
    packet = select(issue, ('id', 'key', 'status', 'title', 'intendedRole', 'parentId', 'kind',
                            'definitionRevision', 'resultGeneration', 'reviewedHead', 'updatedAt'))
    packet.update(contract='ag-tasks-handoff/v1', trust='data_only', full='tasks_get', omitted=[])
    criteria = {}
    for name in ('dor', 'dod'):
        criteria[name] = [select(item, ('id', 'text', 'passed')) for item in issue.get(name, [])]
    result = issue.get('currentResult') or {}
    sections = {
        'criteria': criteria,
        'description': issue.get('description'),
        'dependencies': issue.get('links'),
        'workspace': select(issue, ('repoId', 'worktree', 'branch', 'languages', 'systems')),
        'documents': [select(doc, ('id', 'name', 'revision')) for doc in issue.get('documents', [])],
        'artifacts': issue.get('externalRefs'),
        'result': select(result, ('generation', 'definitionRevision', 'artifacts', 'limitations'))
                  if issue.get('currentResultIsCurrent') else None,
    }
    # Reserve all omission markers first so adding a section cannot invalidate earlier choices.
    packet['omitted'] = [name for name, value in sections.items() if value]
    if issue.get('storage', {}).get('tier') == 'zip':
        # A compressed body is unknown, not an empty description or an absent result.
        packet['omitted'].extend(['description', 'result'])
        packet['storage'] = 'zip'
    if issue.get('linksTruncated'):
        packet['omitted'].append('dependencies/page')
    if len(serialized(packet)) > max_bytes:
        return {'error': {'code': 'context_budget_exceeded', 'message': 'Increase max_bytes or use tasks_get.'}}
    for name, value in sections.items():
        if not value:
            continue
        candidate = {**packet, name: value, 'omitted': [key for key in packet['omitted'] if key != name]}
        if len(serialized(candidate)) <= max_bytes:
            packet = candidate
    return packet


def receipt(issue, compact, fields=()):
    """Preserve lifecycle fences and console lease identity without echoing history or result bodies."""
    if not compact or 'error' in issue:
        return issue
    reply = select(issue, ('id', 'key', 'status', 'definitionRevision', 'resultGeneration', 'updatedAt',
                           'criticReviewId', 'currentResultIsCurrent', 'mergePending', 'updateRecommendation'))
    reply['contract'] = 'ag-tasks-receipt/v1'
    if 'work' in issue:
        live = issue['work'].get('activeSession')
        reply['work'] = {'state': issue['work'].get('state'), 'activeSession': None}
        if live:
            reply['work']['activeSession'] = select(live, ('sessionId', 'agentId', 'leaseExpiresAt'))
    if issue.get('currentResult'):
        reply['currentResult'] = select(issue['currentResult'], ('generation', 'definitionRevision', 'reviewedHead'))
    if fields:
        # These are the fields accepted by the server, not a claim that every supplied value differed.
        reply['updatedFields'] = list(fields)
        values = select(issue, fields)
        if len(serialized(values)) <= 2048:
            reply['values'] = values
        else:
            reply['omitted'] = ['values']
    return reply
