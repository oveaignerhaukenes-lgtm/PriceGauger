from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import autotrader_v3_multi_account_ui_v1 as creator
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
