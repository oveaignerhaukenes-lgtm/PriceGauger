from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tradingdesk_chart_comparison_v1 import align_comparison_bars_v1
import tradingdesk_v3_trade_charts_v1 as charts


def test_normalized_comparison_starts_on_the_same_completed_candle():
    start = datetime(2026, 12, 6, tzinfo=timezone.utc)
    bars = [SimpleNamespace(bar_time=start + timedelta(minutes=i), close=100 + i)
            for i in range(5)]
    aligned = align_comparison_bars_v1('primary', bars[:4], {'peer': bars[2:]})
    assert aligned == {'primary': tuple(bars[2:4]), 'peer': tuple(bars[2:])}
    assert align_comparison_bars_v1('primary', bars[:2], {'peer': bars[2:]}) == {}


def test_trade_charts_load_only_open_instances_for_the_exact_instrument(monkeypatch):
    from streamlit.testing.v1 import AppTest

    instances = [SimpleNamespace(instance_id=key, account_id=key, instrument_id=instrument)
                 for key, instrument in [('first', 42), ('second', 42), ('other', 99)]]
    inventory = Mock(return_value=instances)
    chart = Mock()
    config = SimpleNamespace(strategy_key='s', timeframe='1m', regime_timeframe='5m', exit_timeframe='1m')
    monkeypatch.setattr(charts, 'load_v3_instances_v1', inventory)
    monkeypatch.setattr(charts, 'load_autotrader_config_v3', lambda _: config)
    monkeypatch.setattr(charts, 'strategy_display_label_v3', lambda *_: 'Strategi')
    monkeypatch.setattr(charts, 'render_v3_instance_inspection_v1', chart)

    def page():
        from types import SimpleNamespace
        from tradingdesk_v3_trade_charts_v1 import render_tradingdesk_trade_charts_v1
        render_tradingdesk_trade_charts_v1(SimpleNamespace(instrument_id=42))

    app = AppTest.from_function(page).run()
    assert not app.exception
    inventory.assert_not_called()
    app.toggle[0].set_value(True).run()
    assert not app.exception
    assert [panel.label for panel in app.expander] == ['Strategi · konto first', 'Strategi · konto second']
    chart.assert_not_called()


def test_main_chart_uses_manual_markers_and_places_trade_charts_below_live_chart():
    page = Path('pages/0_TradingDesk.py').read_text(encoding='utf-8')
    assert 'load_lightweight_trade_markers_v1(market, manual_only=True)' in page
    mount = page.rsplit('with chart_column:', 1)[1]
    assert mount.index('_render_live_chart()') < mount.index('render_tradingdesk_trade_charts_v1(')
