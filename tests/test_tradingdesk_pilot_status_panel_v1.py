from __future__ import annotations

from pathlib import Path
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import tradingdesk_pilot_status_panel_v1 as panel


def test_automanager_facade_mounts_pilot_status_below_controls() -> None:
    source = Path("tradingdesk_automanage_panel_v2.py").read_text(encoding="utf-8")
    assert "observations = render_tradingdesk_automanager_simple_v1(context)" in source
    assert "render_tradingdesk_pilot_status_panel_v1(context, observations=observations, account_id=selected_account)" in source


def test_pilot_status_panel_has_no_execution_mutations() -> None:
    source = Path("tradingdesk_pilot_status_panel_v1.py").read_text(encoding="utf-8")
    forbidden = (
        "request_manual_target_v2",
        "set_auto_manage_enabled_v1",
        "set_position_management_enabled_v1",
        "save_entry_sizing_policy_v2",
        "trade/v2/orders",
        "_post_once",
    )
    for token in forbidden:
        assert token not in source


def test_collapsed_pilot_leaves_broker_and_ledger_idle(monkeypatch):
    ui = Mock()
    ui.toggle.return_value = False
    resolve, ledger, client = Mock(), Mock(), Mock()
    for name, value in {'st': ui, '_active_live_for_context_v1': resolve,
                        'load_pilot_status_v1': ledger, 'configured_client': client}.items():
        monkeypatch.setattr(panel, name, value)

    panel.render_tradingdesk_pilot_status_panel_v1(SimpleNamespace(market_id=1, instrument_id=42), account_id='A')

    for read in (resolve, ledger, client):
        read.assert_not_called()


def test_pilot_uses_existing_exact_observation_even_when_empty(monkeypatch):
    ui = Mock()
    ui.session_state = {}
    ui.toggle.return_value = True
    ui.container.return_value = nullcontext()
    ui.columns.return_value = [Mock() for _ in range(4)]
    context = SimpleNamespace(market_id=1, instrument_id=42)
    enrollment = SimpleNamespace(pilot_key='pilot', account_id='A', uic=42, asset_type='CfdOnIndex')
    resolve = Mock(return_value=enrollment)
    client = Mock(side_effect=OSError('Saxo unavailable'))
    status = SimpleNamespace(seed_capital=100, currency='NOK', equity=100, capital_allocation=100,
                             entry_budget=90, realized_net_pnl=0, return_pct=0, win_rate_pct=None,
                             cohort_count=1, closed_trades=0, wins=0, losses=0, breakeven=0,
                             last_open_amount=None, harvest_threshold=200)
    ledger = Mock(return_value=status)
    for name, value in {'st': ui, '_active_live_for_context_v1': resolve,
                        'configured_client': client, 'load_pilot_status_v1': ledger}.items():
        monkeypatch.setattr(panel, name, value)

    panel.render_tradingdesk_pilot_status_panel_v1(context, observations=(), account_id='A')

    resolve.assert_called_once_with(context, account_id='A')
    assert ledger.call_args.args == ('pilot',)
    client.assert_not_called()
    assert any('FLAT' in call.args[0] for call in ui.caption.call_args_list)
