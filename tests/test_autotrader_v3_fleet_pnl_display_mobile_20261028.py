"""Exact-unit V3 fleet P/L display and non-virtualized mobile chart tests."""
import pytest

from autotrader_v3_fleet_pnl_display_v1 import (
    account_currency_v1,broker_open_pnl_for_fleet_v1,
    render_stable_fleet_pnl_html_v1,
)


def test_only_authoritative_base_currency_pnl_claims_nok():
    accounts=[{"AccountId":"A","Currency":"NOK"},
              {"AccountId":"B","Currency":"USD"}]
    assert account_currency_v1(accounts,"A")=="NOK"
    assert account_currency_v1(accounts,"B")=="USD"
    assert account_currency_v1(accounts,"missing") is None
    row={"NetPositionView":{
        "CalculationReliability":"Ok",
        "CurrentPriceDelayMinutes":0,
        "ProfitLossOnTradeInBaseCurrency":-2.35,
    }}
    pnl=broker_open_pnl_for_fleet_v1(net_position_rows=(row,),
                                     account_currency="NOK")
    assert pnl.amount==pytest.approx(-2.35)
    assert pnl.unit_verified
    assert pnl.unit_label=="NOK"
    assert not broker_open_pnl_for_fleet_v1(
        net_position_rows=(row,),account_currency=None).unit_verified


def test_fallback_dynamic_or_inferred_pnl_never_labeled_money():
    row={"NetPositionView":{},
         "NetPositionDynamic":{"OpenProfitLoss":-1.3}}
    detail=broker_open_pnl_for_fleet_v1(net_position_rows=(row,),
                                         account_currency="NOK")
    assert detail.amount==pytest.approx(-1.3)
    assert not detail.unit_verified
    assert detail.unit_label=="enhet uavklart"
    with pytest.raises(ValueError):
        broker_open_pnl_for_fleet_v1(
            net_position_rows=(row,row),account_currency="NOK")
    assert broker_open_pnl_for_fleet_v1(
        net_position_rows=(),account_currency="NOK").unit_label=="NOK"


def test_static_mobile_bars_display_signs_units_and_escaped_labels():
    html=render_stable_fleet_pnl_html_v1([
        {"label":"Tech A <script>alert('bad')</script>","amount":-2.0,
         "currency":"NOK"},
        {"label":"Tech E & gold","amount":5.0,"currency":"NOK"},
        {"label":"Test USD","amount":1.0,"currency":"USD"},
    ])
    assert 'st.bar_chart' not in html
    assert '<canvas' not in html
    assert 'class="pbar"' in html
    assert 'class="pneg"' in html
    assert 'class="ppos"' in html
    assert '−2.00 NOK' in html
    assert '+5.00 NOK' in html
    assert 'Test USD' in html
    assert '&lt;script&gt;' in html
    assert "<script>" not in html
    assert 'Tech E &amp; gold' in html
    assert html.count('class="pgroup"')==2
    assert "Åpen P/L" in html


def test_fleet_ui_disables_canvas_and_indicates_real_pnl_unit():
    from pathlib import Path
    text=Path("autotrader_v3_fleet_ui_v1.py").read_text()
    assert "st.bar_chart(" not in text
    assert "render_stable_fleet_pnl_html_v1(" in text
    assert "broker_open_pnl_for_fleet_v1(" in text
    assert "account_currency_v1(" in text
    assert "Urealisert beløp i verifisert kontovaluta" in text
    assert "uavklart enhet" in text


def test_pnl_loads_only_on_request_and_discards_old_scope(monkeypatch):
    from unittest.mock import Mock, call

    from streamlit.testing.v1 import AppTest
    import autotrader_v3_fleet_ui_v1 as fleet

    broker = Mock()
    broker.accounts.return_value = [{'AccountId': 'A', 'Currency': 'NOK'}]
    broker.net_positions_exact.side_effect = [(), RuntimeError('Saxo unavailable')]
    client = Mock(return_value=broker)
    monkeypatch.setattr(fleet, 'configured_live_pilot_client_v3', client)

    def page():
        from types import SimpleNamespace

        import streamlit as st
        from autotrader_v3_fleet_ui_v1 import render_v3_fleet_pnl_v1

        uic = st.selectbox('Instrument', [42, 99])
        render_v3_fleet_pnl_v1([
            SimpleNamespace(account_id='A', uic=uic, asset_type='CfdOnIndex', market_name='Index'),
            SimpleNamespace(account_id='B', uic=uic, asset_type='CfdOnIndex', market_name='Index'),
        ])

    app = AppTest.from_function(page).run()
    client.assert_not_called()
    app.button[0].click().run()
    assert not app.exception
    client.assert_called_once_with()
    broker.accounts.assert_called_once_with()
    assert broker.net_positions_exact.call_args_list == [
        call(account_id='A', uic=42, asset_type='CfdOnIndex'),
        call(account_id='B', uic=42, asset_type='CfdOnIndex'),
    ]
    assert 'Saxo-oppslag tok' in app.caption[0].value
    assert any('P/L utilgjengelig' in item.value for item in app.markdown)
    phases, workload = app.session_state['pg:ui-latency-v1']['V3 · hent åpen P/L'][0]
    assert phases['Saxo-kontoer'][1] == 1
    assert phases['Saxo-posisjoner'][1] == 2
    assert workload == {'Instanser': 2, 'Utilgjengelige': 1}

    app.run()
    client.assert_called_once_with()
    assert 'Saxo-oppslag tok' in app.caption[0].value
    app.selectbox[0].select(99).run()
    client.assert_called_once_with()
    assert not app.caption
