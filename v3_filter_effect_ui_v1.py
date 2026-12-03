"""Shared V3 controls: manual PAPER calculation and read-only forward results."""
from datetime import datetime,timedelta,timezone
from dataclasses import asdict
import pandas as pd
import streamlit as st
from autotrader_v3_registry_v1 import strategy_v3
from autotrader_v3_regime_gate_v1 import load_regime_policy_v1
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from phase_resonance_gate_v01 import GateConfig
from strategy_lab_v2_replay import PURE_V3,ReplayCostsV2,MAX_FILTER_EFFECT_BARS
from v3_historical_filter_replay_v1 import compare_v3_filter
from forward_filter_pair_v1 import pair_snapshot
from live_mirror_execution_v1 import SUPPORTED
from phase_resonance_forward_v1 import load_phase_setting, save_phase_setting

def render_v3_forward_effect(instance,config):
    try:
        rows=pair_snapshot(instance_id=str(instance.instance_id))
        runtime=strategy_v3(config.strategy_key).runtime_key or config.strategy_key
        matches=[x for x in rows or () if x["strategi"]==runtime and x["signal"]==config.timeframe]
        if len(matches)!=1:
            st.caption("Løpende filtereffekt: venter på PAPER-par for denne instansen og strategien.")
            return
        row=matches[0]
        cols=st.columns(3)
        for col,label,key in zip(cols,("Uten filtre","Med filtre","Filtereffekt"),
                ("reference_netto","filtered_netto","effekt_netto")):
            value=row.get(key)
            col.metric(label,"Ukjent" if value is None else f"{value:+.2f} pkt")
        st.caption("PAPER siden "+str(row["startet"])+" · BBO "+str(row.get("bbo_tid") or "mangler")+
                   " · alle aktive eksterne filtre samlet, ikke individuell kausal effekt. "
                   "Normaliserte poeng; antatt 5s eksekusjon, ikke kontoavkastning.")
        st.caption(f"Virtuell beholdning uten/med: {row['reference_trancher']:g} / {row['filtered_trancher']:g} trancher. "
                   f"Status: {row['reference_status']} / {row['filtered_status']}. "
                   f"Phase Resonance: {row.get('phase_status','OFF')}.")
    except Exception:
        st.caption("Løpende PAPER-filtereffekt midlertidig utilgjengelig.")

def render_v3_phase_paper(instance,config,*,key_prefix):
    runtime=strategy_v3(config.strategy_key).runtime_key or config.strategy_key
    if runtime not in SUPPORTED or config.control_mode!="Manuell":
        st.caption("Kontinuerlig Phase Resonance støttes foreløpig bare av Classic 2.1 og V3 LONG/SHORT.")
        return
    prefix=f"{key_prefix}:phase-forward:{instance.instance_id}:{runtime}:"
    try:
        enabled,saved=load_phase_setting(instance.instance_id,runtime)
    except Exception:
        st.warning("PAPER faseinnstillinger utilgjengelige.")
        return
    st.caption("Aktiv PAPER-port: "+(saved.mode if enabled else "AV")+
               ". Endring starter ny sammenligningsepoke; eksisterende historikk beholdes. "
               "Dette styrer ikke LIVE og krever ingen Saxo-kall.")
    with st.form(prefix+"form"):
        active=st.checkbox("Aktiver Phase Resonance i kontinuerlig PAPER",enabled)
        mode=st.selectbox("Modus",("AUTO","OPEN","CLOSED"),index=("AUTO","OPEN","CLOSED").index(saved.mode))
        c=st.columns(3)
        w=c[0].number_input("Vindu (min)",2,120,saved.window)
        a=c[1].number_input("Attack (min)",1,60,saved.attack)
        r=c[2].number_input("Release (min)",1,60,saved.release)
        c=st.columns(3)
        h=c[0].number_input("Hold (min)",0,120,saved.hold)
        t=c[1].number_input("Netto terskel (pkt)",0.,100.,saved.threshold)
        n=c[2].number_input("Vinnende runder",0,10,saved.winners)
        flat=st.checkbox("Krev flat virtuell referanse",saved.require_reference_flat)
        loss=st.checkbox("Veto ved to av tre tap",saved.loss_episode_veto)
        if st.form_submit_button("Lagre PAPER-faseport"):
            try:
                save_phase_setting(instance.instance_id,runtime,active,
                    GateConfig(w,a,r,h,t,n,mode,flat,loss))
                st.success("PAPER-innstillinger lagret. LIVE er uendret.")
            except Exception:
                st.warning("PAPER-innstillingene kunne ikke lagres.")

def _render_impulse_history(instance,config,runtime,prefix):
    from v3_impulse_history_v1 import archive_terms,load_impulse_history
    if runtime not in SUPPORTED:
        st.caption("BBO-replay støtter foreløpig Classic 2.1 og V3 LONG/SHORT.")
        return
    st.caption("Reelle arkiverte sekund-BBO og mottakstider; samme PAPER-reducer som forward. "
               "To uavhengige flat-start-baner, gjeldende V3-klokker, 2s beslutningssyklus. "
               "Kanoniske minuttbarer kan være etterrevidert; historisk as-of-revisjon er ikke bevist. "
               "Ingen andre eksterne filtre, finansiering eller FX.")
    now=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    c=st.columns(2)
    day=c[0].date_input("Sluttdato (UTC)",now.date(),max_value=now.date(),key=prefix+"bbo-day")
    hh=c[1].time_input("Sluttid (UTC)",now.time().replace(tzinfo=None),key=prefix+"bbo-time")
    end=datetime.combine(day,hh,tzinfo=timezone.utc).replace(second=0,microsecond=0)
    c=st.columns(2)
    hours=c[0].selectbox("BBO-timer",(1,3,6),key=prefix+"bbo-hours")
    version=c[1].selectbox("Impulse Exit",("V1","V2"),key=prefix+"bbo-version",
        format_func=lambda v:"V1 · gjeldende detektor" if v=="V1" else "V2 · adaptiv PAPER-hypotese")
    c=st.columns(3)
    latency=c[0].number_input("Eksekusjonslatens (s)",0.,20.,5.,key=prefix+"bbo-lat")
    slip=c[1].number_input("Ekstra slippage (pkt)",0.,100.,0.,key=prefix+"bbo-slip")
    fee=c[2].number_input("Gebyr/tranche/side (pkt)",0.,100.,0.,key=prefix+"bbo-fee")
    signature=(runtime,config.timeframe,config.regime_timeframe,config.exit_timeframe,
        int(instance.instrument_id),int(instance.uic),instance.asset_type,end,hours,version,latency,slip,fee)
    key=prefix+"bbo-report"
    if st.button("Beregn historisk effekt",key=prefix+"bbo-run"):
        st.session_state.pop(key,None)
        try:
            if end>now:raise ValueError("future replay end")
            cfg=dict(strategy=dict(strategy_key=runtime,timeframe=config.timeframe,control_mode="Manuell",
                regime_timeframe=config.regime_timeframe,exit_timeframe=config.exit_timeframe,modifiers_json="[]"),
                boundary=dict(instrument_id=int(instance.instrument_id),uic=int(instance.uic),asset_type=instance.asset_type),
                missing_sources=[])
            with st.spinner("Uavhengig arkivert BBO-replay"):
                report=load_impulse_history(instance=instance,cfg=cfg,start=end-timedelta(hours=hours),end=end,
                    terms=archive_terms(latency=latency,slippage=slip,fee_per_tranche=fee),version=version)
            st.session_state[key]=(signature,report)
        except Exception as exc:
            st.warning("BBO-replay ikke fullført: "+type(exc).__name__)
    saved=st.session_state.get(key)
    if saved is None:return
    if saved[0]!=signature:
        st.info("Innstillinger endret – beregn på nytt.")
        return
    report=saved[1]
    a,b=report.rows
    c=st.columns(3)
    fmt=lambda x:"Ukjent" if x is None else f"{x:+.2f} pkt"
    c[0].metric("Uten filter",fmt(a["netto"]))
    c[1].metric("Med Impulse Exit",fmt(b["netto"]))
    c[2].metric("Historisk effekt",fmt(b["netto"]-a["netto"] if a["netto"] is not None and b["netto"] is not None else None))
    st.dataframe(list(report.rows),hide_index=True)
    st.caption(f"{report.quote_count} BBO-rader · {report.observed_cycles}/{report.total_cycles} "
               f"sykluser med fersk markering · siste felles mark {report.last_mark or 'mangler'}. "
               "Netto er likvidasjonsmarkering, ikke faktiske Saxo-fills; spread og slippage "
               "er allerede i eksekusjonsprisen. Kostnadsestimat trekkes ikke på nytt. "
               "Sluttbeholdning/ventende ordre er ikke tvangslikvidert.")
    if report.last_mark!=end:
        st.warning("Ingen fersk BBO ved valgt sluttid: netto gjelder siste felles mark, ikke hele perioden.")
    if report.marks:
        df=pd.DataFrame(report.marks,columns=["tid","Uten","Med"]).set_index("tid")
        st.line_chart(df)
    st.download_button("Eksporter BBO-effekt",pd.DataFrame(report.rows).to_csv(index=False),
        "v3-impulse-filtereffekt.csv",key=prefix+"bbo-csv")


def render_v3_historical_effect(instance,config,*,key_prefix,default_kind="REGIME",policy=None):
    runtime=strategy_v3(config.strategy_key).runtime_key or config.strategy_key
    if runtime not in PURE_V3 or config.control_mode!="Manuell":
        st.caption("Historisk minutt-replay støtter ikke denne strategien/kontrollmodusen ennå.")
        return
    prefix=f"{key_prefix}:historical-effect:{instance.instance_id}:{runtime}:"
    st.markdown("**Historisk filtereffekt · PAPER**")
    st.caption(f"Valgt V3: {runtime} · S{config.timeframe}/R{config.regime_timeframe}/E{config.exit_timeframe}. "
               "Isolerer valgt filter, ikke hele LIVE-kjeden. Minuttbasert OHLC-replay med neste open; "
               "Impulse Exit bruker separat BBO-replay. Ingen faktiske Saxo-fills, finansiering eller FX.")
    kinds=("REGIME","STOP","PHASE","IMPULSE")
    kind=st.selectbox("Filter å teste",kinds,index=kinds.index(default_kind),
        format_func=lambda k:{"REGIME":"Regimefilter","STOP":"STOPP hele perioden",
                             "PHASE":"Phase Resonance · PAPER","IMPULSE":"Impulse Exit · BBO"}[k],key=prefix+"kind")
    if kind=="IMPULSE":
        _render_impulse_history(instance,config,runtime,prefix)
        return
    now=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    day=st.date_input("Siste UTC-dato",now.date(),max_value=now.date(),key=prefix+"day")
    days=st.selectbox("Kalenderdager",(1,3,7),key=prefix+"days")
    c=st.columns(3)
    spread=c[0].number_input("Spread (bps)",0.,100.,4.,step=1.,key=prefix+"spread")
    fee=c[1].number_input("Ekstra gebyr per side (bps)",0.,100.,0.,key=prefix+"fee")
    fixed=c[2].number_input("Fast gebyr (pkt)",0.,100.,0.,key=prefix+"fixed")
    phase=None
    if kind=="REGIME":
        try:
            policy=policy or load_regime_policy_v1(instance_id=str(instance.instance_id),strategy_key=runtime)
        except Exception:
            st.warning("Lagret regimepolicy kunne ikke leses.")
            return
        st.caption("Simulerer lagrede regimevalg som aktivt filter, også om LIVE-modus er AV/SKYGGE: "
                   +(", ".join(policy.allowed_states) or "ingen regimer")
                   +f" · medgang {policy.trend_only} · sperr UKJENT {policy.block_unknown}.")
    elif kind=="STOP":
        st.caption("Hypotetisk konstant STOPP i hele replayen, inkludert oppvarming. Historiske STOPP/KJØR-bytter rekonstrueres ikke.")
    else:
        cols=st.columns(3)
        w=cols[0].number_input("Vindu (min)",2,120,20,key=prefix+"w")
        a=cols[1].number_input("Attack (min)",1,60,5,key=prefix+"a")
        r=cols[2].number_input("Release (min)",1,60,3,key=prefix+"r")
        cols=st.columns(3)
        h=cols[0].number_input("Hold (min)",0,120,5,key=prefix+"h")
        t=cols[1].number_input("Netto terskel (pkt/tranche)",0.,100.,2.,key=prefix+"t")
        n=cols[2].number_input("Vinnende runder",0,10,0,key=prefix+"n")
        flat=st.checkbox("Krev flat virtuell referanse",True,key=prefix+"flat")
        loss=st.checkbox("Ekstra veto ved to av tre tap",False,key=prefix+"loss")
        phase=GateConfig(w,a,r,h,t,n,"AUTO",flat,loss)
        st.caption("Referansen handler uavhengig mens faseporten er lukket. Disse innstillingene endrer ikke LIVE.")
    signature=(runtime,config.timeframe,config.regime_timeframe,config.exit_timeframe,
               int(instance.instrument_id),kind,day,days,spread,fee,fixed,
               policy if kind=="REGIME" else None,phase)
    key=prefix+"result"
    if st.button("Beregn historisk effekt",key=prefix+"run"):
        st.session_state.pop(key,None)
        try:
            end=min(now,datetime.combine(day+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc))
            start=datetime.combine(day-timedelta(days=days-1),datetime.min.time(),tzinfo=timezone.utc)
            if end<=start:raise ValueError("period not started")
            bars=CanonicalMarketBarStoreV2().load_instrument_range(
                instrument_id=int(instance.instrument_id),start=start-timedelta(days=1),
                end=end-timedelta(minutes=1),limit=MAX_FILTER_EFFECT_BARS+1)
            costs=ReplayCostsV2(1.,spread,fee,fixed,lot_step=1.,max_lots=10.,starting_nav_nok=1e6,
                                source="NORMALIZED_V3_FILTER")
            with st.spinner("To uavhengige strategireplayer"):
                report,base,filtered,trace=compare_v3_filter(bars=bars,costs=costs,
                    strategy_key=runtime,timeframe=config.timeframe,
                    regime_timeframe=config.regime_timeframe,exit_timeframe=config.exit_timeframe,
                    start=start,end=end,kind=kind,policy=policy,phase=phase)
            st.session_state[key]=(signature,report,base,filtered)
        except Exception as exc:
            st.warning("Historisk replay ikke fullført: "+type(exc).__name__)
    saved=st.session_state.get(key)
    if saved is None:return
    if saved[0]!=signature:
        st.info("Innstillinger endret – beregn på nytt.")
        return
    _,report,base,filtered=saved
    a,b=report.rows
    cols=st.columns(3)
    cols[0].metric("Uten filter",f"{a['netto']:+.2f} pkt")
    cols[1].metric("Med filter",f"{b['netto']:+.2f} pkt")
    cols[2].metric("Historisk effekt",f"{b['netto']-a['netto']:+.2f} pkt")
    st.dataframe(list(report.rows),hide_index=True)
    st.caption(f"{report.start:%d.%m %H:%M}–{report.end:%d.%m %H:%M} UTC · "
               f"{report.observed_minutes}/{report.calendar_minutes} sammenhengende minuttintervaller. "
               "Oppvarmings-P/L utelatt; normalisert 1 pkt/tranche, maks 10 trancher. "
               "Spread er full bid/ask-avstand, halv per side; ingen kontoavkastning. "
               "Kunstig GAP_FLAT og ikke-likvidert sluttbeholdning er synlig i tabellen.")
    marks=[(a.at,a.nav_nok,b.nav_nok) for a,b in zip(base.points,filtered.points)
           if report.start<=a.at<=report.end]
    if marks:
        df=pd.DataFrame(marks,columns=["tid","Uten","Med"]).set_index("tid")
        st.line_chart(df-df.iloc[0])
    st.download_button("Eksporter historisk effekt",pd.DataFrame(report.rows).to_csv(index=False),
                       "v3-filtereffekt.csv",key=prefix+"csv")
