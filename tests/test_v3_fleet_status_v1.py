from datetime import datetime, timedelta, timezone

from database import connect
import autotrader_v3_fleet_status_v1 as fleet


def test_reads_two_queries_for_multiple_instances_and_applies_24_hour_cutoff(tmp_path, monkeypatch):
    clock = datetime(2026, 12, 6, tzinfo=timezone.utc)
    path = tmp_path / 'fleet.sqlite3'
    connections = []

    def tracked_connect(db_path):
        connections.append(db_path)
        return connect(db_path, force_sqlite=True)

    monkeypatch.setattr(fleet, 'connect', tracked_connect)
    with connect(path, force_sqlite=True) as db:
        db.execute('CREATE TABLE autotrader_v3_live_runtime_state (trader_id TEXT, status TEXT, detail TEXT)')
        db.execute('CREATE TABLE autotrader_v3_execution_events (instance_id TEXT, executed_at TEXT)')
        db.execute("INSERT INTO autotrader_v3_live_runtime_state VALUES ('v3-a', 'RUNNING', NULL)")
        db.execute("INSERT INTO autotrader_v3_live_runtime_state VALUES ('outside', 'ERROR', 'excluded')")
        for instance, minutes in [('v3-a', 5), ('v3-a', 1440), ('v3-a', 1441), ('outside', 5)]:
            db.execute('INSERT INTO autotrader_v3_execution_events VALUES (?, ?)',
                       (instance, (clock - timedelta(minutes=minutes)).isoformat()))

    status, counts = fleet.load_v3_fleet_status_v1(('v3-a', 'v3-b', 'v3-a'), db_path=path, now=clock)

    assert status == {'v3-a': ('RUNNING', ''), 'v3-b': ('NO HEARTBEAT', '')}
    assert counts == {'v3-a': 2, 'v3-b': 0}
    assert connections == [path, path]


def test_missing_event_table_keeps_heartbeat_and_reports_unknown_counts(tmp_path, monkeypatch):
    path = tmp_path / 'fleet.sqlite3'
    monkeypatch.setattr(fleet, 'connect', lambda db_path: connect(db_path, force_sqlite=True))
    with connect(path, force_sqlite=True) as db:
        db.execute('CREATE TABLE autotrader_v3_live_runtime_state (trader_id TEXT, status TEXT, detail TEXT)')
        db.execute("INSERT INTO autotrader_v3_live_runtime_state VALUES ('v3-a', 'BLOCKED', 'pending')")

    status, counts = fleet.load_v3_fleet_status_v1(('v3-a',), db_path=path)

    assert status == {'v3-a': ('BLOCKED', 'pending')}
    assert counts == {'v3-a': None}
