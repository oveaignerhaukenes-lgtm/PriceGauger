"""Read the fleet's heartbeats and recent execution counts in two queries."""

from datetime import datetime, timedelta, timezone

from database import connect


def load_v3_fleet_status_v1(instance_ids, *, db_path='pricegauger.db', now=None):
    ids = tuple(dict.fromkeys(str(instance_id) for instance_id in instance_ids))
    if not ids:
        return {}, {}

    # Only placeholder tokens are interpolated. Instance IDs are bound values.
    placeholders = ', '.join('?' for _ in ids)
    try:
        with connect(db_path) as db:
            runtime_rows = db.execute(f'''
                SELECT trader_id, status, detail
                FROM autotrader_v3_live_runtime_state
                WHERE trader_id IN ({placeholders})
            ''', ids).fetchall()
        runtime = dict.fromkeys(ids, ('NO HEARTBEAT', ''))
        runtime.update({row['trader_id']: (str(row['status']), str(row['detail'] or ''))
                        for row in runtime_rows})
    except Exception as exc:
        runtime = dict.fromkeys(ids, ('UNKNOWN', type(exc).__name__))

    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=24)
    try:
        with connect(db_path) as db:
            count_rows = db.execute(f'''
                SELECT instance_id, count(*) AS n
                FROM autotrader_v3_execution_events
                WHERE instance_id IN ({placeholders}) AND executed_at >= ?
                GROUP BY instance_id
            ''', (*ids, cutoff.isoformat())).fetchall()
        counts = dict.fromkeys(ids, 0)
        counts.update({row['instance_id']: int(row['n']) for row in count_rows})
    except Exception:
        counts = dict.fromkeys(ids)

    return runtime, counts
