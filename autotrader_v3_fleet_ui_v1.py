from __future__ import annotations

import streamlit as st
from autotrader_execution_diagnostics_v1 import load_execution_diagnostic_v1
from autotrader_v3_config_v1 import load_autotrader_config_v3
from autotrader_v3_control_plane_v1 import authority_state_v3
from autotrader_v3_execution_policy_v1 import load_execution_policy_v3
from autotrader_v3_instance_controls_ui_v1 import render_v3_instance_controls_v1
from autotrader_v3_instance_inspection_v1 import render_v3_instance_inspection_v1
from autotrader_v3_instance_registry_v1 import bootstrap_v3_instances_from_enrollments_v1
from autotrader_v3_live_saxo_v1 import configured_live_pilot_client_v3
from autotrader_v3_order_guard_v1 import pending_order
from autotrader_v3_registry_v1 import strategy_display_label_v3
from autotrader_v3_stop_go_status_v1 import load_v3_stop_go_lights_v1
from autotrader_v3_fleet_pnl_display_v1 import (
    account_currency_v1,broker_open_pnl_for_fleet_v1,
    render_stable_fleet_pnl_html_v1,
)
from database import connect


def _runtime(instance_id):
    try:
        with connect() as db: row=db.execute('SELECT status,detail,updated_at FROM autotrader_v3_live_runtime_state WHERE trader_id=?',(instance_id,)).fetchone()
        if row is None:return ('NO HEARTBEAT','',None)
        g=lambda k,n:row[k] if isinstance(row,dict) else row[n]; return str(g('status',0)),str(g('detail',1) or ''),g('updated_at',2)
    except Exception as exc:return ('UNKNOWN',str(exc),None)

def _event_count(instance_id):
    try:
        with connect() as db: row=db.execute("SELECT count(*) AS n FROM autotrader_v3_execution_events WHERE instance_id=? AND executed_at>=now()-INTERVAL '24 hours'",(instance_id,)).fetchone()
        return int(row['n'] if isinstance(row,dict) else row[0])
    except Exception:return 0

def render_v3_fleet_management_v1():
    instances=bootstrap_v3_instances_from_enrollments_v1()
    if not instances: st.info('Ingen V3-instanser finnes ennå.'); return
    broker=configured_live_pilot_client_v3(); rows=[]; account_names={}; broker_accounts=()
    if broker:
        try:
            broker_accounts=tuple(broker.accounts())
            for row in broker_accounts:
                if isinstance(row,dict):
                    aid=str(row.get('AccountId') or '').strip()
                    if aid:account_names[aid]=str(row.get('AccountName') or row.get('DisplayName') or '').strip()
        except Exception: pass
    for item in instances:
        config=load_autotrader_config_v3(item.instance_id); policy=load_execution_policy_v3(item.instance_id); auth=authority_state_v3(item.instance_id); status,detail,updated=_runtime(item.instance_id)
        try:
            if broker is None:
                pnl=None
            else:
                # One exact Saxo account/product BBO-independent broker call.
                # Never claim a percent or a monetary currency when Saxo
                # returned only unlabelled dynamic/price-inferred P/L.
                positions=broker.net_positions_exact(
                    account_id=item.account_id,uic=item.uic,
                    asset_type=item.asset_type)
                pnl=broker_open_pnl_for_fleet_v1(
                    net_position_rows=positions,
                    account_currency=account_currency_v1(
                        broker_accounts,item.account_id))
        except Exception:
            pnl=None
        rows.append((item,config,policy,auth,status,detail,updated,pnl,_event_count(item.instance_id)))
    gate_lights=load_v3_stop_go_lights_v1(tuple(
        (r[0].instance_id,r[1].strategy_key,r[3].live_armed) for r in rows))
    st.caption('Handler 24t inkluderer eventuelle tidligere strategier.')
    st.caption('🟢 KJØR / 🔴 STOPP: innganger tillatt/pauset. ⚪ AV/UKJENT: inaktiv/uavklart.')
    m=st.columns(4); m[0].metric('Instanser',len(rows)); m[1].metric('LIVE',sum(r[3].live_armed for r in rows)); m[2].metric('SIM',sum(r[3].sim_armed for r in rows)); m[3].metric('Handler 24t',sum(r[8] for r in rows))
    comparable=[
        {'label':f'{account_names.get(r[0].account_id) or r[0].account_id} · {r[0].market_name}',
         'amount':r[7].amount,'currency':r[7].currency}
        for r in rows if r[7] is not None and r[7].unit_verified
    ]
    unverified=sum(r[7] is not None and not r[7].unit_verified for r in rows)
    st.markdown('**Åpen P/L per konto og instrument · beløp, ikke prosent**')
    if comparable:
        # Static DOM instead of st.bar_chart/Vega canvas; stable while
        # scrolling on mobile. Positive and negative bars diverge from zero.
        st.markdown(render_stable_fleet_pnl_html_v1(comparable),
                    unsafe_allow_html=True)
    else:
        st.info('Ingen åpen P/L med verifisert valuta å sammenligne.')
    st.caption('P/L er urealisert, i verifisert kontovaluta; valutaer summeres ikke på tvers.')
    if unverified:
        st.caption(f'{unverified} instans(er) har P/L med uavklart enhet '
                   'og er utelatt fra beløpsdiagrammet; kontokortet viser råverdien.')
    for item,config,policy,auth,status,detail,updated,pnl,count in rows:
        with st.container(border=True):
            account_name=account_names.get(item.account_id,''); account_title=account_name or item.account_id
            active_label=strategy_display_label_v3(config.strategy_key,config.timeframe,config.regime_timeframe)
            # Streamlit st.metric truncates values with CSS ellipsis in narrow
            # columns. Strategy labels (R/S timeframes and variants) must be
            # readable in full, even on mobile; render in a separate full-width
            # text row instead of squeezing them into a metric value.
            c=st.columns([2,1,1,1])
            c[0].markdown(f'### {account_title} · {item.market_name}')
            c[1].metric('LIVE','ON' if auth.live_armed else 'OFF')
            c[2].metric('Åpen P/L','—' if pnl is None
                        else f'{pnl.amount:+.2f} {pnl.unit_label}')
            c[3].metric('Handler 24t',count)
            light=gate_lights[item.instance_id]
            st.markdown(f'**Strategi:** {light.symbol} {active_label} · **{light.label}**')
            st.caption(light.detail)
            with st.expander('Tekniske detaljer',expanded=False):
                st.caption(f'V3 {item.instance_id[:8]} · konto {item.account_id} · UIC {item.uic} · {item.asset_type} · instrument {item.instrument_id}')
            cap=f'{policy.max_notional_nok:,.0f} NOK' if policy else 'ikke satt'; st.caption(f'{status} · {detail} · modifikatorer {", ".join(config.modifiers) or "ingen"} · ramme {cap}')
            try:
                d=load_execution_diagnostic_v1(account_id=item.account_id,uic=int(item.uic),asset_type=item.asset_type,owner_key=item.instance_id,engine_id='V3')
                if d.request_state: st.caption(f'Execution: {d.request_state} · {d.request_detail or ""}')
            except Exception: pass
            # Always available under each instance, but no DB/chart load until toggled.
            render_v3_instance_inspection_v1(item,key_prefix='fleet')
            if st.toggle('Administrer instansen', key=f'fleet:manage:{item.instance_id}'):
                render_v3_instance_controls_v1(item, key_prefix='fleet')
            else:
                # The administration panel shows this same exact-scope guard
                # when open. Keep the warning visible without loading the panel.
                try:
                    pending = pending_order(account_id=item.account_id, uic=int(item.uic),
                                            asset_type=item.asset_type)
                except Exception:
                    st.warning('Ordrelåsstatus er utilgjengelig.')
                else:
                    if pending:
                        st.warning(f"Uavklart ordrelås: {pending.get('state') or 'UNKNOWN'}. "
                                   'Åpne administrasjon for ordrekontroll.')

def render_autotrader_v3_fleet_preview(rows):
    st.subheader('AutoTrader v3 · Fleet')
    for row in rows:
        with st.container(border=True): st.markdown(row.truth_line)

__all__=['render_v3_fleet_management_v1','render_autotrader_v3_fleet_preview']
