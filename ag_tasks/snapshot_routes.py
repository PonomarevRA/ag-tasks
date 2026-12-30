"""Local polling projections. The route never starts work, restores ZIP files or reconciles leases."""

from typing import Literal

from fastapi import Query

from .compact_mcp import handoff
from .issues import DomainError
from .lifecycle import audit
from .snapshot_contract import SNAPSHOT_PATH

View = Literal['detail', 'handoff', 'context', 'compact', 'audit', 'reviews']


def register(app, store):
    """Offer a fixed read vocabulary through the same loopback and origin checks as /status."""

    @app.get(SNAPSHOT_PATH)
    def snapshot(view: View, issueId: str | None = Query(None, max_length=128),
                 conversationId: str | None = Query(None, max_length=128), maxBytes: int = 16384,
                 limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=2**63 - 1),
                 spaceId: str | None = Query(None, max_length=128)):
        """Keep binding resolution, status, review state and the packet digest under one owner lock."""
        if view == 'audit':
            return audit(store, limit=limit, offset=offset, space_id=spaceId, read_only=True)
        if view == 'reviews':
            return store.reviews.list(limit=limit, offset=offset, space_id=spaceId, read_only=True)
        if view in ('context', 'compact'):
            return store.service.task_context.get(issueId, conversation_id=conversationId, max_bytes=maxBytes,
                                                  read_only=True, compact=view == 'compact')
        if issueId is None or conversationId is not None:
            raise DomainError('invalid_context_identity', 'Select one task identity.')
        with store.db.lock:
            row = store._row(issueId, restore=False)
            if view == 'detail':
                if row['storage_zip']:
                    raise DomainError('archive_restore_required', 'Use compact mode for archived metadata.', 409)
                return store._issue(row, details=True, read_only=True)
            return handoff(store._issue(row, read_only=True), maxBytes)
