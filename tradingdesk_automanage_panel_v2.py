from __future__ import annotations
import streamlit as st
from autotrader_pnl_comparison_v2 import load_automanager_pnl_comparison_v2
from autotrader_strategy_enrollment_v2 import EXECUTION_MODE_LIVE
from autotrader_v3_instance_controls_ui_v1 import render_v3_instance_controls_v1
from autotrader_v3_instance_inspection_v1 import render_v3_instance_ai_settings_v1
from autotrader_v3_instance_registry_v1 import bootstrap_v3_instances_from_enrollments_v1
from autotrader_v3_multi_account_ui_v1 import render_v3_instance_creator_v1
from autotrader_v3_order_guard_v1 import pending_order
from database import using_postgres
from trading_desk_v2_context import TradingDeskV2Context
from tradingdesk_automanage_activity_ui_v2 import render_automanager_activity_log_v2
from tradingdesk_automanage_read_model_v2 import AutoManagePanelSnapshotV2,pnl_enrollments_for_context_v2
from tradingdesk_automanager_close_control_v1 import render_close_position_control_v1
from tradingdesk_automanager_simple_v1 import render_tradingdesk_automanager_simple_v1
from tradingdesk_chart_trade_controls_v1 import render_tradingdesk_chart_trade_controls_v1
from tradingdesk_hybrid_lab_v1 import render_tradingdesk_hybrid_lab_v1
from tradingdesk_macd_supervisor_lab_v1 import render_tradingdesk_macd_supervisor_lab_v1
from tradingdesk_pilot_status_panel_v1 import render_tradingdesk_pilot_status_panel_v1
from tradingdesk_storage_audit_v1 import render_tradingdesk_storage_audit_v1
from tradingdesk_strategy_scoreboard_v1 import render_tradingdesk_strategy_scoreboard_v1
from tradingdesk_three_trader_lab_v1 import render_tradingdesk_three_trader_lab_v1
from tradingdesk_ui.charts.lightweight.pnl_strategy_lab_simple_v5 import (
    render_strategy_lab_pnl_v5 as render_strategy_lab_pnl_v1,
)
from tradingdesk_ui.charts.navigation_sync import render_tradingdesk_navigation_sync_v1
from tradingdesk_ui.charts.responsive_runtime import render_tradingdesk_responsive_runtime_v1
from ui_latency_v1 import UiLatency

@st.fragment
def _render_v3_controls_for_market_v1(context:TradingDeskV2Context):
    timing = UiLatency()
    expected_instrument_id=context.instrument_id
    st.divider(); st.markdown("**V3 · AutoTrader**")
    render_v3_instance_creator_v1(
        key_prefix=f"td-v3-create:{context.market_id}",
        preferred_market_id=context.market_id,
        preferred_instrument_id=expected_instrument_id,
    )
    try: instances=tuple(
        i for i in bootstrap_v3_instances_from_enrollments_v1()
        if i.enabled and int(i.market_id)==int(context.market_id)
        and (expected_instrument_id is None or int(i.instrument_id)==int(expected_instrument_id))
    )
    except Exception as exc: st.caption(f"V3-instanskontroll venter: {exc}"); return
    if not instances:
        st.caption("Ingen V3-instans er knyttet til dette markedet ennå. Bruk + for å opprette én direkte her.")
        return
    st.markdown("**Valgt autotrader-instans**")
    st.caption("Strategi, periode, options og eksponering lagres på selve instansen og deles med fleet-visningen.")
    by_id={i.instance_id:i for i in instances}; selected=st.selectbox("Autotrader-instans",tuple(by_id),format_func=lambda k:f"{by_id[k].market_name} · konto {by_id[k].account_id} · UIC {by_id[k].uic}",key=f"td-v3-instance:{context.market_id}")
    show_controls = st.toggle('Administrer valgt V3-instans', key=f'td-v3-manage:{selected}')
    if show_controls:
        with st.container(border=True), timing.phase('V3-innstillinger'):
            render_v3_instance_controls_v1(by_id[selected],key_prefix="tradingdesk")
            render_v3_instance_ai_settings_v1(by_id[selected],key_prefix="tradingdesk")
    else:
        instance = by_id[selected]
        try:
            pending = timing.call('Ordrelås', pending_order, account_id=str(instance.account_id),
                                  uic=int(instance.uic), asset_type=str(instance.asset_type))
        except Exception:
            st.warning('Ordrelåsstatus er utilgjengelig.')
        else:
            if pending:
                st.warning(f"Uavklart ordrelås: {pending.get('state') or 'UNKNOWN'}. "
                           'Åpne administrasjon for ordrekontroll.')
    timing.record(st.session_state, 'AutoManager · V3-instans', Administrasjon=int(show_controls))

def render_tradingdesk_automanage_panel_v2(context:TradingDeskV2Context,*,auto_refresh:bool=True)->tuple|None:
    render_tradingdesk_responsive_runtime_v1(); render_tradingdesk_navigation_sync_v1()
    @st.fragment(run_every="10s" if auto_refresh else None)
    def _automanager_fragment_v2():
        timing = UiLatency()
        with timing.phase('Konto, posisjoner og motorpaneler'):
            observations = render_tradingdesk_automanager_simple_v1(context)
        selected_account = st.session_state.get(f"td-active-account:{context.market_id}")
        with timing.phase('Lukkekontroll'):
            render_close_position_control_v1(context, observations=observations, account_id=selected_account)
        with timing.phase('Kjøp/salg i grafen'):
            render_tradingdesk_chart_trade_controls_v1(context, observations=observations, account_id=selected_account)
        with timing.phase('Pilotstatus'):
            render_tradingdesk_pilot_status_panel_v1(context, observations=observations, account_id=selected_account)
        timing.record(st.session_state, 'AutoManager · handelskontroller', Posisjoner=len(observations or ()))
        return observations
    observations=_automanager_fragment_v2(); _render_v3_controls_for_market_v1(context); return observations

def render_tradingdesk_automanage_pnl_chart_v2(context:TradingDeskV2Context,*,observations:tuple|None=None,auto_refresh:bool=True,include_sim_lab:bool=True)->None:
    @st.fragment(run_every="60s" if auto_refresh else None)
    def _pnl_fragment_v2():
        if not using_postgres():return
        try: enrollments,historical_fallback=pnl_enrollments_for_context_v2(context)
        except Exception as exc: st.caption(f"P/L-grafen venter: {exc}"); return
        if not enrollments: st.caption("P/L-graf: ingen AutoManager-pilot finnes ennå for dette markedet."); return
        groups={}
        for enrollment in enrollments:
            key=(enrollment.account_id,int(enrollment.uic),enrollment.asset_type,int(enrollment.instrument_id)); groups.setdefault(key,[]).append(enrollment)
        st.divider(); st.markdown("**P/L · benchmark og Strategy Lab**")
        if historical_fallback: st.caption("Viser siste AutoManager-pilot som historikk. Ingen aktiv execution-authority gjenopprettes av grafen.")
        for key,group in groups.items():
            try: comparison=load_automanager_pnl_comparison_v2(tuple(group))
            except Exception as exc: st.caption(f"UIC {key[1]} · P/L-sammenligning venter: {exc}"); continue
            if len(groups)>1:st.caption(f"UIC {key[1]} · {key[2]}")
            render_strategy_lab_pnl_v1(comparison,key=f"td-strategy-lab-lw:{key[0]}:{key[1]}:{key[2]}:{key[3]}")
            live=next((i for i in group if i.execution_mode==EXECUTION_MODE_LIVE),None)
            if live is not None and live.enabled:render_automanager_activity_log_v2(live,observations=observations)
            elif live is not None:st.caption("Denne pilotens P/L-logg er historisk; AutoManager er ikke aktivert av denne visningen.")
        if include_sim_lab: render_tradingdesk_three_trader_lab_v1(context)
        if st.toggle("Vis utvidede analyselaboratorier",key=f"tradingdesk-extended-labs:{context.instrument_id}"):
            render_tradingdesk_macd_supervisor_lab_v1(context); render_tradingdesk_strategy_scoreboard_v1(context); render_tradingdesk_hybrid_lab_v1(context); render_tradingdesk_storage_audit_v1()
    return _pnl_fragment_v2()

__all__=["AutoManagePanelSnapshotV2","render_tradingdesk_automanage_panel_v2","render_tradingdesk_automanage_pnl_chart_v2"]
