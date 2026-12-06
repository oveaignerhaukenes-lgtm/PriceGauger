from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter

import streamlit as st
from autotrader_execution_diagnostics_v1 import load_execution_diagnostic_v1
from autotrader_v3_config_v1 import load_autotrader_config_v3
from autotrader_v3_control_plane_v1 import authority_state_v3
from autotrader_v3_execution_policy_v1 import load_execution_policy_v3
from autotrader_v3_instance_controls_ui_v1 import render_v3_instance_controls_v1
from autotrader_v3_instance_inspection_v1 import render_v3_instance_ai_settings_v1
from autotrader_v3_instance_registry_v1 import bootstrap_v3_instances_from_enrollments_v1
from autotrader_v3_live_saxo_v1 import configured_live_pilot_client_v3
from autotrader_v3_order_guard_v1 import pending_order
from autotrader_v3_registry_v1 import strategy_display_label_v3
from autotrader_v3_stop_go_status_v1 import load_v3_stop_go_lights_v1
from autotrader_v3_fleet_pnl_display_v1 import (
    account_currency_v1,broker_open_pnl_for_fleet_v1,
    render_stable_fleet_pnl_html_v1,
)
from autotrader_v3_fleet_status_v1 import load_v3_fleet_status_v1
from time_display_v2 import oslo_label
from ui_latency_v1 import UiLatency, render_ui_latency_v1


def _load_fleet_pnl(instances, timing):
    try:
        broker = timing.call('Saxo-klient', configured_live_pilot_client_v3)
        if broker is None:
            return (), 'Saxo P/L er utilgjengelig.'
        accounts = tuple(timing.call('Saxo-kontoer', broker.accounts))
    except Exception:
        return (), 'Kontolisten fra Saxo kunne ikke leses.'
    names = {str(row.get('AccountId') or '').strip():
             str(row.get('AccountName') or row.get('DisplayName') or '').strip()
             for row in accounts if isinstance(row, dict)}
    rows = []
    for account_id, uic, asset_type, market_name in instances:
        label = f'{names.get(account_id) or account_id} · {market_name}'
        try:
            positions = timing.call('Saxo-posisjoner', broker.net_positions_exact,
                                    account_id=account_id, uic=uic, asset_type=asset_type)
            pnl = broker_open_pnl_for_fleet_v1(
                net_position_rows=positions,
                account_currency=account_currency_v1(accounts, account_id),
            )
        except Exception:
            pnl = None
        rows.append((label, pnl))
    return tuple(rows), None


@st.fragment
def render_v3_fleet_pnl_v1(instances):
    scopes = tuple((str(item.account_id), int(item.uic), str(item.asset_type), str(item.market_name))
                   for item in instances)
    snapshot_key = 'fleet:open-pnl-snapshot'
    snapshot = st.session_state.get(snapshot_key)
    if snapshot is not None and snapshot[0] != scopes:
        st.session_state.pop(snapshot_key)
        snapshot = None

    st.subheader('Åpen P/L fra Saxo')
    if st.button('Hent åpen P/L', key='fleet:open-pnl-fetch'):
        started = perf_counter()
        timing = UiLatency()
        rows, error = _load_fleet_pnl(scopes, timing)
        snapshot = (scopes, rows, error, datetime.now(timezone.utc), perf_counter() - started)
        st.session_state[snapshot_key] = snapshot
        timing.record(st.session_state, 'V3 · hent åpen P/L', Instanser=len(scopes),
                      Utilgjengelige=len(scopes) - sum(pnl is not None for _, pnl in rows))
    if snapshot is None:
        return

    _, rows, error, fetched_at, elapsed = snapshot
    st.caption(f'Hentet {oslo_label(fetched_at)} · Saxo-oppslag tok {elapsed:.2f} s.')
    if error:
        st.warning(error)
        return

    comparable = [{'label': label, 'amount': pnl.amount, 'currency': pnl.currency}
                  for label, pnl in rows if pnl is not None and pnl.unit_verified]
    st.caption('Urealisert beløp i verifisert kontovaluta. Valutaer summeres ikke på tvers.')
    if comparable:
        st.markdown(render_stable_fleet_pnl_html_v1(comparable), unsafe_allow_html=True)
    for label, pnl in rows:
        if pnl is None:
            st.write(f'{label} · P/L utilgjengelig')
        elif not pnl.unit_verified:
            st.write(f'{label} · {pnl.amount:+.2f} · uavklart enhet')


@st.fragment
def _render_instance_management_v1(item):
    timing = UiLatency()
    is_open = st.toggle('Administrer instansen', key=f'fleet:manage:{item.instance_id}')
    if is_open:
        with timing.phase('Administrasjonspanel'):
            render_v3_instance_controls_v1(item, key_prefix='fleet')
            render_v3_instance_ai_settings_v1(item,key_prefix='fleet')
        timing.record(st.session_state, 'V3 · ett administrasjonspanel', Instanser=1)
    else:
        # The shared controls display the same exact-scope guard when open.
        try:
            pending = timing.call('Ordrelås', pending_order, account_id=item.account_id,
                                  uic=int(item.uic), asset_type=item.asset_type)
        except Exception:
            st.warning('Ordrelåsstatus er utilgjengelig.')
        else:
            if pending:
                st.warning(f"Uavklart ordrelås: {pending.get('state') or 'UNKNOWN'}. "
                           'Åpne administrasjon for ordrekontroll.')
    return is_open


def render_v3_fleet_management_v1():
    timing = UiLatency()
    st.button('Oppdater oversikten', key='fleet:refresh-overview',
              help='Hent ny status og ordrediagnostikk for alle instansene.')
    instances = timing.call('Instansregister', bootstrap_v3_instances_from_enrollments_v1)
    if not instances: st.info('Ingen V3-instanser finnes ennå.'); return
    runtime, counts = timing.call('Workerstatus og handler', load_v3_fleet_status_v1,
                                  (item.instance_id for item in instances))
    rows = []
    for item in instances:
        config = timing.call('Konfigurasjon, rammer og fullmakter', load_autotrader_config_v3, item.instance_id)
        policy = timing.call('Konfigurasjon, rammer og fullmakter', load_execution_policy_v3, item.instance_id)
        auth = timing.call('Konfigurasjon, rammer og fullmakter', authority_state_v3, item.instance_id)
        status, detail = runtime[item.instance_id]
        rows.append((item,config,policy,auth,status,detail,counts[item.instance_id]))
    gate_lights=timing.call('Filterstatus', load_v3_stop_go_lights_v1, tuple(
        (r[0].instance_id,r[1].strategy_key,r[3].live_armed) for r in rows))
    st.caption('Handler 24t inkluderer eventuelle tidligere strategier.')
    st.caption('🟢 KJØR / 🔴 STOPP: innganger tillatt/pauset. ⚪ AV/UKJENT: inaktiv/uavklart.')
    total_count = '—' if any(count is None for count in counts.values()) else sum(counts.values())
    m=st.columns(4); m[0].metric('Instanser',len(rows)); m[1].metric('LIVE',sum(r[3].live_armed for r in rows)); m[2].metric('SIM',sum(r[3].sim_armed for r in rows)); m[3].metric('Handler 24t',total_count)
    open_controls = 0
    for item,config,policy,auth,status,detail,count in rows:
        with st.container(border=True):
            active_label=strategy_display_label_v3(config.strategy_key,config.timeframe,config.regime_timeframe)
            # Streamlit st.metric truncates values with CSS ellipsis in narrow
            # columns. Strategy labels (R/S timeframes and variants) must be
            # readable in full, even on mobile; render in a separate full-width
            # text row instead of squeezing them into a metric value.
            c=st.columns([3,1,1])
            c[0].markdown(f'### {item.account_id} · {item.market_name}')
            c[1].metric('LIVE','ON' if auth.live_armed else 'OFF')
            c[2].metric('Handler 24t','—' if count is None else count)
            light=gate_lights[item.instance_id]
            st.markdown(f'**Strategi:** {light.symbol} {active_label} · **{light.label}**')
            st.caption(light.detail)
            with st.expander('Tekniske detaljer',expanded=False):
                st.caption(f'V3 {item.instance_id[:8]} · konto {item.account_id} · UIC {item.uic} · {item.asset_type} · instrument {item.instrument_id}')
            cap=f'{policy.max_notional_nok:,.0f} NOK' if policy else 'ikke satt'; st.caption(f'{status} · {detail} · modifikatorer {", ".join(config.modifiers) or "ingen"} · ramme {cap}')
            try:
                d=timing.call('Ordrediagnostikk', load_execution_diagnostic_v1,
                              account_id=item.account_id,uic=int(item.uic),asset_type=item.asset_type,
                              owner_key=item.instance_id,engine_id='V3')
                if d.request_state: st.caption(f'Execution: {d.request_state} · {d.request_detail or ""}')
            except Exception: pass
            with timing.phase('Instanspaneler og ordrelåser'):
                open_controls += int(bool(_render_instance_management_v1(item)))
    timing.record(st.session_state, 'V3 · administrasjon' if open_controls else 'V3 · oversikt',
                  Instanser=len(instances), Åpne_paneler=open_controls)
    render_v3_fleet_pnl_v1(instances)
    render_ui_latency_v1(key='v3')

def render_autotrader_v3_fleet_preview(rows):
    st.subheader('AutoTrader v3 · Fleet')
    for row in rows:
        with st.container(border=True): st.markdown(row.truth_line)

__all__=['render_v3_fleet_management_v1','render_autotrader_v3_fleet_preview']
