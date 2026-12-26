"""Emit AG Tasks MCP requests for one completed Codex turn or a dedicated subagent thread."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

FIELDS = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens')


def reports(lines, thread_id, turn_id=None):
    """Group only the requested thread's own responses by turn, excluding inherited events."""
    seen = {}
    counters = {}
    for line in lines:
        event = json.loads(line)
        if event.get('type') != 'token_usage_record':
            continue
        record = event['payload']
        if record['thread_id'] != thread_id or (turn_id and record['turn_id'] != turn_id):
            continue
        turn = record['turn_id']
        response = record['response_id']
        if not turn or not response:
            raise ValueError('Missing turn or response identity')
        usage = {key: record['usage'][key] for key in FIELDS}
        if response in seen:
            if seen[response] != (turn, usage):
                raise ValueError('Conflicting usage for the same response')
            continue
        if any(type(value) is not int or value < 0 for value in usage.values()):
            raise ValueError('Invalid token counters')
        if (usage['cached_input_tokens'] > usage['input_tokens']
                or usage['reasoning_output_tokens'] > usage['output_tokens']):
            raise ValueError('Invalid cache or reasoning counters')
        seen[response] = (turn, usage)
        totals = counters.setdefault(turn, Counter())
        totals.update(usage)
        totals['calls'] += 1
    if not counters:
        raise ValueError('No matching usage records')
    for turn, totals in counters.items():
        # Whole-thread and single-turn imports must use identical idempotency keys.
        identity = json.dumps([thread_id, turn], separators=(',', ':')).encode()
        yield dict(run_id='codex-' + sha256(identity).hexdigest(), **totals)


def main():
    """Print numeric JSONL requests for the local console without exporting conversation text."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rollout', type=Path)
    parser.add_argument('--issue', required=True)
    parser.add_argument('--role', required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--turn')
    selection.add_argument('--dedicated-thread', action='store_true')
    args = parser.parse_args()
    with args.rollout.open('rb') as stream:
        meta = json.loads(next(stream))
        if meta['type'] != 'session_meta':
            parser.error('Expected Codex session metadata')
        for row in reports(stream, meta['payload']['id'], args.turn):
            arguments = dict(issue_id=args.issue, role=args.role, **row)
            print(json.dumps(dict(id=row['run_id'], tool='tasks_record_usage', arguments=arguments)))


if __name__ == '__main__':
    main()
