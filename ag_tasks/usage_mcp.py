"""Agent-reported usage stored in one revision-checked attachment per task."""

import json
import re

from .criteria import ROLES
from .task_context import serialized

NAME = 'token-usage.md'
PREFIX = '# AG Tasks token usage v1\n\n```json\n'
SUFFIX = '\n```'
COUNTERS = ('inputTokens', 'cachedInputTokens', 'outputTokens', 'reasoningOutputTokens', 'calls')


def valid_record(item):
    """Validate stored data as strictly as new reports, including subset counters."""
    if type(item) is not dict or set(item) != {'runId', 'role', *COUNTERS}:
        return False
    if item['role'] not in ROLES or not isinstance(item['runId'], str):
        return False
    if not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,100}', item['runId']):
        return False
    for key in COUNTERS:
        if type(item[key]) is not int or not 0 <= item[key] <= 2**53 - 1:
            return False
    return (item['cachedInputTokens'] <= item['inputTokens']
            and item['reasoningOutputTokens'] <= item['outputTokens'] and item['calls'] > 0)


def parse_records(content):
    """Reject foreign or edited formats rather than overwriting an unrelated attachment."""
    if not content.startswith(PREFIX) or not content.endswith(SUFFIX):
        raise ValueError
    rows = json.loads(content[len(PREFIX):-len(SUFFIX)])
    if not isinstance(rows, list) or not all(valid_record(row) for row in rows):
        raise ValueError
    if len({row['runId'] for row in rows}) != len(rows):
        raise ValueError
    return rows


def totals(rows):
    """Sum mutually exclusive runs, keeping cache and reasoning nested in their parent counters."""
    summary = {key: 0 for key in COUNTERS}
    for row in rows:
        for key in COUNTERS:
            summary[key] += row[key]
    summary['totalTokens'] = summary['inputTokens'] + summary['outputTokens']
    summary['uncachedInputTokens'] = summary['inputTokens'] - summary['cachedInputTokens']
    return summary


def ledger(request, path, report=None):
    """Use document CAS to append a completed run once; surface races to the caller."""
    issue = request('GET', path)
    if 'error' in issue:
        return issue
    revision, rows = 0, []
    for entry in issue['documents']:
        if entry['name'].lower() != NAME:
            continue
        doc = request('GET', path + '/documents/' + entry['id'])
        if 'error' in doc:
            return doc
        try:
            if doc.get('purpose') != 'attachment':
                raise ValueError
            rows = parse_records(doc['content'])
        except (ValueError, RecursionError):
            return {'error': {'code': 'usage_document_conflict'}}
        revision = doc['revision']
        break
    if report is None:
        roles = sorted({row['role'] for row in rows})
        by_role = {role: totals(row for row in rows if row['role'] == role) for role in roles}
        return {'key': issue['key'], 'revision': revision, 'source': 'agent_reported',
                'runs': len(rows), 'byRole': by_role, 'totals': totals(rows) if rows else None}
    for row in rows:
        if row['runId'] == report['runId']:
            if row != report:
                return {'error': {'code': 'usage_run_conflict'}}
            return {'key': issue['key'], 'revision': revision, 'replayed': True}
    content = PREFIX + serialized(rows + [report]).decode() + SUFFIX
    if len(content.encode()) > 48 * 1024:
        return {'error': {'code': 'usage_document_full'}}
    saved = request('POST', '/api/v1/agent/issues/' + issue['id'] + '/documents',
                    {'name': NAME, 'content': content, 'purpose': 'attachment', 'expectedRevision': revision})
    if 'error' in saved:
        return saved
    return {'key': issue['key'], 'revision': saved['revision'], 'replayed': False}


def register(mcp, request, issue_path):
    """Expose only numeric accounting and bounded identifiers over the existing task API."""
    from pydantic import StrictInt

    @mcp.tool()
    def tasks_record_usage(issue_id: str, run_id: str, role: str, input_tokens: StrictInt,
                           cached_input_tokens: StrictInt, output_tokens: StrictInt,
                           reasoning_output_tokens: StrictInt, calls: StrictInt) -> dict:
        """Record one disjoint completed run on its owning issue. Reuse run_id for exact retries."""
        report = dict(runId=run_id, role=role, inputTokens=input_tokens, cachedInputTokens=cached_input_tokens,
                      outputTokens=output_tokens, reasoningOutputTokens=reasoning_output_tokens, calls=calls)
        if not valid_record(report):
            return {'error': {'code': 'invalid_usage'}}
        return ledger(request, '/api/v1/issues/' + issue_path(issue_id), report)

    @mcp.tool()
    def tasks_usage(issue_id: str) -> dict:
        """Read agent-reported totals for this issue by role. Empty coverage returns null totals."""
        return ledger(request, '/api/v1/issues/' + issue_path(issue_id))
