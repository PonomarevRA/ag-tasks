"""Shared version fences for live owner discovery and bounded task snapshots."""

SNAPSHOT_PATH = '/api/v1/status/snapshot'
SNAPSHOT_VERSION = 'ag-tasks-snapshot/v1'
COMPACT_VERSION = 'ag-tasks-context-compact/v1'
COMPACT_MIN_BYTES = 4096


def agent_contract():
    """Use the same owner gates in /status and in a task's compact context."""
    return {'version': 'ag-tasks-agent/v3', 'freshMcpConsole': True, 'sessionRoleHistory': True,
            'statusAudit': True, 'pendingReviews': True, 'reviewAssignmentLaunchesAgent': False,
            'completionPolicy': 'after_independent_critic', 'mergeApproval': 'human_exact_revision',
            'lifecycleContract': 'ag-tasks-lifecycle/v1', 'implementationIncludesDecomposition': True,
            'snapshot': SNAPSHOT_VERSION, 'compactContext': COMPACT_VERSION}
