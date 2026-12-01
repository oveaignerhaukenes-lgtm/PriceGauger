"""Manual, bounded historical Phase Resonance Gate PAPER lab."""
from datetime import datetime, timedelta, timezone
from dataclasses import asdict
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from instrument_registry_v2 import resolve_instrument_source_v2
from strategy_lab_v2_replay import ReplayCostsV2, replay_v3_strategy_v2
from phase_resonance_gate_v01 import GateConfig, compare, EXPLORATORY_CONFIGS
from autotrader_v3_macd_stoch_v21_split_v3 import LONG_KEY_V3_PRICE_HIST, SHORT_KEY_V3_PRICE_HIST

def _chart(ref,filtered,trace):
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=[p.at for p in ref.points],y=[p.price for p in ref.points],
                            name="Pris",line=dict(color="#888888")))
    start=None
    previous=None
    for m in trace:
        if previous is not None and m.at-previous>timedelta(minutes=1):
            if start is not None:
                fig.add_vrect(x0=start,x1=previous+timedelta(minutes=1),fillcolor="red",
                              opacity=.09,line_width=0)
            start=None
        if not m.allowed and start is None:start=m.at
        if m.allowed and start is not None:
            fig.add_vrect(x0=start,x1=m.at,fillcolor="red",opacity=.09,line_width=0)
            start=None
        previous=m.at
    if start is not None:fig.add_vrect(x0=start,x1=previous+timedelta(minutes=1),
                                     fillcolor="red",opacity=.09,line_width=0)
    for result,name,opacity in ((ref,"Virtuell",.42),(filtered,"Filtrert PAPER",1.)):
        for kinds,label,color,symbol in ((("OPEN","ADD"),"inn","#2ca02c","triangle-up"),
                                         (("CLOSE","REDUCE"),"ut","#d62728","triangle-down")):
            events=[e for e in result.events if e.kind in kinds]
            fig.add_trace(go.Scatter(x=[e.at for e in events],y=[e.price for e in events],
              mode="markers",name=name+" "+label,marker=dict(color=color,symbol=symbol,
              size=9,opacity=opacity),text=[e.reason for e in events]))
    fig.update_layout(height=450,hovermode="x unified",margin=dict(l=10,r=10,t=20,b=10))
    st.plotly_chart(fig,use_container_width=True)
    df=pd.DataFrame({"tid":[p.at for p in ref.points],"Ufiltrert PAPER":[p.nav_nok for p in ref.points],
                     "Filtrert PAPER":[p.nav_nok for p in filtered.points]}).set_index("tid")
    st.line_chart(df)

def render_phase_resonance_research():
    st.subheader("Phase Resonance Gate v0.1 · PAPER")
    st.warning("Historisk OHLC-replay, ikke LIVE eller kontinuerlig forward-simulering. "
               "Antatt spread og neste minutt-open, ingen finansiering/valuta/faktiske Saxo-fills. "
               "Dagens regimefilter og impulse-modifikator inngår ikke. Ingen ordre eller kontoendringer.")
    now=datetime.now(timezone.utc)
    end_date=st.date_input("UTC-dato",now.date(),max_value=now.date(),key="phase:date")
    side=st.radio("Strategi",("LONG","SHORT"),horizontal=True,key="phase:side")
    a,b,c=st.columns(3)
    tf=a.selectbox("Signal",("1m","2m","5m"),index=1,key="phase:tf")
    regime=b.selectbox("Internt regime",("2m","5m","10m","15m"),index=1,key="phase:r")
    exit_tf=c.selectbox("Exit",("1m","2m","5m"),index=1,key="phase:e")
    spread=st.number_input("Antatt spread (bps)",min_value=0.,value=4.,step=1.,key="phase:spread")
    st.caption("Fast 1–3 trancher i et normalisert punktscenario (ikke kontoavkastning). "
               "Hver kjøring inkluderer foregående UTC-dag for indikatoroppvarming; begge dager vises.")
    mode=st.radio("PAPER-filter",("AUTO","OPEN","CLOSED"),horizontal=True,key="phase:mode")
    cols=st.columns(3)
    window=cols[0].number_input("Vindu (min)",5,120,20,key="phase:w")
    attack=cols[1].number_input("Attack (min)",1,60,5,key="phase:a")
    release=cols[2].number_input("Release (min)",1,60,3,key="phase:rel")
    cols=st.columns(3)
    hold=cols[0].number_input("Hold (min)",0,120,5,key="phase:h")
    threshold=cols[1].number_input("Netto (pkt/tranche)",0.,100.,2.,key="phase:t")
    winners=cols[2].number_input("Vinnende runder",1,10,2,key="phase:n")
    grid=st.checkbox("Sammenlign 8 forhåndsdefinerte parameterkombinasjoner",key="phase:grid")
    st.caption("Ingen foretrukne verdier. Grid er eksplorativt, ikke uavhengig validering. "
               "Røde transparente intervaller = faseport stengt for ny eksponering; utganger tillates.")
    if st.button("Kjør historisk PAPER",key="phase:run"):
        st.session_state.pop("phase:result",None)
        try:
            end=min(now,datetime.combine(end_date+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc))
            start=datetime.combine(end_date-timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc)
            source=resolve_instrument_source_v2(provider="saxo",provider_instrument_id="4912",require_subscription=True)
            if source is None or source.asset_type!="CfdOnIndex":
                raise ValueError("exact subscribed Tech100 instrument unavailable")
            bars=CanonicalMarketBarStoreV2().load_instrument_range(instrument_id=source.instrument_id,
                start=start,end=end-timedelta(minutes=1),limit=3000)
            costs=ReplayCostsV2(point_value_nok=1.,spread_bps=spread,variable_fee_bps=0.,
                fixed_fee_nok=0.,lot_step=1.,max_lots=3.,starting_nav_nok=1000000.,source="POINT_SCENARIO")
            args=dict(bars=bars,costs=costs,strategy_key=LONG_KEY_V3_PRICE_HIST if side=="LONG" else SHORT_KEY_V3_PRICE_HIST,
                      timeframe=tf,regime_timeframe=regime,exit_timeframe=exit_tf)
            cfg=GateConfig(window,attack,release,hold,threshold,winners,mode)
            with st.spinner("Uavhengig ufiltrert og filtrert replay"):
                ref,filtered,trace=compare(**args,config=cfg)
                results=[]
                if grid:
                    for candidate in EXPLORATORY_CONFIGS:
                        _,result,marks=compare(**args,config=candidate,reference=ref)
                        results.append(dict(**asdict(candidate),
                            netto=result.points[-1].nav_nok-costs.starting_nav_nok,
                            ordreendringer=result.trades,drawdown_pct=result.drawdown_pct,
                            stengt_pct=100*sum(not m.allowed for m in marks)/len(marks)))
            st.session_state["phase:result"]=(ref,filtered,trace,results,cfg,end_date,side,tf,regime,exit_tf,spread)
        except Exception as exc:
            st.error("Replay ikke fullført: "+type(exc).__name__)
    saved=st.session_state.get("phase:result")
    if saved is None:return
    ref,filtered,trace,results,cfg,day,side,tf,r,e,spread=saved
    st.caption(f"Sist kjørt: {day} · {side} · S{tf}/R{r}/E{e} · spread {spread} bps · {cfg}")
    st.dataframe([dict(modell=name,netto=x.points[-1].nav_nok-1000000.,
                       ordreendringer=x.trades,drawdown_pct=x.drawdown_pct,
                       gaps=x.skipped_gaps,åpen_slutt=x.points[-1].lots)
                  for name,x in (("Ufiltrert",ref),("Filtrert",filtered))],hide_index=True)
    st.caption("Sluttresultat er mark-to-market ved siste close, ikke nødvendigvis realisert. "
               "Replayens kunstige GAP_FLAT er en begrensning og teller ikke som virtuell vinner/taper. "
               "Historisk gap-eksponering er derfor ikke realistisk verdsatt.")
    _chart(ref,filtered,trace)
    if results:st.dataframe(results,hide_index=True)
    st.download_button("Eksporter filterstatus",pd.DataFrame([asdict(m) for m in trace]).to_csv(index=False),
                       "phase-gate-paper.csv",key="phase:csv")
