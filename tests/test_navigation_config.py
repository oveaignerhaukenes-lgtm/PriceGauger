from navigation_config import PAGE_GROUPS


def _all_pages():
    return [page for group in PAGE_GROUPS.values() for page in group]


def test_navigation_groups_separate_product_from_developer_surfaces() -> None:
    assert list(PAGE_GROUPS) == [
        "",
        "Analyse",
        "Tilkoblinger og handel",
        "Utviklerverktøy",
        "Verktøy vi vurderer videre",
        "Utviklerverktøy · Legacy",
    ]


def test_overview_is_the_only_default_page() -> None:
    defaults = [page for pages in PAGE_GROUPS.values() for page in pages if page.get("default")]
    assert defaults == [PAGE_GROUPS[""][0]]
    assert defaults[0]["title"] == "Oversikt"


def test_tradingdesk_and_autodesk_are_prominent_top_level_operational_pages() -> None:
    assert [page["title"] for page in PAGE_GROUPS[""]] == ["Oversikt", "TradingDesk", "Live Chart", "Markedsrytme", "Markedsmodeller", "AutoTrader V3", "Signal Studio", "Markedsfilter", "Autodesk", "AutoTrader V4 · Strategier"]
    trading_desk = PAGE_GROUPS[""][1]
    live_chart = PAGE_GROUPS[""][2]
    markedsrytme = PAGE_GROUPS[""][3]
    markedsmodeller = PAGE_GROUPS[""][4]
    autotrader_v3 = PAGE_GROUPS[""][5]
    studio = PAGE_GROUPS[""][6]
    markedsfilter = PAGE_GROUPS[""][7]
    autodesk = PAGE_GROUPS[""][8]
    assert studio["page"] == "pages/0_IC14_Control.py"
    assert studio["url_path"] == "Signal_Studio"
    assert trading_desk["page"] == "pages/0_TradingDesk.py"
    assert trading_desk["url_path"] == "TradingDesk"
    assert live_chart["page"] == "pages/0_Live_Chart.py"
    assert live_chart["url_path"] == "Live_Chart"
    assert markedsrytme["page"] == "pages/0_Markedsrytme.py"
    assert markedsrytme["url_path"] == "Markedsrytme"
    assert markedsmodeller["page"] == "pages/0_Markedsmodeller.py"
    assert markedsmodeller["url_path"] == "Markedsmodeller"
    assert markedsfilter["page"] == "pages/0_Markedsfilter.py"
    assert markedsfilter["url_path"] == "Markedsfilter"
    assert autotrader_v3["page"] == "pages/0_AutoTrader_V3.py"
    assert autotrader_v3["url_path"] == "AutoTrader_V3"
    assert autodesk["page"] == "pages/0_Autodesk.py"
    assert autodesk["url_path"] == "Autodesk"
    v4 = PAGE_GROUPS[""][9]
    assert v4["page"] == "pages/0_AutoTrader_V4.py"
    assert v4["url_path"] == "AutoTrader_V4"
    assert not v4.get("default", False)
    assert not trading_desk.get("default", False)
    assert not autodesk.get("default", False)


def test_product_analysis_menu_uses_canonical_v2_technical_surface() -> None:
    analysis = PAGE_GROUPS["Analyse"]
    technical = next(page for page in analysis if page["title"] == "Teknisk analyse")
    assert technical["page"] == "pages/9_V2_Technical.py"
    assert all(page["page"] != "pages/2_Direct_Technical.py" for page in analysis)


def test_connections_menu_separates_saxo_browser_and_autotrader() -> None:
    trading = PAGE_GROUPS["Tilkoblinger og handel"]
    assert [page["title"] for page in trading] == ["Saxo", "Produktbrowser", "AutoTrader"]
    browser = trading[1]
    assert browser["page"] == "pages/1_Product_Browser.py"
    assert browser["url_path"] == "Product_Browser"


def test_legacy_surfaces_are_visibly_isolated_from_product_groups() -> None:
    product_groups = ("", "Analyse", "Tilkoblinger og handel")
    product_pages = [page for group in product_groups for page in PAGE_GROUPS[group]]
    legacy_pages = PAGE_GROUPS["Utviklerverktøy · Legacy"]
    retired_paths = {
        "pages/1_Kjerneflyt.py", "pages/2_Direct_Technical.py", "pages/5_AI_Market_Assessment.py",
        "pages/2_Signalaggregat.py", "pages/Market_State.py", "pages/Signal_History.py",
    }
    assert retired_paths.isdisjoint({page["page"] for page in product_pages})
    assert retired_paths == {page["page"] for page in legacy_pages}
    assert all(page["title"].startswith("Legacy · ") for page in legacy_pages)



def test_forecast_learning_is_kept_out_of_legacy_for_further_evaluation() -> None:
    candidates = PAGE_GROUPS["Verktøy vi vurderer videre"]
    assert candidates == (
        {"page": "pages/7_Forecast_Learning.py", "title": "Graf/forecast-lab", "icon": "📈", "url_path": "Forecast_Learning"},
    )


def test_active_diagnostics_remain_available_under_developer_tools() -> None:
    developer_paths = {page["page"] for page in PAGE_GROUPS["Utviklerverktøy"]}
    assert developer_paths == {"pages/Worker_Status.py", "pages/99_Runtime_Diagnostics.py", "pages/7_Benchmark.py"}


def test_saxo_callback_route_is_preserved() -> None:
    saxo = next(page for page in _all_pages() if page["title"] == "Saxo")
    assert saxo["url_path"] == "Saxo_OpenAPI"


def test_retired_historical_event_lab_is_absent_from_navigation() -> None:
    pages = _all_pages()
    assert all(page["page"] != "pages/1_Historical_Event_Lab.py" for page in pages)
    assert all(page["title"] != "Historisk hendelsessøk (legacy)" for page in pages)
