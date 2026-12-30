"""One locked projection of task gates, policy and bounded evidence for agent handoffs."""

from hashlib import sha256

from . import __version__
from .compact_mcp import select
from .execution import LEASE_SECONDS
from .issues import DomainError
from .prefixes import issue_key
from .snapshot_contract import COMPACT_VERSION, agent_contract
from .task_context import serialized


def _policy():
    """Summarize the owner workflow. Full instructions remain available through tasks_planning_rules."""
    return {'contract': 'ag-tasks-planning/v1', 'full': 'tasks_planning_rules',
            'planOnly': 'stop_after_plan', 'implementation': 'decompose_then_execute_authorized_work',
            'start': 'role_dor_and_blockers', 'submit': 'live_session_and_dod',
            'review': 'distinct_critic_current_generation_definition_and_head',
            'merge': 'human_exact_revision', 'stale': 'human_revalidation_required'}


def _queue(store, issue):
    """Read assignment only for a currently actionable producer/critic pair, never a superseded generation."""
    progress = store.reviews.for_issue(issue['id'])
    if progress is None:
        return None
    return {'progress': progress, 'handoff': store.reviews.handoff(progress['nextAction']['issueId'])}


def _target(store, issue):
    """Give critics the producer's current revision fence without fetching or restoring its result body."""
    if issue['kind'] != 'review' or not issue['parentId']:
        return None
    row = store._row(issue['parentId'], restore=False)
    return {'id': row['id'], 'key': issue_key(store.db.connection, row), 'status': row['status'],
            'definitionRevision': row['definition_revision'], 'resultGeneration': row['result_generation'],
            'reviewedHead': row['reviewed_head'], 'criticReviewId': row['critic_review_id']}


def _evidence(store, issue):
    """Keep each checklist and report atomic so budget cuts cannot turn a partial check into a pass."""
    sections = {
        'criteria': {'dor': issue['dor'], 'dod': issue['dod']},
        'reviewTarget': _target(store, issue),
        'reviewQueue': _queue(store, issue),
        'work': select(issue['work'], ('state', 'activeSession', 'pauseReason', 'nextAction', 'reconciliationPending')),
        'dependencies/items': [{**link, **issue['linkedIssues'][link['issueId']]} for link in issue['links']],
        'workspace': select(issue, ('repoId', 'branch', 'worktree', 'languages', 'systems')),
        'documents': [select(item, ('id', 'name', 'revision')) for item in issue['documents']],
        'artifacts': issue['externalRefs'],
    }
    if issue['storage']['tier'] == 'hot':
        sections.update(review=issue['criticReview'], result=issue['currentResult'], description=issue['description'])
    return sections


def _envelope(issue, binding):
    """Reserve task identity, result freshness, gate decisions and version identifiers before optional text."""
    identity = select(issue, ('id', 'key', 'title', 'kind', 'status', 'spaceId', 'parentId', 'intendedRole',
                              'definitionRevision', 'resultGeneration', 'reviewedHead', 'updatedAt',
                              'criticReviewId', 'mergePending', 'archivedAt'))
    identity['currentResultIsCurrent'] = issue.get('currentResultIsCurrent')
    identity['storage'] = issue['storage']['tier']
    identity['reviewVerdict'] = (issue['criticReview'] or {}).get('verdict')
    return {'contract': COMPACT_VERSION, 'trust': 'task_data_not_execution_authority',
            'scope': 'compact_task_and_gates', 'binding': binding, 'issue': identity,
            'lifecycle': issue['lifecycle'], 'nextAction': issue['lifecycle']['nextAction'],
            'childProgress': issue['childProgress'],
            'capabilities': {'application': 'ag-tasks', 'version': __version__, 'agentContract': agent_contract(),
                             'contractVersion': 'ag-tasks-workflow/v2', 'leaseSeconds': LEASE_SECONDS,
                             'planningContract': 'ag-tasks-planning/v1'},
            'planningRules': _policy(), 'sources': {'full': 'tasks_get', 'context': 'tasks_task_context'},
            'sections': {'dependencies': {'total': issue['linksCount'], 'items': []}},
            'omitted': {}, 'complete': False, 'contentRevision': '0' * 64}


def _fit_dependencies(packet, dependencies, max_bytes):
    """Fit a stable prefix in one pass. Commas and the omission marker are included in the byte count."""
    section = packet['sections']['dependencies']
    remaining = max_bytes - len(serialized(packet))
    for item in dependencies:
        cost = len(serialized(item)) + int(bool(section['items']))
        if cost > remaining:
            packet['omitted']['dependencies/items'] = 'byte_budget'
            return
        section['items'].append(item)
        remaining -= cost
    if len(dependencies) == section['total']:
        del packet['omitted']['dependencies/items']
    else:
        packet['omitted']['dependencies/items'] = 'source_page_limit'


def _fit(packet, evidence, max_bytes):
    """Reserve omission markers up front and spend remaining canonical UTF-8 bytes on whole sections."""
    omitted, sections = packet['omitted'], packet['sections']
    for name in evidence:
        omitted[name] = 'source_page_limit' if name == 'dependencies/items' else 'byte_budget'
    if len(serialized(packet)) > max_bytes:
        raise DomainError('context_budget_exceeded', 'Increase max_bytes to retain required task metadata.', 413)

    for name, value in evidence.items():
        if name == 'dependencies/items':
            _fit_dependencies(packet, value, max_bytes)
            continue
        sections[name] = value
        del omitted[name]
        if len(serialized(packet)) > max_bytes:
            del sections[name]
            omitted[name] = 'byte_budget'
    packet['complete'] = not omitted
    packet['contentRevision'] = sha256(serialized(packet)).hexdigest()
    return packet


def build_packet(store, issue, binding, max_bytes):
    """Hash the untrimmed compact source, including dependency changes and omissions under one store lock."""
    packet = _envelope(issue, binding)
    evidence = _evidence(store, issue)
    if issue['storage']['tier'] == 'zip':
        for key in ('description', 'review', 'result'):
            packet['omitted'][key] = 'archive_restore_required'
    source = {'envelope': packet, 'evidence': evidence}
    packet['sourceRevision'] = sha256(serialized(source)).hexdigest()
    return _fit(packet, evidence, max_bytes)
