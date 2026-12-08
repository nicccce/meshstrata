"""Compare real API aggregates with the real subscription/identity/route authority."""
import re
from datetime import datetime

FIELDS = ('active_connections', 'active_uploaded_bytes', 'active_downloaded_bytes', 'active_total_bytes')


def counter(value):
    assert isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]*', value)
    number = int(value)
    assert number <= (1 << 64) - 1
    return number


def snapshot(dto, expected):
    started = datetime.fromisoformat(dto['started_at'].replace('Z', '+00:00'))
    finished = datetime.fromisoformat(dto['finished_at'].replace('Z', '+00:00'))
    assert started.tzinfo is not None and finished.tzinfo is not None
    assert started <= finished
    assert dto['contract'] == 'meshstrata.subscription.usage.v1'
    assert dto['subscription_id'] == expected['subscription_id']
    assert dto['subscription_revision'] == expected['subscription_revision']
    assert dto['desired_revision'] == expected['desired_revision']
    assert dto['semantics'] == 'active_connection_snapshot'
    assert dto['state'] == expected['state'] and dto['coverage'] == expected['coverage']
    assert dto['history_reason'] == 'kernel_active_snapshot_only'
    assert dto['history'] == dict(uploaded_bytes=None, downloaded_bytes=None, connections_established=None)
    actual = {entry['entry_id']: entry for entry in dto['entries']}
    assert len(actual) == len(dto['entries']) == len(expected['entries'])
    sums = [0, 0, 0, 0]
    for wanted in expected['entries']:
        row = actual[wanted['entry_id']]
        for key in ('node_id', 'identity_id', 'generation', 'route'):
            assert row[key] == wanted[key], 'foreign node/identity/generation/route result'
        if wanted.get('offline'):
            assert row['state'] == 'unavailable' and row['reason'] == 'offline'
            assert all(row[key] is None for key in FIELDS)
            assert row['sample_started_at'] is None and row['sample_finished_at'] is None
        else:
            assert row['state'] == 'available'
            sample_start = datetime.fromisoformat(row['sample_started_at'].replace('Z', '+00:00'))
            sample_end = datetime.fromisoformat(row['sample_finished_at'].replace('Z', '+00:00'))
            assert started <= sample_start <= sample_end <= finished
            values = [counter(row[key]) for key in FIELDS]
            assert values[0] == wanted['connections']
            assert values[1] == values[2] == wanted['bytes_each_direction']
            assert values[3] == values[1] + values[2]
            sums = [a + b for a, b in zip(sums, values)]
    if expected['coverage'] == 'complete':
        assert [counter(dto['totals'][key]) for key in FIELDS] == sums
    else:
        assert dto['totals'] is None, 'incomplete aggregate must not become a false zero'
    forbidden = {'metadata', 'inboundUser', 'chains', 'sourceIP', 'destinationIP', 'password',
                 'uuid', 'credential', 'token', 'pid', 'path', 'process', 'connection_id',
                 'connections', 'listener_id', 'inboundName', 'source', 'destination', 'host'}
    def private_keys(value):
        if isinstance(value, dict):
            assert not (set(value) & forbidden), 'raw kernel metadata exposed'
            for item in value.values():
                private_keys(item)
        elif isinstance(value, list):
            for item in value:
                private_keys(item)
    private_keys(dto)
    return dict(state=dto['state'], coverage=dto['coverage'], entries=len(actual),
                totals=dto['totals'], original_authority_matched=True, history_all_null=True)
