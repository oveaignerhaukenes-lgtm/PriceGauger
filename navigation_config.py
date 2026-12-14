from __future__ import annotations

from collections.abc import Mapping
from typing import Any


PAGE_GROUPS: dict[str, tuple[dict[str, Any], ...]] = {
    "": (
        {"page": "pages/0_Oversikt.py", "title": "Oversikt", "icon": "📡", "default": True},
        {"page": "pages/0_AutoTrader_V3.py", "title": "AutoTrader V3", "icon": "🤖", "url_path": "AutoTrader_V3"},
        {"page": "pages/0_Markedsfilter.py", "title": "Markedsfilter", "icon": "🚦", "url_path": "Markedsfilter"},
        {"page": "pages/0_Markedsmodeller.py", "title": "Markedsmodeller", "icon": "🎼", "url_path": "Markedsmodeller"},
        {"page": "pages/0_IC14_Control.py", "title": "Signal Studio", "icon": "🎛️", "url_path": "Signal_Studio"},
        {"page": "pages/0_Live_Sim_Lab.py", "title": "Live-Sim Lab", "icon": "🧬", "url_path": "Live_Sim_Lab"},
        {"page": "pages/0_TradingDesk.py", "title": "TradingDesk", "icon": "📊", "url_path": "TradingDesk"},
        {"page": "pages/0_Live_Chart.py", "title": "Live Chart", "icon": "📈", "url_path": "Live_Chart"},
        {"page": "pages/0_Autodesk.py", "title": "Autodesk", "icon": "🧠", "url_path": "Autodesk"},
    ),
    "Analyse": (
        {"page": "pages/0_Markedsrytme.py", "title": "Markedsrytme", "icon": "〰️", "url_path": "Markedsrytme"},
        {"page": "pages/0_Kontostatistikk.py", "title": "Kontostatistikk", "icon": "💰", "url_path": "Kontostatistikk"},
        {"page": "pages/0_Konto_Laering.py", "title": "Konto-læring", "icon": "🧠", "url_path": "Konto_Laering"},
        {"page": "pages/0_AutoTrader_Observer.py", "title": "AutoTrader-observatør", "icon": "🩺", "url_path": "AutoTrader_Observer"},
        {"page": "pages/0_Saxo_Cost_Lab.py", "title": "Saxo · Kostnadslab", "icon": "💸", "url_path": "Saxo_Cost_Lab"},
        {"page": "pages/0_Macro_Release_Lag.py", "title": "Makroslipp · Lead/Lag", "icon": "⏱️", "url_path": "Macro_Release_Lag"},
        {"page": "pages/0_Tech100_Syntese.py", "title": "Tech100 · Syntese", "icon": "🧩", "url_path": "Tech100_Syntese"},
        {"page": "pages/10_Skilled_Money.py", "title": "Skilled Money", "icon": "🧭", "url_path": "Skilled_Money"},
        {"page": "pages/11_Energy_Radar.py", "title": "Energy Radar", "icon": "🛢️", "url_path": "Energy_Radar"},
        {"page": "pages/9_V2_Technical.py", "title": "Teknisk analyse", "icon": "📈", "url_path": "V2_Technical"},
        {"page": "pages/3_News_Context.py", "title": "Nyhetsanalyse", "icon": "📰", "url_path": "News_Context"},
        {"page": "pages/4_Telegram_Flow.py", "title": "Telegram-vurdering", "icon": "📨", "url_path": "Telegram_Flow"},
        {"page": "pages/8_Macro_Calendar.py", "title": "Makrokalender", "icon": "🗓️", "url_path": "Macro_Calendar"},
    ),
    "Forskning · PAPER": (
        {"page": "pages/0_AutoTrader_V4.py", "title": "Strategiforskning · V4", "icon": "🧪", "url_path": "AutoTrader_V4"},
        {"page": "pages/0_Strategy_Lab_V2.py", "title": "AutoTrader strategier", "icon": "🧪", "url_path": "Strategy_Lab_V2"},
        {"page": "pages/0_AutoTrader_Gate_Lab.py", "title": "Trade eller FLAT · Regimelab", "icon": "🧭", "url_path": "AutoTrader_Gate_Lab"},
        {"page": "pages/0_AutoTrader_Loss_Lab.py", "title": "AutoTrader tapslab · 03:00", "icon": "🔬", "url_path": "AutoTrader_Loss_Lab"},
        {"page": "pages/0_Impulse_Catcher_Lab.py", "title": "Tech100 · Impulse Catcher", "icon": "⚡", "url_path": "Impulse_Catcher_Lab"},
        {"page": "pages/0_Algorithm_Lab.py", "title": "Algolabb", "icon": "🧬", "url_path": "Algorithm_Lab"},
        {"page": "pages/0_Probability_Lab.py", "title": "Probability Lab", "icon": "🎲", "url_path": "Probability_Lab"},
        {"page": "pages/0_V21_Tempo_Lab.py", "title": "V2.1 Tempo-lab", "icon": "⏱️", "url_path": "V21_Tempo_Lab"},
        {"page": "pages/0_Tech100_Second_Impulse.py", "title": "Tech100 sekundimpulser", "icon": "📈", "url_path": "Tech100_Second_Impulse"},
        {"page": "pages/0_Mekanisk_Kapitalmanager.py", "title": "Mekanisk kapitalmanager", "icon": "⚖️", "url_path": "Mekanisk_Kapitalmanager"},
        {"page": "pages/0_Cycle_Research.py", "title": "Sykluslaboratorium", "icon": "〰️", "url_path": "Cycle_Research"},
        {"page": "pages/7_Forecast_Learning.py", "title": "Graf/forecast-lab", "icon": "📈", "url_path": "Forecast_Learning"},
    ),
    "Tilkoblinger": (
        {"page": "pages/1_Saxo_OpenAPI.py", "title": "Saxo", "icon": "🔌", "url_path": "Saxo_OpenAPI"},
        {"page": "pages/1_Datastrommer.py", "title": "Datastrømmer", "icon": "🛰️", "url_path": "Datastrommer"},
        {"page": "pages/1_Product_Browser.py", "title": "Produktbrowser", "icon": "🧭", "url_path": "Product_Browser"},
    ),
    "Utviklerverktøy": (
        {"page": "pages/Worker_Status.py", "title": "Workerstatus", "icon": "🟢", "url_path": "Worker_Status"},
        {"page": "pages/99_Runtime_Diagnostics.py", "title": "Database og runtime", "icon": "🛠️", "url_path": "Runtime_Diagnostics"},
        {"page": "pages/7_Benchmark.py", "title": "Benchmark", "icon": "🧪", "url_path": "Benchmark"},
    ),
    "Legacy": (
        {"page": "pages/6_AutoTrader_POC.py", "title": "Legacy · AutoTrader POC", "icon": "⚙️", "url_path": "AutoTrader_POC"},
        {"page": "pages/0_Strategy_Lab.py", "title": "Legacy · Strategy Lab", "icon": "🧪", "url_path": "Strategy_Lab"},
        {"page": "pages/1_Kjerneflyt.py", "title": "Legacy · Historisk motor", "icon": "🔗", "url_path": "Historisk_motor"},
        {"page": "pages/2_Direct_Technical.py", "title": "Legacy · Direct Technical", "icon": "📈", "url_path": "Direct_Technical"},
        {"page": "pages/5_AI_Market_Assessment.py", "title": "Legacy · AI-markedsvurdering v1", "icon": "🧠", "url_path": "AI_Market_Assessment"},
        {"page": "pages/2_Signalaggregat.py", "title": "Legacy · Signalaggregat", "icon": "📶", "url_path": "Signalaggregat"},
        {"page": "pages/Market_State.py", "title": "Legacy · Market State", "icon": "🧭", "url_path": "Market_State"},
        {"page": "pages/Signal_History.py", "title": "Legacy · Signalhistorikk", "icon": "📊", "url_path": "Signal_History"},
    ),
}


def build_navigation(streamlit_module: Any) -> Mapping[str, list[Any]]:
    """Build the explicit Streamlit navigation while keeping config testable."""
    return {
        section: [streamlit_module.Page(**page) for page in pages]
        for section, pages in PAGE_GROUPS.items()
    }
