"""Check turn attribution independently of any local Codex installation."""

import json

import pytest

from tools.codex_usage import reports


def record(response, turn='first', thread='child', cached=5):
    """Make an isolated response with nested cache and reasoning counters."""
    usage = dict(input_tokens=10, cached_input_tokens=cached, output_tokens=4, reasoning_output_tokens=1)
    payload = dict(response_id=response, thread_id=thread, turn_id=turn, usage=usage)
    return json.dumps(dict(type='token_usage_record', payload=payload))


def test_codex_usage_is_disjoint_by_turn():
    """A fork, duplicate event and repeated imports cannot inflate a run."""
    lines = [record('0', thread='parent'), record('1'), record('1'), record('2'), record('3', turn='next')]
    rows = list(reports(lines, 'child'))
    assert len(rows) == 2 and rows[0]['calls'] == 2 and rows[0]['input_tokens'] == 20
    assert rows[0]['cached_input_tokens'] == 10 and rows[0]['output_tokens'] == 8
    assert rows[1]['run_id'] != rows[0]['run_id']
    assert list(reports(lines, 'child', 'next')) == rows[1:]


def test_invalid_or_missing_usage_fails():
    """Conflicting response counters or absent measurement cannot become a successful report."""
    with pytest.raises(ValueError):
        list(reports([record('1'), record('1', cached=3)], 'child'))
    with pytest.raises(ValueError):
        list(reports([record('1', cached=11)], 'child'))
    with pytest.raises(ValueError):
        list(reports([], 'child'))
