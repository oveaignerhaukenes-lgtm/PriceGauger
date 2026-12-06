from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import autotrader_v3_fleet_ui_v1 as fleet


@pytest.mark.parametrize('open_instance', [None, 'one'])
def test_fleet_only_loads_open_controls_and_checks_closed_order_guards(monkeypatch, open_instance):
    instances = [SimpleNamespace(instance_id=key, account_id=key, uic=42,
                                 asset_type='CfdOnIndex', market_name='Index', instrument_id=1)
                 for key in ('one', 'two')]
    ui = Mock()
    ui.session_state = {}
    ui.toggle.side_effect = lambda _, key: key == f'fleet:manage:{open_instance}'
    ui.columns.return_value = [Mock() for _ in range(4)]
    ui.container.side_effect = lambda **_: nullcontext()
    ui.expander.side_effect = lambda *_, **__: nullcontext()
    controls = Mock()
    ai_settings = Mock()
    guards = Mock(return_value={'state': 'UNKNOWN'})
    broker = Mock(side_effect=AssertionError('Fleet summary must not contact Saxo for P/L'))
    config = SimpleNamespace(strategy_key='s', timeframe='1m', regime_timeframe='5m', modifiers=())
    status = {item.instance_id: ('RUNNING', '') for item in instances}
    readings = {
        'st': ui,
        'bootstrap_v3_instances_from_enrollments_v1': lambda: instances,
        'configured_live_pilot_client_v3': broker,
        'render_v3_fleet_pnl_v1': Mock(),
        'render_ui_latency_v1': Mock(),
        'load_autotrader_config_v3': lambda _: config,
        'load_execution_policy_v3': lambda _: None,
        'authority_state_v3': lambda _: SimpleNamespace(live_armed=False, sim_armed=False),
        'load_v3_stop_go_lights_v1': lambda rows: {row[0]: Mock() for row in rows},
        'load_execution_diagnostic_v1': lambda **_: SimpleNamespace(request_state=None),
        'render_v3_instance_controls_v1': controls,
        'render_v3_instance_ai_settings_v1': ai_settings,
        'pending_order': guards,
        'strategy_display_label_v3': lambda *_: 'Strategy',
        'load_v3_fleet_status_v1': lambda _: (status, dict.fromkeys(status, 0)),
    }
    for name, value in readings.items():
        monkeypatch.setattr(fleet, name, value)
    monkeypatch.setattr(fleet, '_render_instance_management_v1',
                        fleet._render_instance_management_v1.__wrapped__)

    fleet.render_v3_fleet_management_v1()
    broker.assert_not_called()
    history = ui.session_state['pg:ui-latency-v1']
    phases, workload = history['V3 · administrasjon' if open_instance else 'V3 · oversikt'][0]
    assert workload == {'Instanser': 2, 'Åpne_paneler': int(open_instance is not None)}
    assert phases['Ordrediagnostikk'][1] == 2
    assert phases['Instanspaneler og ordrelåser'][1] == 2
    assert ('V3 · ett administrasjonspanel' in history) == bool(open_instance)
    assert 'Saxo-posisjoner' not in phases

    if open_instance is None:
        controls.assert_not_called()
        ai_settings.assert_not_called()
    else:
        controls.assert_called_once_with(instances[0], key_prefix='fleet')
        ai_settings.assert_called_once_with(instances[0], key_prefix='fleet')
    closed_instances = [item for item in instances if item.instance_id != open_instance]
    assert [call.kwargs for call in guards.call_args_list] == [
        {'account_id': item.account_id, 'uic': item.uic, 'asset_type': item.asset_type}
        for item in closed_instances
    ]
    assert ui.warning.call_count == len(closed_instances)
