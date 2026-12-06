from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import autotrader_v3_multi_account_ui_v1 as creator
import tradingdesk_automanage_panel_v2 as panel
import tradingdesk_automanager_simple_v1 as manager


def test_closed_v3_creator_reads_neither_saxo_nor_instrument_registry(monkeypatch):
    monkeypatch.setattr(creator, 'st', SimpleNamespace(popover=Mock(return_value=SimpleNamespace(open=False))))
    readers = ['bootstrap_v3_instances_from_enrollments_v1', 'configured_live_pilot_client_v3',
               'load_available_v3_instrument_bindings_v1']
    for name in readers:
        monkeypatch.setattr(creator, name, Mock())

    creator.render_v3_instance_creator_v1()

    for name in readers:
        getattr(creator, name).assert_not_called()


def test_initial_account_matching_reuses_snapshot_and_rejects_ambiguity(monkeypatch):
    context = SimpleNamespace(market_id=2, instrument_id=42)
    actual = SimpleNamespace(account_id='A', market_id=2, instrument_id=42,
                             execution_mode=manager.EXECUTION_MODE_LIVE, enabled=True)
    other = SimpleNamespace(**{**vars(actual), 'account_id': 'B'})
    read = Mock(return_value=(actual,))
    monkeypatch.setattr(manager, 'load_active_strategy_enrollments_v2', read)

    assert manager._active_live_for_context_v1(context, account_id='A', active_enrollments=(other, actual)) is actual
    assert manager._active_live_for_context_v1(context, account_id='A', active_enrollments=()) is None
    with pytest.raises(RuntimeError, match='account/product'):
        manager._active_live_for_context_v1(context, account_id='A', active_enrollments=(actual, actual))
    read.assert_not_called()
    assert manager._active_live_for_context_v1(context, account_id='A') is actual
    read.assert_called_once_with()


@pytest.mark.parametrize('open_controls', [False, True])
def test_tradingdesk_v3_only_loads_selected_controls_when_open(monkeypatch, open_controls):
    active = SimpleNamespace(instance_id='one', account_id='A', uic=42, asset_type='CfdOnIndex',
                             market_name='Index', market_id=2, instrument_id=42, enabled=True)
    other = SimpleNamespace(**{**vars(active), 'instance_id': 'other', 'instrument_id': 43})
    ui = Mock()
    ui.session_state = {}
    ui.selectbox.side_effect = lambda label, options, **kwargs: options[0]
    ui.toggle.return_value = open_controls
    ui.container.return_value = nullcontext()
    pending = Mock(return_value={'state': 'UNKNOWN'})
    controls, ai = Mock(), Mock()
    for name, value in {
        'st': ui, 'render_v3_instance_creator_v1': Mock(),
        'bootstrap_v3_instances_from_enrollments_v1': lambda: (other, active),
        'pending_order': pending, 'render_v3_instance_controls_v1': controls,
        'render_v3_instance_ai_settings_v1': ai,
    }.items():
        monkeypatch.setattr(panel, name, value)

    panel._render_v3_controls_for_market_v1.__wrapped__(SimpleNamespace(market_id=2, instrument_id=42))

    assert ui.selectbox.call_args.args[1] == ('one',)
    if open_controls:
        controls.assert_called_once_with(active, key_prefix='tradingdesk')
        ai.assert_called_once_with(active, key_prefix='tradingdesk')
        pending.assert_not_called()
    else:
        controls.assert_not_called()
        ai.assert_not_called()
        pending.assert_called_once_with(account_id='A', uic=42, asset_type='CfdOnIndex')
        assert 'UNKNOWN' in ui.warning.call_args.args[0]
