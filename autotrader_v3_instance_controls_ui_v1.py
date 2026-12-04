from __future__ import annotations

"""One canonical UI surface for editing one V3 instance.

TradingDesk and fleet management render this same component. Durable config/policy is
owned by the engine instance, never by either page.
"""
import streamlit as st
from html import escape
from autotrader_v3_config_v1 import AutoTraderConfigV3,load_autotrader_config_v3,save_autotrader_config_v3
from autotrader_v3_ai_live_presets_v1 import (
    AI_LIVE_PRESETS_V3,PRESETS_BY_KEY_V3,initial_selector_key_v3,
    resolve_selector_draft_v3,ai_preset_selected_v3,
)
from autotrader_v3_instance_binding_v1 import remove_unarmed_v3_instance_v1
from autotrader_v3_control_plane_v1 import authority_state_v3,set_live_enabled_v3
from autotrader_v3_execution_policy_v1 import ExecutionPolicyV3,load_execution_policy_v3,save_execution_policy_v3
from autotrader_v3_cost_guard_v1 import assess_transaction_cost_v3
from autotrader_v3_whipsaw_live_v1 import is_whipsaw_live_approved_v3,set_whipsaw_live_approval_v3
from autotrader_v3_modifier_audit_v1 import (
    load_modifier_live_events_v3,record_modifier_selection_changes_v3,
    sorted_modifiers_by_last_change_v3,load_exact_reconciled_executions_v3,
)
from autotrader_v3_live_saxo_v1 import configured_live_pilot_client_v3
from autotrader_v3_live_truth_v1 import inventory_label_v1,load_v3_live_truth_v1
from autotrader_v3_registry_v1 import (
    CONTROL_MODES_V3, MODIFIERS_V3, REGIME_STRATEGIES_V3, REGIME_TIMEFRAMES_V3, SPLIT_CLOCK_STRATEGIES_V3, STRATEGIES_V3, TIMEFRAMES_V3,
    LIVE_CONTROL_MODES_V3, LIVE_MODIFIERS_V3, LIVE_TIMEFRAMES_V3,
    live_config_issues_v3, sim_config_issues_v3, strategy_display_label_v3,
)


RHYTHM_1M_CATALOG_KEYS_V3 = frozenset((
    'macd-stoch-rhythm-build', 'rhythm-trend-1',
    'rhythm-build-fractal', 'rhythm-trend-fractal',
    'precross-price-1m-macd2m', 'histogram-price-1m-macd2m',
))
RHYTHM_R15_CATALOG_KEYS_V3 = frozenset((
    'rhythm-trend-1', 'rhythm-trend-fractal',
))


def _rhythm_selection_defaults_v3(previous_strategy: str, selected_strategy: str) -> dict[str, str]:
    """On an explicit strategy switch, propose valid periods without mutating saved config."""
    if previous_strategy == selected_strategy:
        return {}
    if selected_strategy in ('macd-stoch-v21-r-long-flat-v2',
                             'macd-stoch-v21-r-short-flat-v2'):
        return {'timeframe': '1m', 'regime_timeframe': '15m', 'exit_timeframe': '2m'}
    if selected_strategy in ('macd-stoch-v21-r-long-flat-v3',
                             'macd-stoch-v21-r-short-flat-v3'):
        return {'timeframe': '1m', 'regime_timeframe': '10m', 'exit_timeframe': '2m'}
    if selected_strategy in SPLIT_CLOCK_STRATEGIES_V3:
        return {'timeframe': '1m', 'regime_timeframe': '30m', 'exit_timeframe': '2m'}
    if selected_strategy not in RHYTHM_1M_CATALOG_KEYS_V3:
        return {}
    selected = {'timeframe': '1m'}
    if selected_strategy in RHYTHM_R15_CATALOG_KEYS_V3:
        selected['regime_timeframe'] = '15m'
    return selected


def _instance_save_blocked_v3(*, live_armed: bool, sim_armed: bool,
                               live_issues, sim_issues) -> bool:
    """SIM-only limitations cannot prevent saving an otherwise LIVE-valid config.

    If SIM is armed with an incompatible config it is independently denied by
    the SIM worker; this never authorizes an unsupported LIVE configuration.
    """
    return bool((live_armed and live_issues) or
                (sim_armed and sim_issues and live_issues))


@st.cache_data(ttl=30,show_spinner=False)
def _account_name_cached_v3(account_id:str)->str:
    broker=configured_live_pilot_client_v3()
    if broker is None:
        return ""
    try:
        for row in broker.accounts():
            if not isinstance(row,dict):
                continue
            if str(row.get("AccountId") or "").strip()==str(account_id).strip():
                return str(row.get("AccountName") or row.get("DisplayName") or "").strip()
    except Exception:
        return ""
    return ""


@st.cache_data(ttl=30,show_spinner=False)
def _cost_guard_cached_v3(account_id:str,market_name:str,uic:int,asset_type:str):
    broker=configured_live_pilot_client_v3()
    return assess_transaction_cost_v3(
        broker=broker,
        account_id=account_id,
        market_name=market_name,
        uic=int(uic),
        asset_type=asset_type,
    )


def _render_cost_guard_v3(assessment):
    max_cost=assessment.max_total_cost_pct
    commission=max(
        value for value in (assessment.long_commission,assessment.short_commission)
        if value is not None
    ) if any(value is not None for value in (assessment.long_commission,assessment.short_commission)) else None
    extra=[]
    if commission is not None:
        extra.append(f'maks kurtasje {commission:,.2f} {assessment.commission_currency or ""}'.strip())
    if max_cost is not None:
        extra.append(f'inn/ut {max_cost:.2f}%')
    text='Kostnadssjekk: '+assessment.detail
    if extra:
        text += ' · ' + ' · '.join(extra)
    if assessment.severity=='GREEN':
        st.success(text)
    elif assessment.severity=='YELLOW':
        st.warning(text)
    else:
        st.error(text)
    if assessment.assumptions:
        st.caption('Saxo cost assumptions: '+', '.join(assessment.assumptions))


@st.dialog("Modifikatorlogg", width="large")
def _show_modifier_log_v3(*,trader_id:str,modifier_key:str,modifier_label:str,
                          account_id:str,uic:int,asset_type:str):
    """Read database only after an explicit logbook-icon click.

    Streamlit popovers eagerly render their children on every rerun even
    when collapsed. A dialog triggered by a button avoids 12 modifier
    history scans and 12 exact-fill scans per ordinary controls rerun.
    None of these reads can authorize or submit a Saxo order.
    """
    st.markdown(f"**{modifier_label}**")
    st.caption("Vurdering og ønsket posisjonsmål er ikke bekreftede Saxo-handler.")
    try:
        events=load_modifier_live_events_v3(
            trader_id=trader_id,modifier_key=modifier_key,limit=30)
    except Exception as exc:
        st.error("Modifikatorloggen er utilgjengelig: "+type(exc).__name__)
        events=()
    if events:
        st.dataframe(events,use_container_width=True,hide_index=True)
    else:
        st.caption("Ingen registrerte statusendringer ennå. "
                   "Det betyr ikke at modifikatoren aldri har kjørt.")
    st.markdown("**Bekreftede Saxo-utførelser**")
    st.caption("Samme instans/konto/instrument. "
               "Ikke automatisk tilskrevet modifikatoren; sammenlign tidspunktene.")
    try:
        fills=load_exact_reconciled_executions_v3(
            trader_id=trader_id,account_id=account_id,
            uic=int(uic),asset_type=asset_type,limit=12)
        if fills:
            st.dataframe(fills,hide_index=True,use_container_width=True)
        else:
            st.caption("Ingen avstemte handler funnet.")
    except Exception as exc:
        st.caption("Saxo-utførelsesloggen er utilgjengelig: "+type(exc).__name__)


def render_v3_instance_controls_v1(instance,*,key_prefix:str='v3-instance'):
    trader_id=str(instance.instance_id); config=load_autotrader_config_v3(trader_id); policy=load_execution_policy_v3(trader_id); authority=authority_state_v3(trader_id)
    account_name=_account_name_cached_v3(str(instance.account_id))
    account_title=account_name or str(instance.account_id)
    active_label=strategy_display_label_v3(config.strategy_key,config.timeframe,config.regime_timeframe,config.exit_timeframe)
    st.markdown(f'### {account_title} · {instance.market_name}')
    st.caption(
        f'Aktiv nå: {active_label} · konto {instance.account_id} · UIC {instance.uic} · '
        f'V3 {trader_id[:8]} · {instance.asset_type} · instrument {instance.instrument_id}'
    )
    truth=load_v3_live_truth_v1(
        instance_id=trader_id,account_id=str(instance.account_id),
        uic=int(instance.uic),asset_type=str(instance.asset_type))
    st.markdown('**LIVE-tilstand · sist lagret, kun lesing**')
    cap_label=f'{policy.max_notional_nok:,.0f} NOK' if policy else 'ikke satt'
    st.caption(
        f'Worker: {truth.status} · faktisk {inventory_label_v1(truth.actual)} · '
        f'mål {inventory_label_v1(truth.target)} · '
        f'kapitalramme {cap_label}'
        + (f' · oppdatert {truth.updated_at}' if truth.updated_at else ' · heartbeat mangler')
    )
    if truth.status.upper()=='BLOCKED' or 'grense' in truth.reason.casefold():
        st.warning(truth.reason + (f' · {truth.detail}' if truth.detail else ''))
    else:
        st.caption(truth.reason + (f' · {truth.detail}' if truth.detail else ''))
    st.caption('Siste bekreftede handel: '+(truth.last_execution or 'ingen tilgjengelig i eventloggen'))
    st.caption('Tallene er forrige worker-heartbeat, ikke en sanntids-Saxo-posisjonsforespørsel.')
    with st.expander('Stopp/kjør-filter · manuell nødstopp',expanded=False):
        from autotrader_v3_trade_filter_v1 import (
            load_trade_filter_v1,set_trade_filter_v1,
        )
        try:
            filter_state=load_trade_filter_v1(
                instance_id=trader_id,strategy_key=config.strategy_key)
            st.write('🔴 STOPP' if filter_state.mode=='STOP' else '🟢 KJØR')
            st.caption('STOPP sperrer alle nye OPEN/ADD for denne strategien, '
                       'også når ordren allerede er under Saxo precheck. '
                       'Nødvendige CLOSE/REDUCE og eksisterende risikovern beholdes. '
                       'Ordre som allerede er sendt til Saxo, kanselleres ikke. '
                       'Regimefilterets egne BULL/BEAR/SIDEWAYS-valg finnes rett nedenfor.')
            confirmed=st.checkbox(
                'Jeg bekrefter at jeg vil endre dette LIVE-filteret',
                key=f'{key_prefix}:filter-confirm:{trader_id}')
            desired='GO' if filter_state.mode=='STOP' else 'STOP'
            if st.button('Gjenoppta KJØR' if desired=='GO' else 'Aktiver STOPP',
                key=f'{key_prefix}:filter-set:{trader_id}',disabled=not confirmed):
                set_trade_filter_v1(instance_id=trader_id,
                    strategy_key=config.strategy_key,mode=desired)
                st.rerun()
        except Exception as exc:
            st.warning('Filterstatus/utilgjengelig: '+type(exc).__name__)
    with st.expander("Regimefilter · BULL / BEAR / SIDEWAYS", expanded=False):
        from datetime import datetime, timezone
        from autotrader_v3_registry_v1 import strategy_v3
        from autotrader_v3_regime_gate_v1 import (
            STATES_V1, load_regime_policy_v1, save_regime_policy_v1,
            decide_regime_entry_v1, load_regime_block_count_v1,
            strategy_entry_directions_v1, read_regime_state_v1,
        )
        st.caption("Gjelder aktiv, lagret strategi på denne instansen.")
        try:
            runtime_key = strategy_v3(config.strategy_key).runtime_key or config.strategy_key
            policy = load_regime_policy_v1(instance_id=trader_id,
                                           strategy_key=runtime_key)
            market_state, market_reason = read_regime_state_v1(
                instrument_id=instance.instrument_id, now=datetime.now(timezone.utc))
            status_color = "🟢" if market_state == "BULL" else "🔴" if market_state == "BEAR" else "🟡" if market_state == "SIDEWAYS" else "⚪"
            st.write(f"**{status_color} {market_state}** · {market_reason}")
            st.caption(
                f"Lagret filter: {policy.mode} · {', '.join(policy.allowed_states) or 'ingen regimer'} "
                f"· {'kun medgang' if policy.trend_only else 'begge retninger'} "
                f"· UKJENT {'sperret' if policy.block_unknown else 'slippes gjennom'}"
            )
            # Widgets are bound to the exact instance AND runtime strategy.
            # Only the changed field is written, using a fresh saved policy.
            # Rerenders and account switching never write settings.
            prefix = f"{key_prefix}:regime-policy:{trader_id}:{runtime_key}:"
            mode_key, states_key, trend_key = (prefix + s for s in ("mode", "states", "trend"))
            error_key = prefix + "error"
            st.session_state[mode_key] = policy.mode
            st.session_state[states_key] = list(policy.allowed_states) + (
                [] if policy.block_unknown else ["UNKNOWN"])
            st.session_state[trend_key] = policy.trend_only

            def save_changed(field, widget_key, instance_id=trader_id,
                             strategy_key=runtime_key, err_key=error_key):
                try:
                    saved = load_regime_policy_v1(instance_id=instance_id,
                                                  strategy_key=strategy_key)
                    mode, allowed, trend, block_unknown = (
                        saved.mode, saved.allowed_states, saved.trend_only, saved.block_unknown)
                    value = st.session_state[widget_key]
                    if field == "mode":
                        mode = value
                    elif field == "states":
                        allowed = tuple(s for s in STATES_V1 if s in value)
                        block_unknown = "UNKNOWN" not in value
                    elif field == "trend":
                        trend = bool(value)
                    save_regime_policy_v1(instance_id=instance_id, strategy_key=strategy_key,
                        mode=mode, allowed_states=allowed, trend_only=trend,
                        block_unknown=block_unknown)
                    st.session_state.pop(err_key, None)
                except Exception as exc:
                    st.session_state[err_key] = "Endringen ble ikke lagret: " + type(exc).__name__

            if error_key in st.session_state:
                st.error(st.session_state[error_key])
            st.selectbox("Modus", ("OFF", "SHADOW", "LIVE"), key=mode_key,
                format_func=lambda s: {"OFF": "AV – ingen regimeinngrep",
                    "SHADOW": "SKYGGE – vurder uten blokkering",
                    "LIVE": "LIVE – filtrer nye innganger"}[s],
                on_change=save_changed, args=("mode", mode_key))
            st.multiselect("Tillat nye handler i", STATES_V1 + ("UNKNOWN",),
                key=states_key, format_func=lambda s: "UKJENT / manglende data" if s == "UNKNOWN" else s,
                on_change=save_changed, args=("states", states_key))
            directions = strategy_entry_directions_v1(runtime_key)
            # For one-sided strategies with aligned regimes the direction
            # switch cannot change any permitted entry; keep the stored value.
            opposite = "BEAR" if directions == ("LONG",) else "BULL"
            if len(directions) == 2 or opposite in policy.allowed_states:
                st.checkbox("Krev medgang (LONG i BULL, SHORT i BEAR)",
                    key=trend_key, on_change=save_changed, args=("trend", trend_key),
                    help="SIDEWAYS og UKJENT styres av regimevalget. Gjelder bare nye innganger.")
            else:
                st.caption("Retningen bestemmes av strategien: " + directions[0] + "/FLAT.")
            st.caption("Endringer lagres umiddelbart. Lukk og reduser påvirkes aldri av regimefilteret.")

            count = load_regime_block_count_v1(instance_id=trader_id)
            st.metric("Regimeblokkerte ordreintensjoner", "Ukjent" if count is None else count)
            st.caption("Unike LIVE OPEN/ADD-vetoer siden telleren ble innført, ikke antall kontroller.")
            if policy.mode == "OFF":
                st.info("Regimefilter AV – ingen nye innganger blokkeres av dette filteret.")
            elif policy.mode == "SHADOW":
                st.info("SKYGGE – ingen nye innganger blokkeres; hypotetisk vurdering vises separat.")
            for direction in ("LONG", "SHORT"):
                result = decide_regime_entry_v1(policy, state=market_state, direction=direction)
                if direction not in directions:
                    st.write(f"**{direction}:** Ikke støttet av strategien")
                elif result.allow_new_exposure:
                    hypothetical = (" · SKYGGE ville blokkert" if policy.mode == "SHADOW"
                                    and not result.would_allow else "")
                    st.write(f"**{direction}:** ✅ Slippes gjennom regimefilteret{hypothetical}")
                else:
                    reason = ("UKJENT er ikke tillatt" if market_state == "UNKNOWN"
                              else f"{market_state} er ikke valgt" if market_state not in policy.allowed_states
                              else "Retningen går mot regimet")
                    st.write(f"**{direction}:** ⛔ Sperret – {reason}")
            st.caption("Viser regimefilter og strategiretning, ikke andre ordre- eller kapitalgrenser.")
        except Exception as exc:
            st.error("Regimefilter kan ikke lastes eller lagres: " + type(exc).__name__)
    st.page_link('pages/0_Markedsfilter.py',
                 label='🚦 Regimevalg · BULL/BEAR/SIDEWAYS og kun medgang')
    from v3_filter_effect_ui_v1 import render_v3_forward_effect,render_v3_historical_effect,render_v3_phase_paper
    render_v3_forward_effect(instance,config)
    if st.toggle('Vis historisk filtertest og Phase Resonance · PAPER',
                 key=f'{key_prefix}:filter-effect-visible:{trader_id}'):
        render_v3_historical_effect(instance,config,key_prefix=key_prefix)
    if st.toggle('Konfigurer kontinuerlig Phase Resonance · PAPER',
                 key=f'{key_prefix}:phase-forward-visible:{trader_id}'):
        render_v3_phase_paper(instance,config,key_prefix=key_prefix)
    with st.expander('Unngå tap V1 · Saxo datakontroll (kun lesing)',expanded=False):
        st.caption(
            'Kontroller eksakt konto og instrument mot Saxo LIVE med kun GET. '
            'Rapporterer faste felt- og feilkoder uten konto-ID, beløp eller '
            'posisjonsidentifikatorer. Ingen handler, ordre-precheck, '
            'lagring eller aktivering. En vellykket kontroll gir IKKE LIVE-tillatelse.'
        )
        if st.button(
            'Les og valider Saxo-feltene nå',
            key=f'{key_prefix}:avoid-loss-readonly:{trader_id}',
        ):
            try:
                from autotrader_v3_avoid_loss_diagnostics_v1 import diagnose_saxo_avoid_loss_v1
                report=diagnose_saxo_avoid_loss_v1(
                    broker=configured_live_pilot_client_v3(),
                    account_id=str(instance.account_id),
                    uic=int(instance.uic),
                    asset_type=str(instance.asset_type),
                )
                st.write(f'**{report.status}** · {report.phase} · {report.code}')
                st.caption(
                    'Verifiserte felt: ' +
                    (', '.join(report.observed) if report.observed else 'ingen')
                )
                st.caption('LIVE-gate: LUKKET. Dette er kun en skrivebeskyttet diagnose.')
            except Exception as exc:
                st.error(
                    'Saxo-diagnosen ble avbrutt: '+type(exc).__name__
                    +' (ingen ordre eller endringer utført).'
                )
    st.caption(
        "Forsøksoppsett: Fast Exit S10/R30 + Volatility Pause er inspirert "
        "av LAB-varianten, men LIVE-motoren bruker Aen#2.1 Fast Exit og "
        "er ikke en matematisk identisk LAB-strategi."
    )
    if st.button(
        "Forhåndsvelg Fast Exit S10/R30 + Volatility Pause",
        key=f'{key_prefix}:preset-fast-exit-10-30:{trader_id}',
        help="Setter bare verdier i skjemaet. Ingen LIVE-konfigurasjon "
             "lagres, og ingen ordrer opprettes uten et separat lagreklikk.",
    ):
        st.session_state[f'{key_prefix}:strategy:{trader_id}']='aen21-sticky-fast-exit'
        st.session_state[f'{key_prefix}:timeframe:{trader_id}']='10m'
        st.session_state[f'{key_prefix}:regime-timeframe:{trader_id}']='30m'
        st.session_state[f'{key_prefix}:mod:{trader_id}:volatility-pause']=True
        st.rerun()
    st.caption("MACD Flip · V3 er separat fra MACD Trailing · Legacy og følger V2s rene kryss-signaler. Valg eller lagring alene aktiverer ikke LIVE.")
    st.caption("AEn Core: fem valgbare V3 LIVE-varianter (Hold, Histogram, Hysteresis, MACD+Stoch og Adaptive Hold). "
               "Foreløpig én ny handelsenhet og fast 5m-struktur; ingen AEn-pyramidering eller Impulse Detector. "
               "AI Manager kan legges på som LIVE-modifikator.")
    # These are display-only presets: canonical saved strategy keys still point
    # to existing deterministic V3 engines. PreCross models are NOT implemented.
    base_keys=tuple(x.key for x in STRATEGIES_V3)
    keys=base_keys+tuple(p.selector_key for p in AI_LIVE_PRESETS_V3)
    initial_choice=initial_selector_key_v3(
        strategy_key=config.strategy_key,timeframe=config.timeframe,
        modifiers=config.modifiers)
    a,b=st.columns(2)
    selected=a.selectbox(
        'Strategi / AI-oppsett (LIVE)',keys,index=keys.index(initial_choice),
        format_func=lambda k: (PRESETS_BY_KEY_V3[k].label
            if k in PRESETS_BY_KEY_V3 else next(x.label for x in STRATEGIES_V3 if x.key==k)
            + ('' if next(x for x in STRATEGIES_V3 if x.key==k).runtime_ready
               else ' · ikke LIVE')),
        key=f'{key_prefix}:strategy:{trader_id}',
    )
    is_ai_preset=ai_preset_selected_v3(selected)
    strategy=PRESETS_BY_KEY_V3[selected].strategy_key if is_ai_preset else selected
    # Suggest the fixed 1m / 15m rhythm context on a *new selection*.
    # This is UI form state only; nothing is saved or armed by a dropdown change.
    viewed_key=f'{key_prefix}:last-viewed-strategy:{trader_id}'
    previously_viewed=st.session_state.get(viewed_key,initial_choice)
    suggested=_rhythm_selection_defaults_v3(previously_viewed,strategy)
    if (strategy in ("hyper-chase-10s-fast","hyper-chase-10s-filtered",
                     "hunter-tick-v1","rabid-dog-tick-v1",
                     "impulse-catcher-long-v1","impulse-catcher-short-v1",
                     "impulse-catcher-long-v1-1","impulse-catcher-short-v1-1",
                     "impulse-catcher-long-v1-2","impulse-catcher-short-v1-2",
                     "impulse-catcher-long-v1-3","impulse-catcher-short-v1-3",
                     "impulse-catcher-long-v1-4","impulse-catcher-short-v1-4")
        and previously_viewed!=strategy):
        suggested["timeframe"]="1m"
    if 'timeframe' in suggested:
        st.session_state[f'{key_prefix}:timeframe:{trader_id}']=suggested['timeframe']
    if 'regime_timeframe' in suggested:
        st.session_state[f'{key_prefix}:regime-timeframe:{trader_id}']=suggested['regime_timeframe']
    if 'exit_timeframe' in suggested:
        st.session_state[f'{key_prefix}:exit-timeframe:{trader_id}']=suggested['exit_timeframe']
    st.session_state[viewed_key]=selected
    if strategy in ("hunter-tick-v1","rabid-dog-tick-v1"):
        st.info(
            "Hunter/Rabid Dog: ekte Saxo 1s bid/ask, kun Tech100 UIC 4912. "
            "Maks én Saxo-minstetranche. V3 CLOSE → FLAT-bekreftelse → OPEN, "
            "ingen direktesnuordre. Rabid Dog har konservativ faktisk ordrekvote. "
            "Lagring aktiverer ikke LIVE automatisk."
        )
    if strategy in ("impulse-catcher-long-v1","impulse-catcher-short-v1",
                    "impulse-catcher-long-v1-1","impulse-catcher-short-v1-1",
                    "impulse-catcher-long-v1-2","impulse-catcher-short-v1-2",
                    "impulse-catcher-long-v1-3","impulse-catcher-short-v1-3",
                     "impulse-catcher-long-v1-4","impulse-catcher-short-v1-4"):
        st.info(
            "Impulse Catcher: 3/10 sekunders prisimpulser fra ekte Saxo BBO; "
            "kun LONG/FLAT eller SHORT/FLAT (minste tranche). "
            "Egen strategisk tapsgrense er AV; Account Loss Lock kan velges "
            "separat. Fjern andre modifikatorer for ren PAPER/LIVE-sammenligning. "
            "Sett signalperioden til 1m i skjemaet (selve motoren bruker 1s). "
            "v1.1 tillater 8s kort datastillhet og leser opptil 120s etterslep. "
            "v1.2 venter 6s før normal exit; v1.3 krever dessuten bekreftet "
            "støyjustert retrace i 3s. Akutt motrykk er fortsatt umiddelbart. "
            "Lagring aktiverer ikke LIVE; eksisterende konto må først sjekkes."
        )
    if strategy in ("impulse-catcher-long-v1-4","impulse-catcher-short-v1-4"):
        from autotrader_ic14_ui import render_ic14
        if st.button("Åpne Signal Studio · full bredde",key=f'{key_prefix}:ic14-studio:{trader_id}'):
            st.session_state["ic14:studio:requested_instance"]=trader_id
            st.session_state["ic14:studio:requested_strategy"]=strategy
            st.switch_page("pages/0_IC14_Control.py")
        render_ic14(trader_id,strategy,prefix=key_prefix)
    if strategy in ("hyper-chase-10s-fast","hyper-chase-10s-filtered"):
        st.info(
            "HyperVigilant 10s: ekte Saxo 1s bid/ask. Straks motsatt "
            "retningsmål ved bekreftet 10s impuls, men Saxo-beskyttet "
            "CLOSE → FLAT-bekreftelse → OPEN kan ta lengre enn 10s. "
            "Kun Tech100 med tilstrekkelig 1s-feed; valg lagrer/aktiverer "
            "aldri LIVE automatisk."
        )
    if is_ai_preset:
        # Preset is a recipe, not an independent new engine. Force the visible
        # time and AI toggle before those widgets are constructed this run.
        chosen=PRESETS_BY_KEY_V3[selected]
        st.session_state[f'{key_prefix}:timeframe:{trader_id}']=chosen.timeframe
        st.session_state[f'{key_prefix}:mod:{trader_id}:ai-loss-manager']=True
        st.info(f"{chosen.label}: bruker eksisterende {strategy} og "
                "AI Loss Manager · LIVE. Ingen ny PreCross-strategi; "
                "lagres først når du trykker «Bruk på denne instansen».")
    # One context-sensitive help control serves every catalog strategy.
    # Keep the actual names and summaries in the canonical registry to avoid
    # TradingDesk vs fleet discrepancies.
    help_spec=next(x for x in STRATEGIES_V3 if x.key==strategy)
    with a.popover("❔", help="Hva gjør den valgte strategien?"):
        st.markdown(f"**{help_spec.label}**")
        st.write(help_spec.description)
        st.caption(
            "Signalperiode velges separat. Nye strategier endrer ingen "
            "eksisterende LIVE-konto før du uttrykkelig lagrer/aktiverer dem."
        )
    timeframe=b.selectbox(
        'Signalperiode (S)', TIMEFRAMES_V3, index=TIMEFRAMES_V3.index(
            PRESETS_BY_KEY_V3[selected].timeframe if is_ai_preset else config.timeframe),
        format_func=lambda value: value if value in LIVE_TIMEFRAMES_V3 else f'{value} · ikke LIVE',
        key=f'{key_prefix}:timeframe:{trader_id}',disabled=is_ai_preset,
    )
    exit_timeframe=config.exit_timeframe
    if strategy in SPLIT_CLOCK_STRATEGIES_V3:
        exit_timeframe=st.selectbox(
            'Utgangsperiode (E) · MACD', REGIME_TIMEFRAMES_V3,
            index=REGIME_TIMEFRAMES_V3.index(config.exit_timeframe),
            key=f'{key_prefix}:exit-timeframe:{trader_id}',
            help='Eget ferdiglukket MACD-signal styrer FLAT; raskere inngang kan ha tregere utgang.',
        )
    regime_timeframe=config.regime_timeframe
    if strategy in REGIME_STRATEGIES_V3:
        regime_timeframe=st.selectbox(
            'Regimeperiode (R)',
            REGIME_TIMEFRAMES_V3,
            index=REGIME_TIMEFRAMES_V3.index(config.regime_timeframe),
            key=f'{key_prefix}:regime-timeframe:{trader_id}',
            help='MACD på R-perioden bestemmer tillatt side. Histogram på S-perioden bygger/reduserer eksponeringen.',
        )
        selected_label=strategy_display_label_v3(strategy,timeframe,regime_timeframe,exit_timeframe)
        if selected_label != active_label:
            st.caption(f'Valgt, ikke lagret: {selected_label} · aktiv nå: {active_label}')
        else:
            st.caption(f'Aktiv nå: {active_label}')
    spec=next(x for x in STRATEGIES_V3 if x.key==strategy)
    if not spec.runtime_ready: st.warning('Denne strategien er SIM/sammenlignbar, men ikke runtime-klar for LIVE.')
    p1,p2=st.columns(2); budget=p1.number_input('Budsjett (NOK)',min_value=100.0,value=float(policy.budget_nok if policy else 2000),step=100.0,key=f'{key_prefix}:budget:{trader_id}'); exposure=p2.slider('Eksponering (%)',1,100,int(policy.exposure_pct if policy else 100),key=f'{key_prefix}:exposure:{trader_id}')
    st.caption(f'LIVE kapitalgrense: {float(budget)*float(exposure)/100.0:,.0f} NOK · håndheves mot Saxo precheck (margin/cash).')
    st.markdown('**Options / modifiers · nyeste endring øverst**')
    enabled=[]
    st.caption("Nyeste kodeoppdatering eller lagrede endring øverst. Logg viser vurderingstilstander, "
               "ikke ubekreftede Saxo-fills. Brytere må lagres med «Bruk på denne instansen».")
    other_modifiers=sorted_modifiers_by_last_change_v3(
        trader_id,MODIFIERS_V3)
    for item in other_modifiers:
        is_live=item.key in LIVE_MODIFIERS_V3
        display_label=('AI Loss Manager · LIVE (styr eksisterende posisjon)'
                       if item.key=='ai-loss-manager' else item.label)
        help_text=item.description + ('' if is_live else ' Ikke koblet til LIVE-runtime.')
        # The narrow 3:1 no-wrap layout truncated all names and rendered
        # Streamlit's minimum-width popover as a large book+chevron control.
        # Split the row into: compact switch | FULL WRAPPING label | 40px
        # logbook button.  Every event/fill query runs only on log click.
        toggle_col,label_col,log_col=st.columns(
            [1.12,4.8,0.88],gap="small",vertical_alignment="center",wrap=False)
        chosen_modifier=toggle_col.toggle(
            item.label,value=item.key in config.modifiers,
            label_visibility="collapsed",
            key=f'{key_prefix}:mod:{trader_id}:{item.key}',
            disabled=((is_ai_preset and item.key=='ai-loss-manager')
                      or (not is_live and item.key not in config.modifiers)))
        if chosen_modifier or (is_ai_preset and item.key=='ai-loss-manager'):
            enabled.append(item.key)
        # Escape both label and tooltip; the label never ellipsizes. Disabled
        # research-only controls remain identifiable without dimming the
        # ENTIRE active LIVE section.
        title=escape(display_label)
        tooltip=escape(help_text,quote=True)
        flag=(' <small style="opacity:.8;display:inline-block">'
              '· ikke LIVE</small>' if not is_live else '')
        label_col.markdown(
            f'<span style="white-space:normal;overflow-wrap:anywhere;'
            f'line-height:1.3;font-weight:500">{title}</span>{flag} '
            f'<span title="{tooltip}" aria-label="Hjelp: {title}" '
            f'style="cursor:help;opacity:.8">ⓘ</span>',
            unsafe_allow_html=True)
        if log_col.button(
            "📖",key=f'{key_prefix}:mod-log:{trader_id}:{item.key}',
            width=40,help=f"Vis logg for {item.label}"):
            _show_modifier_log_v3(
                trader_id=trader_id,modifier_key=item.key,
                modifier_label=item.label,account_id=str(instance.account_id),
                uic=int(instance.uic),asset_type=str(instance.asset_type))
    mode=st.selectbox(
        'Kontrollmodus', CONTROL_MODES_V3, index=CONTROL_MODES_V3.index(config.control_mode),
        format_func=lambda value: value if value in LIVE_CONTROL_MODES_V3 else f'{value} · ikke LIVE',
        key=f'{key_prefix}:mode:{trader_id}',
    )
    selected_strategy,selected_timeframe,selected_modifiers=resolve_selector_draft_v3(
        selector_key=selected,timeframe=timeframe,modifiers=tuple(enabled))
    desired=AutoTraderConfigV3(
        trader_id,selected_strategy,selected_timeframe,mode,
        selected_modifiers,regime_timeframe,exit_timeframe
    ); desired_policy=ExecutionPolicyV3(trader_id,float(budget),float(exposure)); changed=desired!=config or desired_policy!=policy
    desired_label=strategy_display_label_v3(desired.strategy_key,desired.timeframe,desired.regime_timeframe,desired.exit_timeframe)
    if desired.strategy_key not in REGIME_STRATEGIES_V3 and desired_label!=active_label:
        st.caption(f'Valgt, ikke lagret: {desired_label} · aktiv nå: {active_label}')
    live_issues=live_config_issues_v3(
        strategy_key=desired.strategy_key,timeframe=desired.timeframe,
        control_mode=desired.control_mode,modifiers=desired.modifiers,
        regime_timeframe=desired.regime_timeframe,
        exit_timeframe=desired.exit_timeframe,
    )
    sim_issues=sim_config_issues_v3(
        strategy_key=desired.strategy_key,timeframe=desired.timeframe,
        control_mode=desired.control_mode,modifiers=desired.modifiers,
        regime_timeframe=desired.regime_timeframe,
        exit_timeframe=desired.exit_timeframe,
    )
    if live_issues:
        st.warning('LIVE sperret av config: ' + ' · '.join(live_issues))
    cost_assessment=_cost_guard_cached_v3(
        str(instance.account_id),str(instance.market_name),int(instance.uic),str(instance.asset_type))
    _render_cost_guard_v3(cost_assessment)
    cost_blocked=bool(cost_assessment.blocked)
    if sim_issues:
        if authority.sim_armed:
            st.warning('SIM kan ikke kjøre denne configen: ' + ' · '.join(sim_issues)
                       + '. LIVE påvirkes ikke dersom LIVE-configen er gyldig.')
        else:
            with st.expander('SIM-kompatibilitet (påvirker ikke LIVE)',expanded=False):
                st.caption('SIM støtter ikke dette oppsettet: ' + ' · '.join(sim_issues))
    save_blocked=_instance_save_blocked_v3(
        live_armed=authority.live_armed,sim_armed=authority.sim_armed,
        live_issues=live_issues,sim_issues=sim_issues)
    if save_blocked:
        st.caption('Valgt config støttes ikke av aktiv motor. Slå motoren av eller velg et kompatibelt oppsett.')
    if st.button('Bruk på denne instansen',type='primary',disabled=(not changed or save_blocked),width='stretch',key=f'{key_prefix}:save:{trader_id}'):
        save_autotrader_config_v3(desired); save_execution_policy_v3(desired_policy)
        record_modifier_selection_changes_v3(
            trader_id=trader_id,before=config.modifiers,after=desired.modifiers)
        # A removed safety option cannot retain previously granted approval.
        if 'whipsaw' in config.modifiers and 'whipsaw' not in desired.modifiers:
            set_whipsaw_live_approval_v3(trader_id,False)
        st.session_state[f'{key_prefix}:flash:{trader_id}']=f'Aktiv config lagret: {desired_label}'
        st.rerun()

    if 'whipsaw' in config.modifiers:
        approved=is_whipsaw_live_approved_v3(trader_id)
        if approved:
            st.success("LIVE Whipsaw Detector godkjent på denne instansen.")
            if st.button("Tilbakekall Whipsaw LIVE-godkjenning",
                         key=f'{key_prefix}:whip-revoke:{trader_id}'):
                set_whipsaw_live_approval_v3(trader_id,False)
                st.rerun()
        else:
            st.warning(
                "Whipsaw er valgt i config, men mangler separat LIVE-godkjenning. "
                "Nye innganger og ADD holdes sperret til du godkjenner. "
                "REDUCE og CLOSE tillates fortsatt."
            )
            if st.button("Godkjenn Whipsaw Detector for LIVE på denne instansen",
                         key=f'{key_prefix}:whip-authorize:{trader_id}'):
                set_whipsaw_live_approval_v3(trader_id,True)
                st.rerun()
    if 'volatility-pause' in config.modifiers:
        st.caption(
            "Volatility Pause er aktiv i denne instansens LIVE-config: "
            "blokkerer nye innganger/ADD ved HIGH_VOL. "
            "Utganger og reduksjoner er alltid tillatt."
        )
    if 'account-loss-lock' in config.modifiers:
        with st.expander("Account Loss Lock · manuell gjenaktivering",expanded=False):
            st.warning("Låsen kan bare nullstilles etter at Saxo bekrefter FLAT "
                       "og eksakt, pålitelig kontoverdi er tilgjengelig. "
                       "Deaktivering av modifikatoren fjerner ikke historisk lås.")
            confirmed=st.checkbox("Jeg ønsker eksplisitt ny risikoepoke etter kontroll",
                                  key=f'{key_prefix}:loss-reset-confirm:{trader_id}')
            if st.button("Nullstill tapslås",disabled=not confirmed,
                         key=f'{key_prefix}:loss-reset:{trader_id}'):
                from datetime import datetime,timezone
                from autotrader_v3_protective_live_v1 import reset_account_loss_lock_v3
                from autotrader_v3_modifier_audit_v1 import record_modifier_operator_event_v3
                try:
                    broker=configured_live_pilot_client_v3()
                    if broker is None: raise ValueError("Saxo tilkobling mangler")
                    accounts=[x for x in broker.accounts()
                              if str(x.get("AccountId") or "")==str(instance.account_id)]
                    if len(accounts)!=1: raise ValueError("Saxo-konto kan ikke verifiseres")
                    currency=str(accounts[0].get("Currency") or "").upper()
                    context=f"{instance.account_id}|{int(instance.uic)}|{instance.asset_type}|{currency}"
                    reset_account_loss_lock_v3(
                        trader_id=trader_id,context=context,account_id=str(instance.account_id),
                        uic=int(instance.uic),asset_type=str(instance.asset_type),
                        broker=broker,now=datetime.now(timezone.utc))
                    record_modifier_operator_event_v3(
                        trader_id=trader_id,modifier_key='account-loss-lock',
                        status='MANUAL_RESET',detail='Exact Saxo FLAT + fresh NAV verified')
                    st.success("Tapslås tilbakestilt. LIVE-arming og andre grenser er uendret.")
                except Exception as exc:
                    st.error("Kunne ikke nullstille tapslås: "+str(exc)[:200])
    flash_key=f'{key_prefix}:flash:{trader_id}'
    if flash_key in st.session_state:
        st.success(st.session_state.pop(flash_key))
    st.markdown('**Instans-recovery**')
    st.caption(
        'Kontroller V3-ordrelås og faktisk Saxo-posisjon uten å slette '
        'ordre-/handelshistorikk. Gamle, verifisert usendte RESERVED og '
        'dokumenterte Saxo HTTP 429 RateLimitExceeded kan frigjøres etter '
        'fersk Saxo-kontroll. Andre UNKNOWN, SUBMITTING og SUBMITTED forblir '
        'sperret. Strategi, konto, budsjett og LIVE PÅ/AV beholdes. '
        'Reset lukker ALDRI en Saxo-posisjon.'
    )
    from autotrader_v3_order_guard_v1 import pending_order as pending_order_v3
    from autotrader_v3_operator_order_recovery_v1 import (
        OrderRecoveryDeniedV3, documented_saxo_rate_limit_v3,
    )
    from autotrader_v3_instance_reset_v1 import reset_instance_safely_v3
    recovery_pending=pending_order_v3(
        account_id=str(instance.account_id),
        uic=int(instance.uic),asset_type=str(instance.asset_type),
    )
    if recovery_pending:
        pending_state=str(recovery_pending.get('state') or 'UNKNOWN')
        if documented_saxo_rate_limit_v3(recovery_pending):
            st.warning(
                'Saxo avviste ordre: HTTP 429 RateLimitExceeded. '
                'Denne eldre avvisningen er lagret som UNKNOWN uten Saxo-ID. '
                'Kontrollert reset kan frigjøre låsen dersom Saxo bekrefter '
                'uendret posisjon og ingen aktive ordre.'
            )
        else:
            st.warning(
                f'Uavklart ordrelås: {pending_state}. '
                'Reset nekter alle mulige innsendte Saxo-ordrer.'
            )
    if st.button(
        'Kontroller Saxo / frigi ordrelås',
        key=f'{key_prefix}:safe-reset:{trader_id}',width='stretch',
        help='Frigir bare dokumentert usendt RESERVED eller avvist Saxo 429 '
             'etter verifisering. Ingen ordre sendes eller posisjoner lukkes.',
    ):
        try:
            outcome=reset_instance_safely_v3(instance_id=trader_id)
        except OrderRecoveryDeniedV3 as exc:
            st.error('Reset sperret: '+str(exc))
        except Exception as exc:
            # Broker errors may include sensitive payloads: show only type.
            st.error('Reset sperret ved Saxo-/databasekontroll: '+type(exc).__name__)
        else:
            st.session_state[f'{key_prefix}:recovery-result:{trader_id}']=outcome.detail
            st.rerun()
    recovery_key=f'{key_prefix}:recovery-result:{trader_id}'
    if recovery_key in st.session_state:
        st.success(st.session_state.pop(recovery_key))
    st.markdown('**Execution authority**')
    if authority.live_armed:
        st.success(f'LIVE PÅ · {account_title} · {active_label} · UIC {instance.uic}')
        st.caption('Slå LIVE av stopper nye AutoTrader-ordrer. Eksisterende Saxo-posisjon beholdes.')
        if st.button('Slå LIVE av · behold posisjon',width='stretch',key=f'{key_prefix}:live-off:{trader_id}'):
            try:set_live_enabled_v3(trader_id,False,account_id=instance.account_id)
            except Exception as exc:st.error(f'Kunne ikke slå LIVE av: {exc}')
            else:
                st.session_state[flash_key]=f'LIVE slått AV for {account_title}. Eksisterende posisjon er beholdt.'
                st.rerun()
    else:
        st.caption(f'LIVE AV · {account_title} · aktiv config {active_label} · eksisterende posisjon endres ikke.')
        if st.button('Slå LIVE på',type='primary',width='stretch',disabled=bool(live_issues or cost_blocked),key=f'{key_prefix}:live-on:{trader_id}'):
            try:
                fresh_cost=assess_transaction_cost_v3(
                    broker=configured_live_pilot_client_v3(),
                    account_id=str(instance.account_id),
                    market_name=str(instance.market_name),
                    uic=int(instance.uic),
                    asset_type=str(instance.asset_type),
                )
                if fresh_cost.blocked:
                    raise RuntimeError(f'LIVE kostnadssperre: {fresh_cost.detail}')
                if changed:
                    save_autotrader_config_v3(desired); save_execution_policy_v3(desired_policy)
                set_live_enabled_v3(trader_id,True,account_id=instance.account_id)
            except Exception as exc:st.error(f'Kunne ikke slå LIVE på: {exc}')
            else:
                st.session_state[flash_key]=f'LIVE slått PÅ for {account_title}.'
                st.rerun()

    st.divider()
    st.markdown('**Instans**')
    st.caption('Fjerning deaktiverer bare instansen i fleet-listen. Historikk, config og execution-audit beholdes.')
    if st.button(
        'Fjern fra AutoTrader',
        width='stretch',
        disabled=bool(authority.live_armed or authority.sim_armed),
        key=f'{key_prefix}:remove:{trader_id}',
        help='LIVE og SIM må være AV. Uavklart ordre eller execution-ownership blokkerer også fjerning.',
    ):
        try:
            remove_unarmed_v3_instance_v1(instance)
        except Exception as exc:
            st.error(f'Kunne ikke fjerne instansen: {exc}')
        else:
            st.success('V3-instansen er fjernet fra aktiv fleet. Historikken er beholdt.')
            st.rerun()

__all__=['render_v3_instance_controls_v1']
