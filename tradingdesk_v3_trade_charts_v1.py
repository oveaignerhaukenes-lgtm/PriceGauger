"""Opt-in recent V3 execution charts for the active TradingDesk instrument."""

import streamlit as st

from autotrader_v3_config_v1 import load_autotrader_config_v3
from autotrader_v3_instance_inspection_v1 import render_v3_instance_inspection_v1
from autotrader_v3_instance_registry_v1 import load_v3_instances_v1
from autotrader_v3_registry_v1 import strategy_display_label_v3
from trading_desk_v2_context import TradingDeskV2Context


@st.fragment
def render_tradingdesk_trade_charts_v1(context: TradingDeskV2Context | None) -> None:
    st.subheader("Handelskart")
    if context is None or context.instrument_id is None:
        st.caption("Velg et instrument for å se AutoTrader-handler.")
        return
    if not st.toggle("Vis AutoTrader-kart", key=f"td:trade-charts:{context.instrument_id}"):
        return
    st.button("Oppdater handelskart", key=f"td:trade-charts-refresh:{context.instrument_id}")
    try:
        instances = [instance for instance in load_v3_instances_v1()
                     if int(instance.instrument_id) == context.instrument_id]
    except Exception:
        st.warning("V3-instansene kunne ikke leses.")
        return
    if not instances:
        st.caption("Ingen aktive V3-instanser på dette instrumentet.")
        return
    for instance in instances:
        config = load_autotrader_config_v3(instance.instance_id)
        label = strategy_display_label_v3(config.strategy_key, config.timeframe,
                                          config.regime_timeframe, config.exit_timeframe)
        panel = st.expander(f"{label} · konto {instance.account_id}",
                            key=f"td:trade-chart:{instance.instance_id}", on_change="rerun")
        if panel.open:
            with panel:
                render_v3_instance_inspection_v1(instance, config=config, key_prefix="td:trade-chart")
