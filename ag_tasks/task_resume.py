"""Read-only continuation evidence shared by task detail and agent context."""

from urllib.parse import quote

from .issues import DomainError, external_refs


_LINK_ROLES = {'chat': 'session', 'session': 'session', 'map': 'map', 'atlas': 'map',
               'code-atlas': 'map', 'artifact': 'artifact'}


def _result_card(result, state, *, reviewed_at=None):
    """Expose a short report with the immutable generation that the status describes."""
    summary = result['summary']
    if len(summary) > 400:
        summary = summary[:400] + '…'
    return {'state': state, 'summary': summary, 'generation': result['generation'],
            'definitionRevision': result['definitionRevision'], 'reviewedAt': reviewed_at}


def _links(issue, current, accepted):
    """Keep up to two safe links per role, preferring current then accepted artifacts."""
    groups = {name: [] for name in ('session', 'map', 'artifact')}
    seen = set()
    sources = ((current.get('artifacts', ()), 'artifact'), (accepted.get('artifacts', ()), 'artifact'),
               (issue['externalRefs'], None))
    for references, default_role in sources:
        for source in references:
            try:
                reference = external_refs([source])[0]
            except DomainError:
                continue  # Legacy records can predate URL admission checks.
            role = _LINK_ROLES.get(reference['kind'].lower(), default_role)
            if role is None or len(groups[role]) == 2 or (role, reference['url']) in seen:
                continue
            seen.add((role, reference['url']))
            groups[role].append({'url': reference['url'], 'title': reference['title'], 'role': role})
    return groups['session'] + groups['map'] + groups['artifact']


def task_resume(issue, results):
    """Summarize confirmed evidence and planned work without mutating either service."""
    current = issue.get('currentResult') or {}
    fresh = issue.get('currentResultIsCurrent', False)
    review = issue.get('criticReview') or {}
    reviewed = fresh and review.get('verdict') == 'pass'
    accepted = current if reviewed else results.latest_accepted(issue['id'])
    last_confirmed = None
    if accepted:
        last_confirmed = _result_card(accepted, 'current' if reviewed else 'historical',
                                      reviewed_at=review['createdAt'] if reviewed else accepted['reviewedAt'])
    submitted = None
    if current and not reviewed:
        state = 'stale' if not fresh else ('rework' if review.get('verdict') == 'rework' else 'unreviewed')
        submitted = _result_card(current, state)
    return {'lastConfirmed': last_confirmed, 'submitted': submitted,
            'nextAction': issue['work'].get('nextAction') or None,
            'links': _links(issue, current if fresh else {}, accepted or {}),
            'taskUrl': '/?issue=' + quote(issue['id'], safe=''), 'memoryTaskKey': 'ag-tasks-' + issue['id']}
