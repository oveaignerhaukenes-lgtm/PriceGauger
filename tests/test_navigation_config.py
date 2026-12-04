from navigation_config import PAGE_GROUPS


def _all_pages():
    return [page for group in PAGE_GROUPS.values() for page in group]


def test_navigation_groups_separate_operational_analysis_research_and_legacy():
    assert list(PAGE_GROUPS)==["","Analyse","Forskning · PAPER","Tilkoblinger","Utviklerverktøy","Legacy"]


def test_overview_only_default():
    assert [p for p in _all_pages() if p.get("default")]==[PAGE_GROUPS[""][0]]
    assert PAGE_GROUPS[""][0]["title"]=="Oversikt"


def test_every_existing_route_preserved_once():
    expected={
        "pages/0_Oversikt.py": None,
        "pages/0_TradingDesk.py": "TradingDesk",
        "pages/0_Live_Chart.py": "Live_Chart",
        "pages/0_Markedsrytme.py": "Markedsrytme",
        "pages/0_Markedsmodeller.py": "Markedsmodeller",
        "pages/0_AutoTrader_V3.py": "AutoTrader_V3",
        "pages/0_IC14_Control.py": "Signal_Studio",
        "pages/0_Markedsfilter.py": "Markedsfilter",
        "pages/0_Autodesk.py": "Autodesk",
        "pages/0_AutoTrader_V4.py": "AutoTrader_V4",
        "pages/0_Kontostatistikk.py": "Kontostatistikk",
        "pages/0_Konto_Laering.py": "Konto_Laering",
        "pages/0_AutoTrader_Observer.py": "AutoTrader_Observer",
        "pages/0_AutoTrader_Loss_Lab.py": "AutoTrader_Loss_Lab",
        "pages/0_Saxo_Cost_Lab.py": "Saxo_Cost_Lab",
        "pages/0_AutoTrader_Gate_Lab.py": "AutoTrader_Gate_Lab",
        "pages/0_Strategy_Lab_V2.py": "Strategy_Lab_V2",
        "pages/0_Impulse_Catcher_Lab.py": "Impulse_Catcher_Lab",
        "pages/0_Algorithm_Lab.py": "Algorithm_Lab",
        "pages/0_Probability_Lab.py": "Probability_Lab",
        "pages/0_V21_Tempo_Lab.py": "V21_Tempo_Lab",
        "pages/0_Tech100_Second_Impulse.py": "Tech100_Second_Impulse",
        "pages/0_Macro_Release_Lag.py": "Macro_Release_Lag",
        "pages/0_Tech100_Syntese.py": "Tech100_Syntese",
        "pages/0_Mekanisk_Kapitalmanager.py": "Mekanisk_Kapitalmanager",
        "pages/0_Strategy_Lab.py": "Strategy_Lab",
        "pages/0_Live_Sim_Lab.py": "Live_Sim_Lab",
        "pages/0_Cycle_Research.py": "Cycle_Research",
        "pages/10_Skilled_Money.py": "Skilled_Money",
        "pages/11_Energy_Radar.py": "Energy_Radar",
        "pages/9_V2_Technical.py": "V2_Technical",
        "pages/3_News_Context.py": "News_Context",
        "pages/4_Telegram_Flow.py": "Telegram_Flow",
        "pages/8_Macro_Calendar.py": "Macro_Calendar",
        "pages/1_Saxo_OpenAPI.py": "Saxo_OpenAPI",
        "pages/1_Product_Browser.py": "Product_Browser",
        "pages/6_AutoTrader_POC.py": "AutoTrader_POC",
        "pages/Worker_Status.py": "Worker_Status",
        "pages/99_Runtime_Diagnostics.py": "Runtime_Diagnostics",
        "pages/7_Benchmark.py": "Benchmark",
        "pages/7_Forecast_Learning.py": "Forecast_Learning",
        "pages/1_Kjerneflyt.py": "Historisk_motor",
        "pages/2_Direct_Technical.py": "Direct_Technical",
        "pages/5_AI_Market_Assessment.py": "AI_Market_Assessment",
        "pages/2_Signalaggregat.py": "Signalaggregat",
        "pages/Market_State.py": "Market_State",
        "pages/Signal_History.py": "Signal_History",
    }
    actual={p["page"]:p.get("url_path") for p in _all_pages()}
    assert actual==expected
    assert len(actual)==len(_all_pages())
    urls=[p["url_path"] for p in _all_pages() if "url_path" in p]
    assert len(urls)==len(set(urls))


def test_v3_operational_v4_research():
    assert [p["title"] for p in PAGE_GROUPS[""]]==[
        "Oversikt","TradingDesk","Live Chart","AutoTrader V3","Markedsfilter",
        "Signal Studio","Autodesk","Live-Sim Lab"]
    research={p["page"]:p["title"] for p in PAGE_GROUPS["Forskning · PAPER"]}
    assert research["pages/0_AutoTrader_V4.py"]=="Strategiforskning · V4"
    assert "pages/0_Strategy_Lab_V2.py" in research
    assert "pages/7_Forecast_Learning.py" in research
    assert "pages/0_Markedsrytme.py" in {p["page"] for p in PAGE_GROUPS["Analyse"]}
    assert "pages/0_Markedsmodeller.py" in {p["page"] for p in PAGE_GROUPS["Analyse"]}


def test_canonical_analysis_and_connections():
    assert next(p for p in PAGE_GROUPS["Analyse"] if p["title"]=="Teknisk analyse")["page"]=="pages/9_V2_Technical.py"
    assert [p["title"] for p in PAGE_GROUPS["Tilkoblinger"]]==["Saxo","Produktbrowser"]
    assert PAGE_GROUPS["Tilkoblinger"][0]["url_path"]=="Saxo_OpenAPI"


def test_legacy_explicit_and_diagnostics_retained():
    assert all(p["title"].startswith("Legacy · ") for p in PAGE_GROUPS["Legacy"])
    assert {"pages/6_AutoTrader_POC.py","pages/0_Strategy_Lab.py","pages/2_Direct_Technical.py"} <= {p["page"] for p in PAGE_GROUPS["Legacy"]}
    assert {p["page"] for p in PAGE_GROUPS["Utviklerverktøy"]}=={
        "pages/Worker_Status.py","pages/99_Runtime_Diagnostics.py","pages/7_Benchmark.py"}
    assert all(p["page"]!="pages/1_Historical_Event_Lab.py" for p in _all_pages())
