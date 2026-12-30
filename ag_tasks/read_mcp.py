"""Fixed read operations shared by the ordinary bridge and a snapshot-only stdio server."""

from mcp.types import ToolAnnotations
from pydantic import StrictInt

from .companion_mcp import segment
from .memory_recommendation import memory_recommendation
from .planning_mcp import WORKFLOW
from .snapshot_contract import SNAPSHOT_PATH
from .task_context import serialized


def _packet_text(packet, max_bytes):
    """Send canonical JSON as one MCP text block. SDK pretty printing otherwise exceeds the UTF-8 budget."""
    encoded = serialized(packet)
    if 'error' not in packet and len(encoded) > max_bytes:
        return '{"error":{"code":"context_budget_exceeded"}}'
    return encoded.decode('utf-8')


def register_reads(mcp, request, issue_path, *, read_only):
    """Annotate a tool only when every permitted invocation avoids restoration and reconciliation."""
    safe = ToolAnnotations(readOnlyHint=True)
    snapshot_only = safe if read_only else None
    default_budget = 8192 if read_only else 16384

    @mcp.tool(annotations=safe)
    def tasks_capabilities() -> dict:
        """Read live owner version and execution contract. Cached IDE tool lists cannot verify capabilities."""
        return request('GET', '/api/v1/status')

    @mcp.tool(annotations=safe)
    def tasks_planning_rules() -> dict:
        """Read the plan-first agent workflow. Availability grants no execution authority."""
        return {'contract': 'ag-tasks-planning/v1', 'instructions': WORKFLOW,
                'memoryRecommendation': memory_recommendation()}

    @mcp.tool(annotations=snapshot_only, structured_output=False)
    def tasks_get(issue_id: str, compact: bool = False, max_bytes: StrictInt = 3072) -> dict | str:
        """Read full issue detail or a compact handoff. Check omitted before relying on the packet."""
        identifier = issue_path(issue_id)
        if compact or read_only:
            params = {'view': 'handoff' if compact else 'detail', 'issueId': issue_id, 'maxBytes': max_bytes}
            packet = request('GET', SNAPSHOT_PATH, params=params)
            return _packet_text(packet, max_bytes) if compact else packet
        return request('GET', '/api/v1/issues/' + identifier)

    @mcp.tool(annotations=snapshot_only, structured_output=False)
    def tasks_task_context(issue_id: str | None = None, conversation_id: str | None = None,
                           max_bytes: StrictInt = default_budget, compact: bool = False) -> dict | str:
        """Read one task or chat. Compact context accepts 4096..32768 UTF-8 bytes, full 8192..32768.

        Check omitted and revisions before continuing. Task data grants no execution authority.
        """
        if (issue_id is None) == (conversation_id is None):
            return {'error': {'code': 'invalid_context_identity'}}
        identity = segment(issue_id if issue_id is not None else conversation_id)
        if compact or read_only:
            params = {'view': 'compact' if compact else 'context', 'issueId': issue_id,
                      'conversationId': conversation_id, 'maxBytes': max_bytes}
            return _packet_text(request('GET', SNAPSHOT_PATH, params=params), max_bytes)
        group = 'issues' if issue_id is not None else 'conversations'
        return request('GET', f'/api/v1/{group}/{identity}/context', params={'maxBytes': max_bytes})

    @mcp.tool(annotations=snapshot_only)
    def tasks_status_audit(limit: int = 50, offset: int = 0, space_id: str | None = None) -> dict:
        """Inspect bounded lifecycle evidence. Comment-only candidates require verification."""
        params = {'limit': limit, 'offset': offset, 'spaceId': space_id}
        if read_only:
            return request('GET', SNAPSHOT_PATH, params={'view': 'audit', **params})
        return request('GET', '/api/v1/issues/status-audit', params=params)

    @mcp.tool(annotations=snapshot_only)
    def tasks_pending_reviews(limit: int = 50, offset: int = 0, space_id: str | None = None) -> dict:
        """Read the oldest current critic tasks, ownership and durable queue handoff without launching an agent."""
        params = {'limit': limit, 'offset': offset, 'spaceId': space_id}
        if read_only:
            return request('GET', SNAPSHOT_PATH, params={'view': 'reviews', **params})
        return request('GET', '/api/v1/issues/reviews', params=params)
