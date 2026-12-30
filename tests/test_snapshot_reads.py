"""Adversarial reads through the public MCP bridge and HTTP owner on disposable task data."""

import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import sqlite3

from fastapi.testclient import TestClient
import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from ag_tasks.app import create_app
from ag_tasks.mcp_server import build_mcp
from ag_tasks.snapshot_contract import SNAPSHOT_PATH
from ag_tasks.task_context import serialized
from test_companion import bind
from test_mcp_workflow import call
from test_review_queue import lane, submit
from workflow_helpers import metadata


VIEWS = {'tasks_get', 'tasks_task_context', 'tasks_status_audit', 'tasks_pending_reviews',
         'tasks_capabilities', 'tasks_planning_rules'}
ORIGIN = 'http://127.0.0.1:8895'


@pytest.fixture
def bridges(tmp_path):
    """Use one isolated owner and two client catalogs, including an opted-in ordinary desktop profile."""
    app = create_app(tmp_path)
    with TestClient(app, base_url=ORIGIN, client=('127.0.0.1', 50000)) as client:
        options = dict(origin=ORIGIN, client=client, directory=tmp_path, desktop_automation=True)
        yield app.state.store, client, build_mcp(**options), build_mcp(**options, read_only=True)


@contextmanager
def deny_writes(store):
    """Fail an attempted SQL write, including changes rolled back before the assertion."""
    attempts = []
    connection = store.db.connection
    before, ticks = connection.total_changes, store.execution.ticks.copy()

    def authorize(action, table, column, database, source):
        """Allow only observational SQL statements on the owner connection."""
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        attempts.append((action, table))
        return sqlite3.SQLITE_DENY

    connection.set_authorizer(authorize)
    try:
        yield
        assert not attempts and connection.total_changes == before
        assert store.execution.ticks == ticks
    finally:
        connection.set_authorizer(None)


def test_hint_is_a_whole_tool_claim_and_read_only_has_no_desktop_or_writer(bridges):
    """Ordinary detail reads can still write. A mixed tool may never inherit its compact branch's hint."""
    _, _, ordinary, reader = bridges
    for bridge, expected in [(ordinary, {'tasks_capabilities', 'tasks_planning_rules'}), (reader, VIEWS)]:
        tools = asyncio.run(bridge.list_tools())
        hints = {item.name for item in tools if item.annotations and item.annotations.readOnlyHint}
        assert hints == expected
        if bridge is reader:
            assert {item.name for item in tools} == VIEWS
    with pytest.raises(ToolError):
        call(reader, 'tasks_create', title='Never allowed')


def test_legacy_owner_never_receives_a_snapshot_probe_or_fallback():
    """Older services may journal an unknown route. Fail after status verification alone."""
    calls = []

    def old_owner(request):
        """Record all routes, including failed attempts."""
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={'application': 'ag-tasks', 'agentContract': {'version': 'old'}})

    with httpx.Client(transport=httpx.MockTransport(old_owner)) as http:
        reader = build_mcp(ORIGIN, client=http, read_only=True)
        for tool in ('tasks_get', 'tasks_task_context'):
            assert call(reader, tool, issue_id='T-1', compact=True)['error']['code'] == 'snapshot_unavailable'
    assert calls == [('GET', '/api/v1/status')] * 2


def test_all_reads_avoid_lazy_mutations_and_observability_writes(bridges, monkeypatch):
    """Use an actual pending review, a cold task and an expired producer to exercise all hidden writes."""
    store, client, ordinary, reader = bridges
    cold = store.create({'title': 'Cold', 'description': 'immutable', **metadata()})
    assert store.cold.sweep(now=datetime.now(timezone.utc) + timedelta(days=9)) == [cold['id']]
    lane(store)
    pending = submit(store)
    store.reviews.assign(pending['criticReviewId'], 'critic', 'reviews')
    expired = store.create({'title': 'Expired lease', **metadata()})
    active = store.execution.start(expired['id'], {'agentId': 'worker', 'sessionKey': 'private-key'})
    store.execution.ticks[active['work']['activeSession']['sessionId']] -= 91
    telemetry = client.app.state.telemetry
    observed = []
    monkeypatch.setattr(telemetry, 'record', lambda *args: observed.append('http'))
    widget = '/api/desktop/v1/widget'
    before = client.get(widget).json()['requests']
    with deny_writes(store):
        assert call(reader, 'tasks_capabilities')['agentContract']['snapshot'] == 'ag-tasks-snapshot/v1'
        assert call(reader, 'tasks_planning_rules')['contract'] == 'ag-tasks-planning/v1'
        detail = call(reader, 'tasks_get', issue_id=expired['key'])
        assert detail['status'] == 'in_progress'
        assert detail['work']['state'] == 'expired' and detail['work']['reconciliationPending']
        assert detail['work']['activeSession'] is None and 'private-key' not in str(detail)
        full = call(reader, 'tasks_task_context', issue_id=expired['key'])
        assert full['contract'] == 'ag-tasks-context/v1' and full['lifecycle']['phase'] == 'lease_expired'
        for bridge in (reader, ordinary):
            cold_card = call(bridge, 'tasks_get', issue_id=cold['key'], compact=True)
            assert cold_card['storage'] == 'zip' and 'description' in cold_card['omitted']
            context = call(bridge, 'tasks_task_context', issue_id=cold['id'], compact=True)
            assert context['omitted']['description'] == 'archive_restore_required'
            assert context['complete'] is False and context['sections']['criteria']['dor'] == cold['dor']
        for tool in ('tasks_task_context', 'tasks_get'):
            assert call(reader, tool, issue_id=cold['id'])['error']['code'] == 'archive_restore_required'
        audit = call(reader, 'tasks_status_audit', limit=1)
        assert audit['leaseExpiryMayReconcile'] is False and audit['nextOffset'] == 1
        assert audit['items'][0]['lifecycle']['phase'] == 'lease_expired'
        queue = call(reader, 'tasks_pending_reviews')
        assert queue['items'][0]['handoff']['state'] == 'queued' and not queue['automaticLaunch']
        packet = call(reader, 'tasks_task_context', issue_id=pending['key'], compact=True)
        assert packet['sections']['reviewQueue']['handoff'] == queue['items'][0]['handoff']
        assert packet['issue']['currentResultIsCurrent'] and packet['lifecycle']['phase'] == 'awaiting_critic'
        critic = call(reader, 'tasks_task_context', issue_id=pending['criticReviewId'], compact=True)
        assert critic['sections']['reviewTarget']['resultGeneration'] == pending['resultGeneration']
        assert critic['sections']['reviewTarget']['id'] == pending['id']
        assert call(reader, 'tasks_get', issue_id='not-found')['error']['code'] == 'issue_not_found'
    assert not observed and client.get(widget).json()['requests'] == before
    assert client.get('/api/desktop/v1/activity').json()['state'] == 'idle'
    assert call(ordinary, 'tasks_get', issue_id=cold['id'])['description'] == 'immutable'
    assert call(ordinary, 'tasks_status_audit')['leaseExpiryMayReconcile'] is True
    assert observed and store.get(expired['id'])['status'] == 'ready'


def test_compact_contract_matches_current_rules_dependencies_and_binding(bridges):
    """A dependency-only status change invalidates the digest even if the task's own revision did not move."""
    store, _, ordinary, reader = bridges
    issue = store.create({'title': 'Текущая задача', **metadata()})
    chat = bind(store, issue['id'])
    blocker = store.create({'title': 'Dependency', **metadata()})
    store.link(blocker['id'], issue['id'], 'blocks')
    args = {'conversation_id': chat['id'], 'compact': True, 'max_bytes': 6144}
    first = call(reader, 'tasks_task_context', **args)
    assert first == call(ordinary, 'tasks_task_context', **args)
    assert first['contract'] == 'ag-tasks-context-compact/v1'
    assert first['capabilities']['agentContract'] == call(reader, 'tasks_capabilities')['agentContract']
    assert first['planningRules']['contract'] == call(reader, 'tasks_planning_rules')['contract']
    assert first['sections']['criteria']['dod'] == issue['dod']
    assert first['binding'] == {'conversationId': chat['id'], 'revision': chat['revision']}
    assert first['complete'] and first['omitted'] == {}
    link = first['sections']['dependencies']['items'][0]
    assert (link['kind'], link['key'], link['status']) == ('blocked_by', blocker['key'], 'backlog')
    store.update(blocker['id'], {'status': 'ready'})
    second = call(reader, 'tasks_task_context', **args)
    assert second['sections']['dependencies']['items'][0]['status'] == 'ready'
    assert first['issue']['definitionRevision'] == second['issue']['definitionRevision']
    assert first['sourceRevision'] != second['sourceRevision']
    assert second['contentRevision'] == sha256(serialized({**second, 'contentRevision': '0' * 64})).hexdigest()


def test_utf8_budget_reserves_complete_criteria_and_marks_all_omissions(bridges):
    """Fit only whole sections and whole dependency rows. Changing omitted text must invalidate the source."""
    store, _, _, reader = bridges
    issue = store.create({'title': 'Контекст 🎨', 'description': '界' * 7000, **metadata()})
    for index in range(18):
        other = store.create({'title': f'Task {index}'})
        store.link(issue['id'], other['id'])
    args = {'issue_id': issue['key'], 'compact': True, 'max_bytes': 4096}
    packet = call(reader, 'tasks_task_context', **args)
    assert len(serialized(packet)) <= 4096 and not packet['complete']
    assert packet['omitted']['description'] == packet['omitted']['dependencies/items'] == 'byte_budget'
    assert packet['sections']['dependencies']['total'] == 18
    assert 0 < len(packet['sections']['dependencies']['items']) < 18
    assert packet['sections']['criteria']['dor'] == issue['dor']
    large = call(reader, 'tasks_task_context', **dict(args, max_bytes=32768))
    assert large['complete'] and large['sourceRevision'] == packet['sourceRevision']
    assert large['sections']['description'] == issue['description']
    store.update(issue['id'], {'description': '界' * 6999 + '🎨'})
    newer = call(reader, 'tasks_task_context', **args)
    assert newer['sourceRevision'] != packet['sourceRevision']


def test_invalid_snapshot_inputs_fail_before_any_write(bridges):
    """Reject malformed IDs, ambiguous identity, unsafe routes and budgets outside the advertised range."""
    store, client, _, reader = bridges
    issue = store.create({'title': 'Task'})
    with deny_writes(store):
        for size in (4095, 32769):
            error = call(reader, 'tasks_task_context', issue_id=issue['id'], compact=True, max_bytes=size)
            assert error['error']['code'] == 'invalid_context_budget'
        with pytest.raises(ToolError):
            call(reader, 'tasks_task_context', issue_id=issue['id'], compact=True, max_bytes=True)
        with pytest.raises(ToolError):
            call(reader, 'tasks_get', issue_id='../status')
        ambiguous = call(reader, 'tasks_task_context', issue_id=issue['id'], conversation_id='chat', compact=True)
        assert ambiguous['error']['code'] == 'invalid_context_identity'
        assert client.get(SNAPSHOT_PATH, params={'view': 'issue.update'}).status_code == 422
        assert client.get(SNAPSHOT_PATH, params={'view': 'audit'}, headers={'origin': 'https://other.test'}).status_code == 403


@pytest.mark.parametrize(('critic', 'expected'), [
    (False, 'submit_result_or_pause'),
    (True, 'review_report_or_pause'),
])
def test_active_session_recommends_the_admissible_report(bridges, critic, expected):
    """Check the shared lifecycle and compact shortcut against a producer and its generated critic."""
    store, _, _, reader = bridges
    producer = store.create({'title': 'Report routing', **metadata()})
    identifier = submit(store, producer)['criticReviewId'] if critic else producer['id']
    active = store.execution.start(identifier, {'agentId': 'worker', 'sessionKey': 'work'})
    assert active['lifecycle']['phase'] == 'working'
    with deny_writes(store):
        packet = call(reader, 'tasks_task_context', issue_id=identifier, compact=True, max_bytes=6144)
        detail = call(reader, 'tasks_get', issue_id=identifier)
        assert packet['nextAction'] == packet['lifecycle']['nextAction'] == expected
        assert packet['lifecycle'] == active['lifecycle'] == detail['lifecycle']
        if critic:
            assert packet['sections']['reviewQueue']['progress']['reason'] == 'active'


def test_parent_uses_stored_child_status_until_lease_reconciliation(bridges):
    """An expired child can report its lapse before the parent's aggregate changes."""
    store, _, _, reader = bridges
    parent = store.create({'title': 'Plan', 'kind': 'rnd'})
    child = store.create({'title': 'Subtask', 'parentId': parent['id'], **metadata()})
    active = store.execution.start(child['id'], {'agentId': 'worker', 'sessionKey': 'work'})
    store.execution.ticks[active['work']['activeSession']['sessionId']] -= 91
    with deny_writes(store):
        expired = call(reader, 'tasks_task_context', issue_id=child['id'], compact=True)
        aggregate = call(reader, 'tasks_task_context', issue_id=parent['id'], compact=True)
        assert expired['sections']['work']['reconciliationPending'] is True
        assert aggregate['childProgress']['byStatus'] == {'in_progress': 1}
        assert aggregate['nextAction'] == 'wait_for_children'
    store.execution.expire(child['id'])
    reconciled = call(reader, 'tasks_task_context', issue_id=parent['id'], compact=True)
    assert reconciled['childProgress']['byStatus'] == {'ready': 1}
    assert reconciled['nextAction'] == 'execute_children'
