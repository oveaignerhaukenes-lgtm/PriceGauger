from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from time import monotonic

import streamlit as st

from autotrader_strategy_catalog_v2 import AUTOTRADER_STRATEGIES_V2
from build_info import render_build_badge
from companion_ui_v2 import render_companion_panel_v2
from indicator_guide_v1 import render_indicator_guide_v1
from realtime_market_data import RealtimeMarketDataStore
from saxo_chart_live import (
    FormingCandle1m,
    FormingCandleStore,
    forming_candle_event_age_seconds,
)
from time_display_v2 import oslo_label
from trading_desk import TIMEFRAME_MINUTES, last_available_window, resample_bars, utc
from trading_desk_chart import OVERLAY_ACTUAL, OVERLAY_NORMALIZED
from trading_desk_indicators import (
    DEFAULT_INDICATORS,
    INDICATOR_MACD,
    INDICATOR_OPTIONS,
    INDICATOR_VWAP,
    INDICATOR_WARMUP_PERIODS,
    calculate_indicators,
    clip_indicators,
)
from trading_desk_v2_context import TradingDeskV2Context, load_trading_desk_contexts_v2
from tradingdesk_workspace_state_v2 import (
    hidden_tradingdesk_markets_v2,
    set_tradingdesk_market_hidden_v2,
    visible_tradingdesk_markets_v2,
)
from tradingdesk_automanage_panel_v2 import (
    render_tradingdesk_automanage_panel_v2,
    render_tradingdesk_automanage_pnl_chart_v2,
)
from tradingdesk_ui.charts.lightweight.adapters import load_lightweight_trade_markers_v1
from tradingdesk_v3_trade_charts_v1 import render_tradingdesk_trade_charts_v1
from tradingdesk_chart_comparison_v1 import align_comparison_bars_v1
from ui_latency_v1 import UiLatency, render_ui_latency_v1
from tradingdesk_ui.charts.lightweight.direct_contract import (
    build_lightweight_direct_live_payload_v1,
    build_lightweight_forming_delta_v1,
)
from tradingdesk_ui.charts.lightweight.live_test_snapshot_v1 import load_live_test_snapshot_v1
from tradingdesk_three_trader_lab_v1 import render_tradingdesk_three_trader_lab_v1
from tradingdesk_ui.charts.lightweight.simple_live_v2 import render_lightweight_simple_live_v2
from tradingdesk_ui.charts.lightweight.toolbar import (
    LIGHTWEIGHT_TIMEFRAMES_V1,
    render_lightweight_timeframe_toolbar_v1,
)
from v2_forecast_visualization import (
    V2_FORECAST_CSS,
    render_v2_forecast_chart,
    render_v2_technical_explanation,
)


V2_ANALYSIS_REFRESH_SECONDS = 60
LIVE_CHART_BASE_REFRESH_SECONDS = 5
LIVE_CANDLE_OVERLAY_REFRESH_SECONDS = 1
TRADINGDESK_CHART_REFRESH_SECONDS = 1
QUICK_TIMEFRAMES = LIGHTWEIGHT_TIMEFRAMES_V1
TIMEFRAME_STATE_KEY = "tradingdesk_timeframe"
AUTO_REFRESH_STATE_KEY = "tradingdesk_auto_refresh"
MARKET_STATE_KEY = "tradingdesk-v2-market"
CONTROLS_WIDTH_STATE_KEY = "tradingdesk-controls-width-pct"
WINDOW_HOURS_STATE_KEY = "tradingdesk-window-hours"
OVERLAY_MODE_STATE_KEY = "tradingdesk-overlay-mode"
OVERLAYS_STATE_KEY = "tradingdesk-overlays"
INDICATORS_STATE_KEY = "tradingdesk-indicators"
CHART_HEIGHT_STATE_KEY = "tradingdesk-chart-height"
PRICE_PANEL_PCT_STATE_KEY = "tradingdesk-price-panel-pct"


st.set_page_config(page_title="TradingDesk · PriceGauger", page_icon="📊", layout="wide")
render_build_badge()
st.markdown(V2_FORECAST_CSS, unsafe_allow_html=True)

st.markdown(
    """
    <style>
    div[data-testid="stMainBlockContainer"], .block-container {
        max-width: 100% !important;
        padding-left: 1.25rem !important;
        padding-right: 1.25rem !important;
    }
    div[data-testid="stPlotlyChart"] .modebar {
        top: .35rem !important;
        right: .35rem !important;
        flex-direction: row !important;
        background: rgba(255,255,255,.94) !important;
        border: 1px solid rgba(17,24,39,.16) !important;
        border-radius: .45rem !important;
        padding: .18rem !important;
    }
    div[data-testid="stPlotlyChart"] .modebar-group {
        display: flex !important;
        flex-direction: row !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

header_left, header_right = st.columns([5, 1])
with header_left:
    st.title("TradingDesk")
    st.caption(
        "V2 cockpit: valgt marked og instrument kommer fra den dynamiske v2-registryen; "
        "forecast, runtime health og TA Analyst følger samme persisterte v2-workspace."
    )
with header_right:
    st.page_link("pages/0_Oversikt.py", label="Til Oversikt", icon="📡")

store = RealtimeMarketDataStore()
forming_store = FormingCandleStore()
workspace_timing = UiLatency()
try:
    baseline_contexts = workspace_timing.call('Last arbeidsområder', load_trading_desk_contexts_v2)
except Exception as exc:
    st.warning(f"TradingDesk kunne ikke lese v2-workspaces: {exc}")
    st.caption("Legacy analyse/forecast brukes ikke som skjult fallback etter v2-cutover.")
    st.stop()
workspace_timing.record(st.session_state, 'TradingDesk · arbeidsområder', Markeder=len(baseline_contexts))

all_markets = tuple(sorted(baseline_contexts))
hidden_markets = hidden_tradingdesk_markets_v2(all_markets)
available_markets = list(visible_tradingdesk_markets_v2(all_markets))
if not available_markets:
    st.info("Alle TradingDesk-markeder er skjult fra arbeidsflaten.")
    for hidden_market in hidden_markets:
        if st.button(f"Gjenopprett {hidden_market}", key=f"td-restore-only:{hidden_market}"):
            set_tradingdesk_market_hidden_v2(hidden_market, False, available_markets=all_markets)
            st.rerun()
    st.stop()

requested_market = str(st.query_params.get("market", "") or "").strip()
if st.session_state.get(MARKET_STATE_KEY) not in available_markets:
    st.session_state[MARKET_STATE_KEY] = (
        requested_market if requested_market in available_markets else available_markets[0]
    )
if st.session_state.get(TIMEFRAME_STATE_KEY) not in TIMEFRAME_MINUTES:
    st.session_state[TIMEFRAME_STATE_KEY] = "5m"
if AUTO_REFRESH_STATE_KEY not in st.session_state:
    st.session_state[AUTO_REFRESH_STATE_KEY] = True
try:
    controls_width_pct = int(st.session_state.get(CONTROLS_WIDTH_STATE_KEY, 30))
except (TypeError, ValueError):
    controls_width_pct = 30
if not 20 <= controls_width_pct <= 40:
    controls_width_pct = 30
st.session_state[CONTROLS_WIDTH_STATE_KEY] = controls_width_pct

if st.session_state.get(WINDOW_HOURS_STATE_KEY) not in {6, 12, 24, 48}:
    st.session_state[WINDOW_HOURS_STATE_KEY] = 24
if st.session_state.get(OVERLAY_MODE_STATE_KEY) not in {OVERLAY_NORMALIZED, OVERLAY_ACTUAL}:
    st.session_state[OVERLAY_MODE_STATE_KEY] = OVERLAY_NORMALIZED
if OVERLAYS_STATE_KEY not in st.session_state or not isinstance(
    st.session_state.get(OVERLAYS_STATE_KEY), (list, tuple)
):
    st.session_state[OVERLAYS_STATE_KEY] = []
if INDICATORS_STATE_KEY not in st.session_state or not isinstance(
    st.session_state.get(INDICATORS_STATE_KEY), (list, tuple)
):
    st.session_state[INDICATORS_STATE_KEY] = list(DEFAULT_INDICATORS)
try:
    persisted_chart_height = int(st.session_state.get(CHART_HEIGHT_STATE_KEY, 780))
except (TypeError, ValueError):
    persisted_chart_height = 780
if not 360 <= persisted_chart_height <= 1200:
    persisted_chart_height = 780
st.session_state[CHART_HEIGHT_STATE_KEY] = persisted_chart_height
try:
    persisted_price_panel_pct = int(st.session_state.get(PRICE_PANEL_PCT_STATE_KEY, 50))
except (TypeError, ValueError):
    persisted_price_panel_pct = 50
if not 40 <= persisted_price_panel_pct <= 65:
    persisted_price_panel_pct = 50
st.session_state[PRICE_PANEL_PCT_STATE_KEY] = persisted_price_panel_pct

timeframe = str(st.session_state[TIMEFRAME_STATE_KEY])


def _persist_market_selection() -> None:
    selected = str(st.session_state.get(MARKET_STATE_KEY, "") or "")
    if selected in available_markets:
        st.query_params["market"] = selected


def _horizon_label(seconds: int) -> str:
    value = int(seconds)
    if value < 3600:
        return f"{value // 60:g}m"
    hours = value / 3600.0
    if abs(hours - 168.0) <= 1e-6:
        return "7d"
    return f"{hours:g}t"


market_title_col, market_select_col, market_action_col = st.columns([3, 2, 1], gap="medium")
with market_select_col:
    market = st.selectbox(
        "Marked",
        available_markets,
        key=MARKET_STATE_KEY,
        on_change=_persist_market_selection,
    )
if str(st.query_params.get("market", "") or "") != market:
    st.query_params["market"] = market
baseline_context = baseline_contexts[market]
with market_title_col:
    st.markdown(f"### {market}")
    st.caption(baseline_context.instrument_label)
with market_action_col:
    st.caption("Marked")
    if st.button("Fjern", key=f"td-hide-market:{market}", width="stretch",
                 help="Skjuler markedet fra TradingDesk/AutoTrader uten å slette canonical data eller historikk."):
        set_tradingdesk_market_hidden_v2(market, True, available_markets=all_markets)
        st.rerun()
    if hidden_markets:
        with st.popover("Skjulte"):
            for hidden_market in hidden_markets:
                if st.button(f"Gjenopprett {hidden_market}", key=f"td-restore:{hidden_market}", width="stretch"):
                    set_tradingdesk_market_hidden_v2(hidden_market, False, available_markets=all_markets)
                    st.rerun()

chart_column, controls_column = st.columns([100 - controls_width_pct, controls_width_pct], gap="medium")

with controls_column:
    st.subheader("Kontroller")
    st.slider(
        "Bredde på kontrollpanel",
        min_value=20,
        max_value=40,
        step=2,
        key=CONTROLS_WIDTH_STATE_KEY,
        help="Andel av TradingDesk-bredden som reserveres til høyre kontrollpanel. Endringen gjelder ved neste rerun.",
    )

    with st.expander("V2 marked / analyse", expanded=True):
        st.caption(f"Analyseinnstillinger for {market}.")
        baseline_view = baseline_context.forecast

        horizons = tuple(sorted(int(value) for value in baseline_view.available_horizons))
        default_horizon = min(horizons, key=lambda value: (abs(value - 4 * 3600), value))
        selected_horizon = st.selectbox(
            "Prognosehorisont",
            horizons,
            index=horizons.index(default_horizon),
            format_func=_horizon_label,
            key=f"tradingdesk-v2-horizon:{market}",
        )
        use_interpreter = st.checkbox(
            "Technical Interpreter",
            value=False,
            disabled=not baseline_view.interpreter_available,
            help=(
                "Komponerer bare fingerprint-matchet cached v2 layer-output."
                if baseline_view.interpreter_available
                else "Ingen kompatibel cached Technical Interpreter-output finnes for dette workspace-snapshotet."
            ),
            key=f"tradingdesk-v2-interpreter:{market}",
        )

        if baseline_context.instrument is None:
            st.warning("Ingen aktiv/subscribed v2-instrumentkilde. Chart og AutoManager er deaktivert for markedet.")

    with st.expander("Graf", expanded=True):
        window_hours = st.selectbox(
            "Vindu",
            [6, 12, 24, 48],
            key=WINDOW_HOURS_STATE_KEY,
            format_func=lambda value: f"{value}t",
        )
        overlay_mode = st.radio(
            "Overlay-akse",
            [OVERLAY_NORMALIZED, OVERLAY_ACTUAL],
            key=OVERLAY_MODE_STATE_KEY,
        )

        overlay_options = [
            item
            for item in available_markets
            if item != market and baseline_contexts[item].instrument is not None
        ]
        safe_overlays = [
            item
            for item in st.session_state.get(OVERLAYS_STATE_KEY, [])
            if item in overlay_options
        ]
        if list(st.session_state.get(OVERLAYS_STATE_KEY, [])) != safe_overlays:
            st.session_state[OVERLAYS_STATE_KEY] = safe_overlays
        overlays = st.multiselect(
            "Sammenlign med",
            overlay_options,
            key=OVERLAYS_STATE_KEY,
        )

    with st.expander("Indikatorer", expanded=True):
        safe_indicators = [
            item
            for item in st.session_state.get(INDICATORS_STATE_KEY, [])
            if item in INDICATOR_OPTIONS
        ]
        if list(st.session_state.get(INDICATORS_STATE_KEY, [])) != safe_indicators:
            st.session_state[INDICATORS_STATE_KEY] = safe_indicators
        indicator_names = st.multiselect(
            "Vis indikatorer",
            list(INDICATOR_OPTIONS),
            key=INDICATORS_STATE_KEY,
            help=(
                "Bollinger/EMA/SMA/VWAP og Swing high/low ligger på prisgrafen. MACD, RSI, Stochastic og ATR får egne paneler. "
                "VWAP er volumvektet over det viste chart-vinduet. Swing-sonene er bekreftede lokale pivoter og er kun en teknisk visualisering."
            ),
        )

        chart_height = st.slider(
            "Total grafhøyde",
            min_value=360,
            max_value=1200,
            step=20,
            key=CHART_HEIGHT_STATE_KEY,
            help="Squash eller strekk hele chart-stacken uten å endre data eller indikatorberegning.",
        )
        price_panel_pct = st.slider(
            "Hovedgrafens andel",
            min_value=40,
            max_value=65,
            step=5,
            key=PRICE_PANEL_PCT_STATE_KEY,
            help="Fordeler mer eller mindre av høyden til candlestick-panelet. Resten deles mellom underpanelene.",
        )

    with st.expander("Status", expanded=False):
        auto_refresh = st.toggle(
            "Autooppdater TradingDesk",
            key=AUTO_REFRESH_STATE_KEY,
            help=(
                "På som standard. Chart, analyse og AutoManager oppdateres uavhengig."
            ),
        )
        if auto_refresh:
            st.caption(
                f"Ett chart-iframe eier canonical bars og forming candle. TradingDesk leser "
                f"forming candle hvert {LIVE_CANDLE_OVERLAY_REFRESH_SECONDS}. sekund; canonical data følger samme chart-runtime. "
                f"V2 workspace/health/TA Analyst oppdateres hvert {V2_ANALYSIS_REFRESH_SECONDS}. sekund."
            )
        else:
            st.caption("Autooppdatering er pauset. Siden oppdateres ved brukerhandling eller nettleser-refresh.")
        st.caption(
            "Chartet og v2-runtime konsumerer canonical 1m-data. Kjent Saxo-forsinkelse vises eksplisitt og regnes ikke som feed-feil når strømmen ellers er konsistent."
        )


def _load_for_timeframe(
    name: str,
    *,
    selected_timeframe: str,
    range_start: datetime,
    range_end: datetime,
    limit: int = 10000,
):
    raw = store.load_range(market=name, start=range_start, end=range_end, limit=limit)
    return resample_bars(raw, timeframe=selected_timeframe)


def _load(name: str, *, range_start: datetime, range_end: datetime, limit: int = 10000):
    return _load_for_timeframe(
        name,
        selected_timeframe=timeframe,
        range_start=range_start,
        range_end=range_end,
        limit=limit,
    )


def _load_active_context() -> TradingDeskV2Context | None:
    try:
        contexts = load_trading_desk_contexts_v2(
            requested_horizons={market: int(selected_horizon)},
            interpreter_by_market={market: bool(use_interpreter)},
        )
    except Exception as exc:
        st.warning(f"Kunne ikke oppdatere v2 TradingDesk-context: {exc}")
        return None
    return contexts.get(market)


def _load_trade_markers() -> tuple:
    try:
        return tuple(load_lightweight_trade_markers_v1(market, manual_only=True))
    except Exception:
        return ()


def _render_v2_analysis(*, include_companion: bool = True) -> None:
    timing = UiLatency()
    context = timing.call('Hent analysegrunnlag', _load_active_context)
    if context is None:
        st.info("V2-workspace er ikke tilgjengelig for valgt marked/horizon.")
        return

    view = context.forecast
    status_label = f"{context.health.status} · {context.health.detail}"
    st.subheader("PriceGauger v2")
    identity = f"market_id {context.market_id}"
    if context.instrument is not None:
        identity += f" · instrument_id {context.instrument.instrument_id} · {context.instrument.provider}:{context.instrument.provider_instrument_id}"
    st.caption(f"{identity} · {view.recipe_label} · snapshot {oslo_label(view.as_of)} · {status_label}")

    chart = render_v2_forecast_chart(view)
    explanation = render_v2_technical_explanation(view)
    st.markdown(
        f'<div class="pg-v2-layout">{chart}{explanation}</div>',
        unsafe_allow_html=True,
    )

    metrics = st.columns(4)
    metrics[0].metric("Retning", view.direction)
    metrics[1].metric("Forventet move", f"{view.expected_return * 100:+.3f}%")
    metrics[2].metric("TA confidence", f"{view.confidence:.0%}")
    metrics[3].metric("Horisont", _horizon_label(view.horizon_seconds))

    if context.health.status != "HEALTHY":
        st.warning(f"V2 analysis health: {context.health.status} · {context.health.detail}")

    if include_companion:
        with timing.phase('Companion'):
            render_companion_panel_v2(view)
    timing.record(st.session_state, 'TradingDesk · analyse')


def _render_v2_analysis_snapshot() -> None:
    """Refresh read-only analysis without recreating companion controls."""
    _render_v2_analysis(include_companion=False)


def _render_companion_workspace() -> None:
    context = _load_active_context()
    if context is not None:
        render_companion_panel_v2(context.forecast)


def _render_live_chart_controls() -> None:
    """Render stable chart controls outside the timed chart fragment."""
    st.subheader("Live chart")
    render_lightweight_timeframe_toolbar_v1(state_key=TIMEFRAME_STATE_KEY)


def _recent_forming_candle(context: TradingDeskV2Context | None):
    if context is None or context.instrument is None:
        return None
    try:
        candidate = forming_store.load(market=market)
    except Exception:
        return None
    if (
        candidate is not None
        and str(candidate.uic) == str(context.instrument.provider_instrument_id)
        and candidate.asset_type == context.instrument.asset_type
        and (forming_candle_event_age_seconds(candidate) or 0.0) <= 8.0
    ):
        return candidate
    return None


def _forming_chart_candle(context: TradingDeskV2Context | None) -> FormingCandle1m | None:
    """Aggregate the fresh 1m presentation candle into the selected chart bucket."""

    candidate = _recent_forming_candle(context)
    if candidate is None:
        return None
    minutes = int(TIMEFRAME_MINUTES[timeframe])
    if minutes <= 1:
        return candidate

    current_at = utc(candidate.bar_time)
    bucket_seconds = minutes * 60
    bucket_epoch = int(current_at.timestamp()) - (int(current_at.timestamp()) % bucket_seconds)
    bucket_at = datetime.fromtimestamp(bucket_epoch, tz=timezone.utc)
    try:
        closed_1m = tuple(
            item
            for item in store.load_range(
                market=market,
                start=bucket_at,
                end=current_at,
                limit=max(4, minutes + 2),
            )
            if bucket_at <= utc(item.bar_time) < current_at
        )
    except Exception:
        closed_1m = ()

    open_price = float(closed_1m[0].open) if closed_1m else float(candidate.open)
    highs = [float(item.high) for item in closed_1m] + [float(candidate.high)]
    lows = [float(item.low) for item in closed_1m] + [float(candidate.low)]
    volumes = [float(item.volume) for item in closed_1m if item.volume is not None]
    if candidate.volume is not None:
        volumes.append(float(candidate.volume))

    return FormingCandle1m(
        market=candidate.market,
        bar_time=bucket_at.isoformat(),
        open=open_price,
        high=max(highs),
        low=min(lows),
        close=float(candidate.close),
        volume=sum(volumes) if volumes else None,
        provider=candidate.provider,
        uic=int(candidate.uic),
        asset_type=candidate.asset_type,
        symbol=candidate.symbol,
        delayed_by_minutes=candidate.delayed_by_minutes,
        source_event_at=candidate.source_event_at,
        updated_at=candidate.updated_at,
    )


def _load_chart_indicators_v1(closed):
    """Calculate selected studies with warmup while keeping VWAP anchored to the visible window."""
    selected = tuple(str(item) for item in indicator_names if str(item) in INDICATOR_OPTIONS)
    if not closed or not selected:
        return None, selected

    minutes = int(TIMEFRAME_MINUTES[timeframe])
    visible_start = utc(closed[0].bar_time)
    visible_end = utc(closed[-1].bar_time)
    # Calendar-time padding is deliberately wider than the nominal 120 periods so
    # exchange closures/weekends still leave enough completed bars for EMA/SMA/MACD.
    warmup_start = visible_start - timedelta(
        minutes=minutes * int(INDICATOR_WARMUP_PERIODS) * 3
    )
    try:
        raw = store.load_range(
            market=market,
            start=warmup_start,
            end=visible_end + timedelta(minutes=minutes),
            limit=20000,
        )
        warmup_bars = resample_bars(raw, timeframe=timeframe)
        technical = calculate_indicators(warmup_bars)
        technical = clip_indicators(
            technical,
            start=closed[0].bar_time,
            end=closed[-1].bar_time,
        )
        if INDICATOR_VWAP in selected:
            # VWAP is intentionally anchored to the visible chart window, not warmup history.
            visible_technical = calculate_indicators(closed)
            technical = replace(technical, vwap=visible_technical.vwap)
        return technical, selected
    except Exception:
        # Indicator presentation must never take down the live candle chart.
        return calculate_indicators(closed), selected


_FULL_CHART_REFRESH_SECONDS = 15.0
_FULL_CHART_CACHE_KEY = "tradingdesk:readonly-full-chart-v1"


_FRAGMENT_REFRESH_FLAG = "tradingdesk:readonly-fragment-refresh-v1"


def _load_standalone_chart_payload():
    """Build studies only on changed closed history/markers/options (or every 15s).

    TradingDesk's 1-second fragment always observes the fresh forming candle.
    A forming-only delta does not recalculate warmup indicators, query HV-MACD
    history, rebuild thousands of JS candle objects or resend marker arrays.
    """
    refresh_only = bool(st.session_state.pop(_FRAGMENT_REFRESH_FLAG, False))
    context = baseline_contexts.get(market)
    if context is None or context.instrument is None:
        return None, (), None
    closed, forming = load_live_test_snapshot_v1(
        market=market, timeframe=timeframe, window_hours=window_hours,
        instrument=context.instrument,
    )
    markers = tuple(_load_trade_markers())
    revision = (
        str(market), str(timeframe), int(window_hours),
        str(context.instrument.provider_instrument_id),
        str(context.instrument.asset_type), closed, markers,
        tuple(str(name) for name in indicator_names), int(chart_height),
        tuple((name, baseline_contexts[name].instrument_id) for name in overlays), overlay_mode,
        float(price_panel_pct), bool(forming is not None),
    )
    cached = st.session_state.get(_FULL_CHART_CACHE_KEY)
    now_tick = monotonic()
    if refresh_only and cached is not None:
        old_revision, full_at, baseline = cached
        if revision == old_revision and 0 <= now_tick - full_at < _FULL_CHART_REFRESH_SECONDS:
            return build_lightweight_forming_delta_v1(
                baseline=baseline, timeframe=timeframe, forming_candle=forming,
            ), closed, forming

    technical, selected_indicators = _load_chart_indicators_v1(closed)
    comparison_bars = dict.fromkeys(overlays, ())
    for name in overlays:
        try:
            comparison_bars[name], _ = load_live_test_snapshot_v1(
                market=name, timeframe=timeframe, window_hours=window_hours,
                instrument=baseline_contexts[name].instrument,
            )
        except Exception:
            if not refresh_only:
                st.caption(f"Sammenligningsdata for {name} er utilgjengelige.")
    if overlays and overlay_mode == OVERLAY_NORMALIZED:
        aligned = align_comparison_bars_v1(market, closed, comparison_bars)
        comparison_bars = {name: aligned.get(name, ()) for name in (market, *overlays)}
        if not aligned and not refresh_only:
            st.caption("Ingen felles ferdig candle for prosentvis sammenligning.")
    payload = build_lightweight_direct_live_payload_v1(
        market=market,
        timeframe=timeframe,
        primary=closed,
        overlays=comparison_bars,
        overlay_mode=overlay_mode,
        indicators=technical,
        indicator_names=selected_indicators,
        indicator_timeframes={INDICATOR_MACD: timeframe},
        chart_height=chart_height,
        price_panel_share=float(price_panel_pct) / 100.0,
        trade_markers=_load_trade_markers(),
        forming_candle=forming,
    )
    payload["drawing_scope"] = f"{context.instrument_id}:{timeframe}"
    payload["signature"] += f"|td-instrument:{context.instrument_id}"
    st.session_state[_FULL_CHART_CACHE_KEY] = (revision, now_tick, payload)
    return payload, closed, forming


def _render_live_chart(*, refresh_only: bool = False) -> None:
    # Keep this integration identical to pages/0_Live_Chart.py. In particular,
    # the visible chart stays outside the fragment and is never remounted on ticks.
    timing = UiLatency()
    st.session_state[_FRAGMENT_REFRESH_FLAG] = bool(refresh_only)
    with timing.phase('Data og grafinnhold'):
        payload, closed, forming = _load_standalone_chart_payload()
    if payload is None:
        if not refresh_only:
            st.info("Live chart venter på eksplisitt aktiv v2-instrumentidentitet.")
        return
    chart_key = f"standalone-live-chart-v1:{market}:{timeframe}"
    with timing.phase('Klargjør grafkomponent'):
        render_lightweight_simple_live_v2(payload, key=chart_key, refresh_only=refresh_only)
    if refresh_only:
        # Markers are loaded on every 1s fragment tick (adapter TTL: 3s).
        # Surface ingestion status rather than silently presenting old arrows.
        try:
            from database import connect, using_postgres
            if using_postgres():
                with connect() as db:
                    rows = db.execute("""
                        SELECT last_success_at, last_error
                        FROM pg_v2_saxo_manual_trade_marker_sync
                        ORDER BY last_success_at DESC NULLS LAST LIMIT 1
                    """).fetchall()
                if rows:
                    latest = rows[0]
                    success = latest["last_success_at"] if isinstance(latest, dict) else latest[0]
                    error = latest["last_error"] if isinstance(latest, dict) else latest[1]
                    if error:
                        st.warning(f"Saxo-handelspiler: synkroniseringsfeil · {error}")
                    else:
                        st.caption(f"Saxo-handelspiler: sist synkronisert {success} · oppdateres automatisk")
                else:
                    st.caption("Saxo-handelspiler: ingen synkroniseringsstatus ennå")
        except Exception:
            pass
        c1, c2, c3 = st.columns(3)
        c1.metric("Lukkede bars", len(closed))
        c2.metric("Forming", "LIVE" if forming is not None else "ingen")
        c3.metric("Refresh", "1 s")
        if forming is not None:
            st.caption(
                f"Saxo forming: {forming.close:g} · source {forming.source_event_at} "
                f"· bucket {forming.bar_time}"
            )
        elif closed:
            st.caption(f"Siste lukkede candle: {closed[-1].close:g} · {closed[-1].bar_time}")
    else:
        st.caption(
            "Live Chart-baseline: canonical closed bars + live forming. "
            "Manuelle Saxo-handler kan vises her. AutoTrader-handler ligger under Handelskart."
        )
    variant = 'første graf' if not refresh_only else ('candle' if payload.get('delta_only') else 'hel oppdatering')
    timing.record(st.session_state, f'TradingDesk · {variant}',
                  Prisstolper=len(closed), Sammenligninger=len(overlays), Indikatorer=len(indicator_names))


@st.fragment(run_every="1000ms")
def _refresh_live_chart_data() -> None:
    """Independent clock, matching the known-good standalone Live Chart page.

    TradingDesk's workspace auto-refresh toggle must not gate market-data ticks.
    """
    _render_live_chart(refresh_only=True)


def _render_automanager_workspace() -> None:
    timing = UiLatency()
    context = timing.call('Hent AutoManager-grunnlag', _load_active_context)
    st.divider()
    header_left, header_right = st.columns([5, 1])
    with header_left:
        st.subheader(f"AutoManager · {market}")
        st.caption(
            "Forvaltning av det valgte canonical produktmandatet. Hver strategi beholder sitt eksplisitte "
            "signalhierarki og sin egen signal-clock; Position Guardian/risk-laget kan fortsatt redusere eller lukke defensivt."
        )
    with header_right:
        st.page_link("pages/6_AutoTrader_POC.py", label="Full AutoTrader", icon="⚙️")
    available_live = " · ".join(item.label for item in AUTOTRADER_STRATEGIES_V2)
    st.caption(f"Tilgjengelige LIVE-strategier: {available_live}")
    st.info(
        "Feltet «LIVE-pilot» under execution viser bare piloter som allerede er aktive. "
        "Selve strategivalget ligger i AutoManager-kortet under åpen posisjon; MTF 30/10/5 er nå et LIVE-kapabelt alternativ der."
    )
    if context is None:
        st.info("AutoManager venter på aktivt v2-workspace.")
        return
    with st.container(border=True):
        with timing.phase('Posisjoner og kontroller'):
            observations = render_tradingdesk_automanage_panel_v2(context, auto_refresh=auto_refresh)
    if st.toggle('Vis AutoManager P/L og historikk', key='tradingdesk:show-manager-history'):
        with timing.phase('PnL og strategivisning'):
            render_tradingdesk_automanage_pnl_chart_v2(
                context, observations=observations, auto_refresh=auto_refresh, include_sim_lab=False,
            )
    timing.record(st.session_state, 'TradingDesk · AutoManager')


with chart_column:
    # Mount the proven Live Chart baseline before any analysis/manager fragments.
    # Other TradingDesk fragments must not precede or own the chart subtree.
    _render_live_chart_controls()
    # The visible Lightweight chart must live outside the timed fragment. A fragment
    # rerun replaces its own elements, which otherwise unmounts the chart every tick.
    _render_live_chart()
    _refresh_live_chart_data()
    render_tradingdesk_trade_charts_v1(baseline_contexts.get(market))
    render_ui_latency_v1(key='tradingdesk')
    if st.toggle("Vis analyse og Companion", key="tradingdesk:show-analysis"):
        st.fragment(run_every=f"{V2_ANALYSIS_REFRESH_SECONDS}s" if auto_refresh else None)(_render_v2_analysis)()
    if st.toggle("Vis AutoManager og posisjoner", key="tradingdesk:show-automanager"):
        _render_automanager_workspace()
    # The historical SIM / Strategy Lab panel was dropped when the live chart
    # moved ahead of all timed fragments. Keep it explicitly opt-in: replaying
    # large windows during initial page load can starve the chart WebSocket.
    st.divider()
    with st.expander("SIM · Strategy Lab og P/L", expanded=False):
        st.caption(
            "Simulering og historisk P/L lastes først når panelet åpnes. "
            "Livegrafens ettsekundsoppdatering er uavhengig."
        )
        if st.toggle(
            "Last SIM-panel",
            key=f"tradingdesk-load-sim:{market}",
            help="Laster historisk simulering separat fra livegrafen.",
        ):
            # SIM replay remains accessible even before a live pilot exists.
            @st.fragment
            def _render_sim_lab_on_demand():
                render_tradingdesk_three_trader_lab_v1(baseline_context)
            _render_sim_lab_on_demand()
            render_tradingdesk_automanage_pnl_chart_v2(
                baseline_context, auto_refresh=False, include_sim_lab=False,
            )
