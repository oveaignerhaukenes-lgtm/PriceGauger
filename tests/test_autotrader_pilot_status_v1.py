from __future__ import annotations

from autotrader_pilot_equity_v2 import pilot_equity_snapshot_v2
from autotrader_pilot_status_v1 import pilot_status_from_snapshot_v1
import autotrader_pilot_status_v1 as pilot_status


def test_pilot_status_compounds_seed_plus_realized_pnl() -> None:
    snapshot = pilot_equity_snapshot_v2(
        pilot_key="pilot-test",
        seed_capital=500.0,
        realized_net_pnl_entries=(50.0, -20.0, 70.0),
        currency="NOK",
    )
    status = pilot_status_from_snapshot_v1(
        snapshot,
        closed_trades=3,
        wins=2,
        losses=1,
        breakeven=0,
        last_open_amount=0.01,
        last_open_budget=600.0,
        last_open_initial_margin=594.0,
        last_open_notional=3000.0,
        last_open_status="RECONCILED",
    )

    assert status.seed_capital == 500.0
    assert status.realized_net_pnl == 100.0
    assert status.equity == 600.0
    assert status.return_pct == 20.0
    assert status.win_rate_pct == (2 / 3) * 100.0
    assert status.harvest_threshold == 1000.0
    assert status.capital_utilization_pct == 99.0


def test_harvest_threshold_is_double_original_seed_across_activation_cohorts() -> None:
    current_cohort = pilot_equity_snapshot_v2(
        pilot_key="pilot-activation-2",
        seed_capital=750.0,
        realized_net_pnl_entries=(250.0,),
        currency="NOK",
    )
    status = pilot_status_from_snapshot_v1(
        current_cohort,
        original_seed_capital=500.0,
        cohort_count=2,
        closed_trades=9,
        wins=6,
        losses=3,
        breakeven=0,
    )

    assert status.equity == 1000.0
    assert status.seed_capital == 500.0
    assert status.realized_net_pnl == 500.0
    assert status.harvest_threshold == 1000.0
    assert status.cohort_count == 2


def test_unresolved_trade_set_has_no_win_rate_or_utilization() -> None:
    snapshot = pilot_equity_snapshot_v2(
        pilot_key="pilot-test",
        seed_capital=500.0,
        currency="NOK",
    )
    status = pilot_status_from_snapshot_v1(
        snapshot,
        closed_trades=0,
        wins=0,
        losses=0,
        breakeven=0,
    )

    assert status.win_rate_pct is None
    assert status.capital_utilization_pct is None


def test_status_exposes_execution_allocation_and_entry_budget():
    snapshot = pilot_equity_snapshot_v2(
        pilot_key="pilot-a", seed_capital=500.0, realized_net_pnl_entries=(100.0,), currency="NOK", capital_allocation=1100.0
    )
    status = pilot_status_from_snapshot_v1(snapshot, closed_trades=0, wins=0, losses=0, breakeven=0)
    assert status.seed_capital == 500.0
    assert status.equity == 600.0
    assert status.capital_allocation == 1100.0
    assert status.entry_budget == 1200.0


def test_single_cohort_uses_seed_from_existing_equity_snapshot(monkeypatch):
    from unittest.mock import Mock

    snapshot = pilot_equity_snapshot_v2(pilot_key='pilot', seed_capital=500,
                                        realized_net_pnl_entries=(10,), currency='NOK')
    root = Mock()
    monkeypatch.setattr(pilot_status, 'load_pilot_equity_v2', lambda **_: snapshot)
    monkeypatch.setattr(pilot_status, 'capital_lineage_pilot_keys_v1', lambda _: ('pilot',))
    monkeypatch.setattr(pilot_status, '_original_seed_v1', root)
    monkeypatch.setattr(pilot_status, '_trade_counts_v1', lambda _: (1, 1, 0, 0))
    monkeypatch.setattr(pilot_status, '_latest_open_v1', lambda _: (None,) * 6)

    status = pilot_status.load_pilot_status_v1('pilot')

    root.assert_not_called()
    assert (status.seed_capital, status.realized_net_pnl) == (500, 10)


def test_cohort_chain_walks_latest_predecessors_once_and_terminates_cycles(tmp_path, monkeypatch):
    from database import connect

    path = tmp_path / 'cohorts.sqlite3'
    with connect(path, force_sqlite=True) as db:
        db.execute('''CREATE TABLE pg_v2_autotrader_strategy_switch_events (
            event_id INTEGER PRIMARY KEY, from_pilot_key TEXT, to_pilot_key TEXT, created_at INTEGER
        )''')
        for event_id, parent, child, created_at in [
            (1, 'obsolete', 'current', 1),
            (2, 'middle', 'current', 3),
            (3, ' root ', 'middle', 2),
            (4, 'current', 'root', 4),
            (5, 'unrelated', 'other', 5),
        ]:
            db.execute('INSERT INTO pg_v2_autotrader_strategy_switch_events VALUES (?, ?, ?, ?)',
                       (event_id, parent, child, created_at))
    reads = []

    def tracked_connect():
        reads.append(path)
        return connect(path, force_sqlite=True)

    monkeypatch.setattr(pilot_status, 'connect', tracked_connect)
    assert pilot_status.capital_lineage_pilot_keys_v1('current') == ('root', 'middle', 'current')
    assert reads == [path]
