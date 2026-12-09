"""On-demand Classic 2.1 historical research controls. No LIVE settings."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
import pandas as pd
import streamlit as st

from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from instrument_registry_v2 import list_subscribed_sources_v2
from classic_adaptive_research_v1 import ClassicProfile, MarketGate, AdaptiveConfig, study, classic_parity
from phase_resonance_gate_v01 import GateConfig, reference_marks
from strategy_lab_v2_replay import ReplayCostsV2, MAX_FILTER_EFFECT_BARS


def _controls(side):
    k="classic-adaptive:"+side+":"
    st.markdown("**Strategiprofil**")
    a,b,c=st.columns(3)
    tf=a.selectbox("Signalperiode",("1m","2m","3m","5m","10m","15m"),index=3,key=k+"tf")
    weight=b.slider("MACD-vekt %",0,100,70,key=k+"weight")
    confirm=c.number_input("Bekreftende candles",1,3,2,key=k+"confirm")
    a,b,c=st.columns(3)
    entry=a.number_input("Inngang",.01,.99,.22,.01,key=k+"entry")
    exit=b.number_input("Utgang",0.,.98,.10,.01,key=k+"exit")
    build=c.number_input("ADD-vekst",0.,.50,.02,.01,key=k+"build")
    with st.expander("Indre indikatorparametere",expanded=False):
        a,b,c=st.columns(3)
        fast=a.number_input("MACD rask",3,30,12,key=k+"fast")
        slow=b.number_input("MACD langsom",8,60,26,key=k+"slow")
        signal=c.number_input("MACD signal",2,25,9,key=k+"signal")
        a,b,c=st.columns(3)
        atr=a.number_input("ATR-periode",5,40,14,key=k+"atr")
        mult=b.number_input("ATR-multiplikator",.1,10.,2.,.1,key=k+"mult")
        scale=c.number_input("Stoch-skala",1.,100.,20.,1.,key=k+"scale")
        a,b=st.columns(2)
        stoch=a.number_input("Stoch K-periode",5,40,14,key=k+"stoch")
        sd=b.number_input("Stoch D-periode",2,8,3,key=k+"sd")
    st.markdown("**Markedsfilter · 30 min**")
    a,b,c=st.columns(3)
    efficiency=a.slider("Min. retningseffektivitet",0.,1.,0.,.05,key=k+"er")
    edge=b.slider("Maks. plassering mot ytterpunkt",0.,1.,1.,.05,key=k+"edge")
    move=c.number_input("Min. bevegelse (bps/min)",0.,100.,0.,.1,key=k+"move")
    st.caption("Standardverdiene lar alle innganger passere.")
    with st.expander("Fasefilter · selvstendig sammenligning",expanded=False):
        a,b,c=st.columns(3)
        window=a.number_input("Fasevindu (min)",2,120,20,key=k+"pw")
        attack=b.number_input("Attack (min)",1,60,5,key=k+"pa")
        release=c.number_input("Release (min)",1,60,3,key=k+"pr")
        a,b,c=st.columns(3)
        hold=a.number_input("Hold (min)",0,120,5,key=k+"ph")
        threshold=b.number_input("Netto terskel (pkt)",0.,100.,2.,key=k+"pt")
        winners=c.number_input("Vinnende runder",0,10,0,key=k+"pn")
        loss=st.checkbox("Veto ved to av tre tap",False,key=k+"pl")
    st.markdown("**Adaptiv seleksjon**")
    a,b,c,d=st.columns(4)
    aw=a.number_input("Målevindu (min)",30,720,240,30,key=k+"aw")
    ai=b.number_input("Evaluering (min)",5,60,15,5,key=k+"ai")
    n=c.number_input("Min. avsluttede runder",1,20,3,key=k+"an")
    delta=d.number_input("Min. forbedring (pkt)",0.,1000.,10.,5.,key=k+"ad")
    return dict(profile=dict(timeframe=tf,macd_weight=weight/100,entry=entry,exit=exit,build=build,
        confirmations=confirm,atr_period=atr,atr_multiplier=mult,stoch_period=stoch,
        stoch_d=sd,stoch_scale=scale,macd_fast=fast,macd_slow=slow,macd_signal=signal),
        market=dict(min_efficiency=efficiency,max_edge=edge,min_move_bps=move),
        phase=dict(window=window,attack=attack,release=release,hold=hold,threshold=threshold,
                   winners=winners,require_reference_flat=False,loss_episode_veto=loss),
        adaptive=dict(window=aw,interval=ai,minimum_episodes=n,improvement=delta))


def _series(result,costs,start,end):
    return pd.Series({m.at:m.equity for m in reference_marks(result,costs)
                      if start<=m.at<=end},dtype=float)


def _show_side(report,costs,start,end):
    profiles=report["profiles"]
    st.dataframe([{"Profil":k,**asdict(p)} for k,p in profiles.items()],hide_index=True)
    data=pd.DataFrame({k:_series(v,costs,start,end) for k,v in report["lanes"].items()}).dropna()
    if len(data)<2:
        st.warning("For få felles målepunkter i perioden.")
        return
    data=data-data.iloc[0]
    st.line_chart(data)
    rows=[]
    for k,r in report["lanes"].items():
        events=[e for e in r.events if data.index[0]<=e.at<data.index[-1]]
        rows.append({"Profil":k,"Netto pkt":round(float(data[k].iloc[-1]),2),
            "Drawdown pkt":round(float((data[k].cummax()-data[k]).max()),2),
            "Ordresteg":len(events),"Åpninger":sum(e.kind=="OPEN" for e in events),
            "Modellerte ordrekostnader":round(sum(e.cost_nok for e in events),2),
            "GAP_FLAT":sum(e.kind=="GAP_FLAT" for e in events),
            "Sluttbeholdning":r.points[-1].lots})
    st.dataframe(rows,hide_index=True)
    changes=[]
    eval_rows=[]
    for j in report["journal"]:
        if not start<=j["at"]<=end:
            continue
        row={"Tid UTC":j["at"],"Fra":j["previous"],"Til":j["selected"],"Hvorfor":j["reason"]}
        for k,value in j["scores"].items():
            row[k+" netto"]=round(value[0],2) if value else None
            row[k+" runder"]=value[1] if value else None
        if j["previous"]!=j["selected"]:
            a=asdict(profiles[j["previous"]]) if j["previous"] in profiles else {}
            b=asdict(profiles[j["selected"]]) if j["selected"] in profiles else {}
            row["Endringer"]="; ".join(f"{k}: {a.get(k,'—')} → {b.get(k,'—')}"
                for k in a.keys() | b.keys() if a.get(k)!=b.get(k))
            changes.append(row)
        eval_rows.append(row)
    st.markdown("**Parameterbytter og begrunnelse**")
    if changes:
        st.dataframe(changes,hide_index=True)
    else:
        st.caption("Ingen parameterbytter i måleperioden.")
    with st.expander("Alle evalueringer og kandidatresultater",expanded=False):
        st.dataframe(eval_rows,hide_index=True)
    return rows,eval_rows


def render_classic_adaptive_ui():
    st.subheader("Classic 2.1 · adaptiv PAPER")
    st.caption("To selvstendige retningsbaner. Historisk simulering på ferdige 1m-barer, "
               "fyll ved neste open; ingen LIVE-ordrer eller automatiske konfigurasjonsendringer.")
    try:
        sources=tuple(x for x in list_subscribed_sources_v2(provider="saxo")
                      if str(x.provider_instrument_id)=="4912" and x.asset_type=="CfdOnIndex")
    except Exception:
        st.warning("Instrumentregisteret er utilgjengelig.")
        return
    if not sources:
        st.warning("Ingen eksakt abonnert Tech100 (Saxo UIC 4912/CfdOnIndex).")
        return
    now=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    experiment=st.checkbox("Aktiver parameterforsøk",value=False,key="classic-adaptive:experiment",
        help="Av: låst originalprofil i begge retninger, uten filtre eller adaptiv seleksjon.")
    with st.form("classic-adaptive:form"):
        source=st.selectbox("Kanonisk instrument",sources,
            format_func=lambda x:f"{x.market_name} · {x.display_name} · UIC {x.provider_instrument_id}")
        a,b,c,d=st.columns(4)
        end_day=a.date_input("Siste UTC-dato",now.date(),max_value=now.date())
        days=b.selectbox("Kalenderdager",(1,3,7),index=1)
        spread=c.number_input("Full spread (bps)",0.,100.,4.,.5)
        max_lots=d.number_input("Maks trancher per bane",1,10,3)
        a,b=st.columns(2)
        fee=a.number_input("Ekstra gebyr per side (bps)",0.,100.,0.,.1)
        fixed=b.number_input("Fast gebyr (pkt/ordre)",0.,100.,0.,.1)
        long=short=None
        if experiment:
            left,right=st.tabs(("LONG","SHORT"))
            with left:
                long=_controls("LONG")
            with right:
                short=_controls("SHORT")
        else:
            st.caption("Kontrollmodus: original Classic 5m i begge baner. Markedsfilter, fasefilter og adaptiv seleksjon er av.")
        run=st.form_submit_button("Beregn kontroll og forsøk" if experiment else "Kontroller Classic-paritet",type="primary")
    if run:
        st.session_state.pop("classic-adaptive:report",None)
        try:
            end=min(now,datetime.combine(end_day+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc))
            start=datetime.combine(end_day-timedelta(days=days-1),datetime.min.time(),tzinfo=timezone.utc)
            if end<=start:
                raise ValueError("perioden har ikke startet")
            costs=ReplayCostsV2(1.,spread,fee,fixed,lot_step=1.,max_lots=float(max_lots),
                                starting_nav_nok=1e6,source="CLASSIC_ADAPTIVE_NORMALIZED")
            bars=CanonicalMarketBarStoreV2().load_instrument_range(
                instrument_id=int(source.instrument_id),start=start-timedelta(days=1),
                end=end-timedelta(minutes=1),limit=MAX_FILTER_EFFECT_BARS+1)
            with st.spinner("Tre uavhengige Classic-kontrollbaner"):
                parity,base,control_long,control_short=classic_parity(bars,costs,start=start,end=end)
            reports=None
            st.session_state["classic-adaptive:report"]=(start,end,costs,base,reports,len(bars),long,short,
                parity,control_long,control_short)
            if experiment and parity.status=="100 % SAMSVAR":
                lp,sp=[ClassicProfile(**x["profile"]) for x in (long,short)]
                markets=tuple(MarketGate(**x["market"]) for x in (long,short))
                phases=tuple(GateConfig(**x["phase"]) for x in (long,short))
                adaptive=tuple(AdaptiveConfig(**x["adaptive"]) for x in (long,short))
                with st.spinner("Uavhengig historisk PAPER-replay"):
                    base,reports=study(bars,costs,lp,sp,adaptive,markets,phases)
                st.session_state["classic-adaptive:report"]=(start,end,costs,base,reports,len(bars),long,short,
                    parity,control_long,control_short)
        except ValueError as exc:
            st.warning("Replay ikke fullført: "+str(exc))
        except Exception as exc:
            st.warning("Replay ikke fullført: "+type(exc).__name__)
    saved=st.session_state.get("classic-adaptive:report")
    if saved is None:
        return
    if len(saved)!=11:
        st.info("Beregn kontrollen på nytt med den nye paritetstesten.")
        return
    start,end,costs,base,reports,count,long_saved,short_saved,parity,control_long,control_short=saved
    st.caption(f"Sist beregnet: {start:%d.%m %H:%M}–{end:%d.%m %H:%M} UTC · "
        f"{count} 1m-barer inkl. oppvarming. Parametere i rapporten gjelder siste beregning.")
    st.caption("Normerte punkter per tranche, estimert spread/gebyr og sluttlikvidasjonsmarkering. "
        "Ingen finansiering, FX, faktiske fills eller historisk BBO-Impulse Exit. "
        "GAP_FLAT er en modellantakelse. Barer kan være etterrevidert. "
        "Oppvarmingens P/L utelates, men posisjoner kan videreføres.")
    st.markdown("**Kontroll · original mot LONG + SHORT**")
    if parity.status=="100 % SAMSVAR":
        st.success("100 % samsvar på alle observerte minuttpunkter og ordresteg.")
    elif parity.status=="AVVIK":
        st.error("AVVIK: parameterforsøket er sperret.")
    else:
        st.warning("Utilstrekkelig kontrollgrunnlag: krever avsluttet handel i begge retninger i måleperioden.")
    control=pd.DataFrame({"Original 2.1":_series(base,costs,start,end),
        "LONG":_series(control_long,costs,start,end),
        "SHORT":_series(control_short,costs,start,end)}).dropna()
    if len(control)>1:
        control=control-control.iloc[0]
        control["LONG + SHORT"]=control["LONG"]+control["SHORT"]
        cols=st.columns(3)
        for c,name in zip(cols,("Original 2.1","LONG + SHORT","LONG")):
            c.metric(name,f"{control[name].iloc[-1]:+.2f} pkt")
        st.metric("SHORT",f"{control['SHORT'].iloc[-1]:+.2f} pkt")
        st.line_chart(control[["Original 2.1","LONG + SHORT"]])
        st.line_chart(control[["LONG","SHORT"]])
        st.caption("De to øverste kurvene skal ligge helt oppå hverandre. Startkapital er trukket fra hver bane før summering.")
    st.dataframe([asdict(parity)],hide_index=True)
    st.caption("Paritet kontrollerer også oppvarmingsperioden. Avkastningsgrafene viser valgt måleperiode. "
        "100 % gjelder denne historiske replaymodellen, ikke bekreftede LIVE-fills.")
    if reports is None:
        return
    st.caption("LONG og SHORT har hver sitt eksponeringsmaksimum og skal ikke summeres "
               "som én konto eller sammenlignes med originalen som lik kapitalrisiko.")
    tabs=st.tabs(("LONG · resultater","SHORT · resultater"))
    exports={}
    for side,tab,name in ((1,tabs[0],"LONG"),(-1,tabs[1],"SHORT")):
        with tab:
            result=_show_side(reports[side],costs,start,end)
            if result:
                exports[name]={"summary":result[0],"evaluations":result[1]}
    st.download_button("Eksporter resultater og parameterlogg",
        json.dumps({"settings":{"LONG":long_saved,"SHORT":short_saved},
                    "parity":asdict(parity),"results":exports},default=str,ensure_ascii=False,indent=2),
        "classic-adaptive-paper.json","application/json")
