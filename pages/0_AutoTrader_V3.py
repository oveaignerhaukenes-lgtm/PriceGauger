from __future__ import annotations

import streamlit as st
from autotrader_v3_fleet_ui_v1 import render_v3_fleet_management_v1

st.set_page_config(page_title="AutoTrader V3 · PriceGauger",page_icon="🤖",layout="wide")
st.title("AutoTrader V3 · Fleet")
if st.toggle("LIVE-kontroll · Classic A+B mot C",key="classic-live-parity:open"):
    from classic_live_parity_ui_v1 import render_classic_live_parity
    render_classic_live_parity()
else:
    render_v3_fleet_management_v1()
