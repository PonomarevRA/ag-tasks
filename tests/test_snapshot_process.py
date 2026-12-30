"""Exercise the snapshot-only stdio handshake against a disposable loopback owner."""

import asyncio
from contextlib import closing
import json
import sqlite3
import sys

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ag_tasks.issues import IssueStore
from test_companion_process import start_owner, stop_owner
from test_snapshot_reads import VIEWS
from workflow_helpers import metadata


async def read_packets(directory, key):
    """Inspect advertised hints, actual text-block bytes and write rejection through a fresh SDK client."""
    parameters = StdioServerParameters(command=sys.executable, args=[
        '-B', '-m', 'ag_tasks', '--mcp-read-only', '--data-dir', str(directory)])
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {tool.name for tool in tools} == VIEWS
            assert all(tool.annotations.readOnlyHint is True for tool in tools)
            for name, size in [('tasks_get', 3072), ('tasks_task_context', 4096)]:
                reply = await session.call_tool(name, {'issue_id': key, 'compact': True, 'max_bytes': size})
                assert not reply.isError and len(reply.content) == 1
                raw = reply.content[0].text
                assert len(raw.encode('utf-8')) <= size
                data = json.loads(raw)
                assert data.get('issue', data)['key'] == key
                assert 'description' in data['omitted']
            rejected = await session.call_tool('tasks_create', {'title': 'Must never be written'})
            assert rejected.isError


def test_stdio_does_not_register_presence_or_emit_telemetry(tmp_path):
    """Observe the database and HTTP activity across stdio initialization, reads and disconnect."""
    with closing(IssueStore(tmp_path)) as store:
        issue = store.create({'title': 'Тест 🎨', 'description': '界' * 3000, **metadata()})
    owner, origin = start_owner(tmp_path)
    try:
        uri = (tmp_path / 'issues.sqlite3').as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as observer, httpx.Client(base_url=origin, trust_env=False) as client:
            before = observer.execute('PRAGMA data_version').fetchone()
            asyncio.run(read_packets(tmp_path, issue['key']))
            assert observer.execute('PRAGMA data_version').fetchone() == before
            assert client.get('/api/desktop/v1/widget').json()['requests'] == []
            assert client.get('/api/desktop/v1/activity').json()['state'] == 'idle'
    finally:
        stop_owner(owner)
