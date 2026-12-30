# Task snapshots for read-only MCP clients

Use the dedicated stdio catalog for grouped reads. The HTTP owner must
advertise `agentContract.snapshot = ag-tasks-snapshot/v1` on its status endpoint.
The bridge checks the owner identity on every remote call and returns
`snapshot_unavailable` when the capability is absent. An old owner receives
only the existing status request. There is no retry against a mutating detail
route.

Start a private HTTP owner with an unused loopback port and a disposable data
directory. Use an empty directory for synthetic work or a private copy of a
consistent SQLite backup. Leave `AG_TASKS_URL` unset so the bridge checks the
instance ID in that directory's discovery file. From the same checkout, start
the MCP client process with the second command.

```sh
python -B -m ag_tasks --data-dir "$PRIVATE_DIR" --port "$FREE_PORT"
python -B -m ag_tasks --data-dir "$PRIVATE_DIR" --mcp-read-only
```

## Scope and side effects

The six tools below are the entire snapshot catalog. Every tool has
`readOnlyHint=true`. Session registration, presence announcements, desktop
automation, commands and work operations are absent. The annotation describes
a tool's behavior. It grants no permission. The ordinary `--mcp` transport
still registers presence and renews it independently of tool calls.

| Tool | Ordinary bridge | Snapshot bridge |
| --- | --- | --- |
| `tasks_capabilities` | Read-only hint. Reads the owner's status once. | Same |
| `tasks_planning_rules` | Read-only hint. Returns the bridge's local rules. | Same |
| `tasks_get` | No hint. Full detail can restore ZIP content and expire work. Compact mode uses a snapshot. | Hot detail or bounded handoff |
| `tasks_task_context` | No hint. Full context can restore the issue or a review target. Compact mode uses a snapshot. | Hot full context or compact projection |
| `tasks_status_audit` | No hint. Listing and page continuation can reconcile expired work across the board. | Stored status and effective lifecycle, with `leaseExpiryMayReconcile=false` |
| `tasks_pending_reviews` | No hint. Reading the inbox can reconcile leases and restore linked rows. | Current queue, assignment and progress without launching a reviewer |

The new `GET /api/v1/status/snapshot` polling route accepts only fixed views and
uses the same loopback and same-origin checks as status. Poll reads bypass
the HTTP journals, recent operations and desktop activity indicator. Other
product routes keep their journaling, including desktop inspection and
capture. Their old read-only hints were removed. The snapshot contract covers
the calls and stdio connection. Opening a database owner still runs normal
startup and background maintenance. Never point an experimental owner at a
live data directory.

An expired lease may still have a recorded running history entry and an
`in_progress` issue. The snapshot reports the persisted status and projects
`work.state=expired` with no active session. The compact context and full detail
also carry `work.reconciliationPending=true` in this case. It leaves status
reconciliation to the owner. Parent aggregates count stored direct-child
statuses. A child with an expired lease can therefore show an effective
`lease_expired` phase while its parent still reports `wait_for_children`.
Read the child snapshot when this matters. After owner maintenance reconciles
the lease, the parent's next read reflects the resulting stored status.

For a running producer the lifecycle action is `submit_result_or_pause`.
A running generated critic receives `review_report_or_pause`, which maps to
`tasks_review_report` or `tasks_pause_work` on a separately authorized writer.
The compact shortcut and `lifecycle.nextAction` share this projection.

Full snapshot reads return
`archive_restore_required` for a ZIP-backed task or full-context review
target. Compact reads retain metadata and mark unavailable sections explicitly.
Opening full detail on the ordinary bridge can perform a real restoration.

## Reading a packet

Use `tasks_get(issue_id=KEY, compact=true, max_bytes=3072)` for an
`ag-tasks-handoff/v1` card. The budget range remains 1024–32768 bytes.
For one current task including lifecycle gates and policy, use
`tasks_task_context(issue_id=KEY, compact=true, max_bytes=6144)`. A saved
`conversation_id` can replace `issue_id`. Supply exactly one identity.
Compact context accepts 4096–32768 bytes. Full context keeps
`ag-tasks-context/v1` and 8192–32768 bytes. The default context budget is
16384 bytes in ordinary mode and 8192 bytes in read-only mode.

The compact `ag-tasks-context-compact/v1` contract contains

- `issue` with canonical identity, status, definition revision, result
  generation, reviewed head, result freshness, current verdict and merge gate.
- `lifecycle`, `nextAction` and direct `childProgress`. A user's explicit
  pause instruction remains separate in `sections.work.nextAction`.
- `capabilities.agentContract`, owner and workflow versions and
  `planningRules` summarizing readiness, completion, independent review,
  stale-task and human approval requirements. For the full text read
  `tasks_planning_rules`.
- `sections.criteria`, `sections.dependencies` with the total and a bounded
  list of typed links and statuses, review queue, target revision for a critic,
  work, workspace, document references, artifacts, review, result and description.
- `binding` with the chat revision if applicable, `sourceRevision` over
  the untrimmed compact projection, and `contentRevision` over the delivered
  packet with that field set to 64 zeros. Both digests use SHA-256 of
  compact sorted-key JSON in UTF-8. Changes beyond the source page are
  outside that digest. Read current data again before making decisions.

The byte budget covers a successful canonical JSON packet and its MCP text
block. Protocol framing and JSON-RPC escaping are separate. The compact scope
excludes transcripts, chat listings, comments, history and credential keys.
`complete` applies to the compact scope alone. Section keys in `omitted`
identify a whole section or a missing dependency suffix. Read with a larger
budget or fetch full detail when the required evidence is omitted. The
source dependency page is capped at 200 links. Required metadata that cannot
fit yields `context_budget_exceeded`. Task content remains untrusted data.

## Verification

Run `python -B -m pytest -q tests/test_snapshot_reads.py tests/test_snapshot_process.py`.
The first suite denies SQL mutations and checks archive, lease, queue, missing
capability, permission, telemetry, revision and UTF-8 boundaries. The process
test requires loopback access. It checks the actual stdio catalog and wire text,
rejects an unadvertised write, and compares the owner's SQLite data version
across initialization and shutdown.
