"""V4 research surface. Independent of V3 account selection and arming."""
import streamlit as st
from frozen_market_strategies_ui_v01 import render_frozen_market_research
from phase_resonance_research_ui_v01 import render_phase_resonance_research

st.set_page_config(page_title="Strategiforskning · V4",layout="wide",initial_sidebar_state="collapsed")
st.title("Strategiforskning · V4")
st.caption("Forskningsspor · PAPER · ingen LIVE-ordrer. AutoTrader V3 er hovedplattformen for drift og filterinnstillinger.")
st.page_link("pages/0_AutoTrader_V3.py",label="AutoTrader V3 · driftskontroller")
market_tab, phase_tab = st.tabs(("Market Reversal", "Phase Resonance Gate"))
with market_tab:
    render_frozen_market_research()
with phase_tab:
    render_phase_resonance_research()
