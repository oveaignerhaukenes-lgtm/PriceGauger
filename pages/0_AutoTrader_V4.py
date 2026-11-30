"""V4 research surface. Independent of V3 account selection and arming."""
import streamlit as st
from frozen_market_strategies_ui_v01 import render_frozen_market_research

st.set_page_config(page_title="AutoTrader V4 · Strategier",layout="wide",initial_sidebar_state="collapsed")
st.title("AutoTrader V4 · Strategier")
st.caption("Eksperimentelle, mekaniske strategier · PAPER · ingen LIVE-ordrer")
render_frozen_market_research()
