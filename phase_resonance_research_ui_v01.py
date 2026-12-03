"""Manual, bounded historical Phase Resonance Gate PAPER lab."""
from datetime import datetime, timedelta, timezone
from dataclasses import asdict
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from instrument_registry_v2 import resolve_instrument_source_v2
from strategy_lab_v2_replay import ReplayCostsV2, replay_v3_strategy_v2, MAX_FILTER_EFFECT_BARS
from phase_resonance_gate_v01 import GateConfig, compare, MINUTE_CONFIGS
from phase_resonance_batch_v01 import CLOCKS, run_day, summarize
from historical_filter_effect_v1 import historical_effect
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
    end_date=st.date_input("Siste UTC-dato",now.date(),max_value=now.date(),key="phase:date")
    days=st.selectbox("Evalueringsperiode (kalenderdager)",(1,3,7),index=0,key="phase:days")
    side=st.radio("Strategi",("LONG","SHORT"),horizontal=True,key="phase:side")
    a,b,c=st.columns(3)
    tf=a.selectbox("Signal",("1m",)+CLOCKS,index=1,key="phase:tf")
    regime=b.selectbox("Internt regime",("2m","5m","10m","15m","30m","1h"),index=1,key="phase:r")
    exit_tf=c.selectbox("Exit",("1m","2m","5m","10m","15m","30m","1h"),index=1,key="phase:e")
    spread=st.number_input("Antatt spread (bps)",min_value=0.,value=4.,step=1.,key="phase:spread")
    cols=st.columns(2)
    fee_bps=cols[0].number_input("Ekstra gebyr per side (bps)",0.,100.,0.,key="phase:fee")
    fixed_fee=cols[1].number_input("Fast gebyr per ordre (normaliserte pkt)",0.,100.,0.,key="phase:fixed")
    st.caption("Fast 1–3 trancher, 1 normalisert enhet per punkt/tranche; ikke NOK eller kontoavkastning. "
               "Spread er hele bid/ask-avstanden, belastet halvparten per side. Gebyr kommer i tillegg. "
               "4 bps er en antakelse, ikke målt Saxo-spread; test lavere/høyere kostnad ved behov. "
               "Foregående UTC-dag er oppvarming, ekskludert fra effektregnskapet.")
    mode=st.radio("PAPER-filter",("AUTO","OPEN","CLOSED"),horizontal=True,key="phase:mode")
    cols=st.columns(3)
    window=cols[0].number_input("Vindu (min)",2,120,20,key="phase:w")
    attack=cols[1].number_input("Attack (min)",1,60,5,key="phase:a")
    release=cols[2].number_input("Release (min)",1,60,3,key="phase:rel")
    cols=st.columns(3)
    hold=cols[0].number_input("Hold (min)",0,120,5,key="phase:h")
    threshold=cols[1].number_input("Netto (pkt/tranche)",0.,100.,2.,key="phase:t")
    winners=cols[2].number_input("Vinnende runder",0,10,0,key="phase:n")
    strict=st.checkbox("Krev flat virtuell referanse før ny inngang",value=True,key="phase:flat")
    loss_veto=st.checkbox("Ekstra veto ved to av tre tapende virtuelle handler",value=False,key="phase:lv")
    grid=st.checkbox("Sammenlign 20 minuttbaserte parameterkombinasjoner (kun 1 dag)",key="phase:grid",disabled=days!=1) and days==1
    st.caption("Ingen foretrukne verdier. Grid er eksplorativt, ikke uavhengig validering. "
               "Røde transparente intervaller = faseport stengt for ny eksponering; utganger tillates.")
    settings=(end_date,days,side,tf,regime,exit_tf,spread,fee_bps,fixed_fee,mode,window,attack,release,hold,threshold,winners,strict,loss_veto,grid)
    if st.button("Beregn historisk effekt",key="phase:run"):
        st.session_state.pop("phase:effect_v1",None)
        try:
            end=min(now,datetime.combine(end_date+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc))
            evaluation_start=datetime.combine(end_date-timedelta(days=days-1),datetime.min.time(),tzinfo=timezone.utc)
            start=evaluation_start-timedelta(days=1)
            source=resolve_instrument_source_v2(provider="saxo",provider_instrument_id="4912",require_subscription=True)
            if source is None or source.asset_type!="CfdOnIndex":
                raise ValueError("exact subscribed Tech100 instrument unavailable")
            bars=CanonicalMarketBarStoreV2().load_instrument_range(instrument_id=source.instrument_id,
                start=start,end=end-timedelta(minutes=1),limit=(days+1)*1440)
            costs=ReplayCostsV2(point_value_nok=1.,spread_bps=spread,variable_fee_bps=fee_bps,
                fixed_fee_nok=fixed_fee,lot_step=1.,max_lots=3.,starting_nav_nok=1000000.,source="POINT_SCENARIO")
            args=dict(bars=bars,costs=costs,strategy_key=LONG_KEY_V3_PRICE_HIST if side=="LONG" else SHORT_KEY_V3_PRICE_HIST,
                      timeframe=tf,regime_timeframe=regime,exit_timeframe=exit_tf,
                      max_bars=MAX_FILTER_EFFECT_BARS)
            cfg=GateConfig(window,attack,release,hold,threshold,winners,mode,strict,loss_veto)
            cache={}
            with st.spinner("Uavhengig ufiltrert og filtrert replay"):
                ref,filtered,trace=compare(**args,config=cfg,decision_cache=cache)
                effect=historical_effect(ref,filtered,start=evaluation_start,end=end)
                results=[]
                if grid:
                    for candidate in MINUTE_CONFIGS:
                        _,result,marks=compare(**args,config=candidate,reference=ref,decision_cache=cache)
                        candidate_effect=historical_effect(ref,result,start=evaluation_start,end=end)
                        row=candidate_effect.rows[1]
                        results.append(dict(**asdict(candidate),**row,
                            delta=row["netto"]-candidate_effect.rows[0]["netto"],
                            stengt_pct=100*sum(not m.allowed for m in marks)/len(marks)))
            st.session_state["phase:effect_v1"]=(ref,filtered,trace,results,effect,settings)
        except Exception as exc:
            st.error("Replay ikke fullført: "+type(exc).__name__)
    saved=st.session_state.get("phase:effect_v1")
    if saved is None:
        _batch_panel(now)
        return
    ref,filtered,trace,results,effect,previous_settings=saved
    if previous_settings!=settings:
        st.info("Innstillingene er endret. Beregn på nytt for å se effekten av de nye verdiene.")
        _batch_panel(now)
        return
    base,chosen=effect.rows
    cols=st.columns(3)
    cols[0].metric("Uten filter (pkt)",f"{base['netto']:+.2f}")
    cols[1].metric("Med filter (pkt)",f"{chosen['netto']:+.2f}")
    cols[2].metric("Historisk effekt (pkt)",f"{chosen['netto']-base['netto']:+.2f}")
    st.caption(f"Felles observerte markeringer: {effect.start:%Y-%m-%d %H:%M} – "
               f"{effect.end:%Y-%m-%d %H:%M} UTC. {effect.observed_minutes}/{effect.calendar_minutes} "
               "sammenhengende minuttintervaller av kalenderperioden (inkl. stengt marked).")
    st.dataframe(list(effect.rows),hide_index=True)
    if any(row["gap_flat"] for row in effect.rows):
        st.warning("Kunstige GAP_FLAT inngår i estimatet; faktisk gap-eksponering er ukjent.")
    st.caption("Netto = endring i mark-to-market etter modellerte kostnader. Brutto = netto + "
               "belastede kostnader i intervallet; ikke nødvendigvis realisert. Åpne posisjoner "
               "ved slutt er ikke likvidert. Ingen faktiske fills, finansiering eller FX; "
               "eksekusjon antas ved neste observerte minutt-open. Grafen inkluderer oppvarming.")
    st.download_button("Eksporter historisk effekt",pd.DataFrame(effect.rows).to_csv(index=False),
                       "historisk-filtereffekt.csv",key="phase:effect_csv")
    _chart(ref,filtered,trace)
    if results:st.dataframe(results,hide_index=True)
    st.download_button("Eksporter filterstatus",pd.DataFrame([asdict(m) for m in trace]).to_csv(index=False),
                       "phase-gate-paper.csv",key="phase:csv")
    _batch_panel(now)


def _batch_panel(now):
    st.divider()
    st.subheader("Kronologisk minutt-test · begge retninger")
    st.caption("20 faste kandidater, separat kalibrering og senere test. "
               "Hver UTC-dag kjøres med foregående dag som oppvarming. "
               "Resultater er uavhengige PAPER-scenarier, ikke kontorente. "
               "En 60m-klokke kan mangle tilstrekkelig warmup på korte dager. "
               "Svært lav deltakelse eller manglende baseline gir ikke en godkjent kandidat.")
    start=st.date_input("Første kalibreringsdato (UTC)",now.date()-timedelta(days=6),
                        max_value=now.date()-timedelta(days=2),key="phase:batch_start")
    cols=st.columns(2)
    train=cols[0].number_input("Kalibreringsdager (kalender)",1,3,2,key="phase:batch_train")
    test=cols[1].number_input("Påfølgende testdager (kalender)",1,3,2,key="phase:batch_test")
    cols=st.columns(3)
    tf=cols[0].selectbox("Signal",CLOCKS,index=0,key="phase:batch_tf")
    regime=cols[1].selectbox("Internt regime",("2m","5m","10m","15m","30m","1h"),index=1,key="phase:batch_r")
    exit_tf=cols[2].selectbox("Exit",("1m","2m","5m","10m","15m","30m","1h"),index=1,key="phase:batch_e")
    spread=st.number_input("Spread i batch (bps)",0.,100.,4.,key="phase:batch_spread")
    if st.button("Kjør minutt-test",key="phase:batch_run"):
        st.session_state.pop("phase:batch",None)
        if start+timedelta(days=train+test)>now.date():
            st.error("Velg bare avsluttede UTC-dager.")
        else:
            rows=[]
            skipped=[]
            progress=st.progress(0)
            try:
                source=resolve_instrument_source_v2(provider="saxo",provider_instrument_id="4912",require_subscription=True)
                if source.asset_type!="CfdOnIndex":raise ValueError("wrong instrument")
                costs=ReplayCostsV2(1.,spread,0.,0.,lot_step=1.,max_lots=3.,
                                    starting_nav_nok=1000000.,source="POINT_SCENARIO")
                store=CanonicalMarketBarStoreV2()
                for i in range(train+test):
                    day=start+timedelta(days=i)
                    midnight=datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc)
                    bars=store.load_instrument_range(instrument_id=source.instrument_id,
                       start=midnight-timedelta(days=1),end=midnight+timedelta(minutes=1439),limit=3000)
                    if not any(midnight<=datetime.fromisoformat(str(b.bar_time).replace("Z","+00:00"))
                               <midnight+timedelta(days=1) for b in bars):
                        skipped.append(str(day)+": ingen dagsbarer")
                    else:
                        for key in (LONG_KEY_V3_PRICE_HIST,SHORT_KEY_V3_PRICE_HIST):
                            group=run_day(bars=bars,costs=costs,strategy_key=key,timeframe=tf,
                                regime_timeframe=regime,exit_timeframe=exit_tf,day=day)
                            for row in group:
                                row["split"]="KALIBRERING" if i<train else "TEST"
                            if not group:skipped.append(str(day)+": "+key+" uten målegrunnlag")
                            rows.extend(group)
                    progress.progress((i+1)/(train+test))
                st.session_state["phase:batch"]=(rows,skipped,tf,regime,exit_tf,spread,start,train,test)
            except Exception as exc:
                st.error("Batch avbrutt: "+type(exc).__name__)
    batch=st.session_state.get("phase:batch")
    if batch is None:return
    rows,skipped,tf,regime,exit_tf,spread,start,train,test=batch
    st.caption(f"Sist kjørt: {start} · {train}+{test} dager · S{tf}/R{regime}/E{exit_tf} · {spread} bps")
    if skipped:st.warning("Utelatt: "+"; ".join(skipped))
    if not rows:
        st.warning("Ingen målbare dagsresultater.")
        return
    st.dataframe([dict(candidate=i,**asdict(c)) for i,c in enumerate(MINUTE_CONFIGS)],hide_index=True)
    for split in ("KALIBRERING","TEST"):
        st.markdown("**"+split+"**")
        summary=summarize([r for r in rows if r["split"]==split])
        st.dataframe(summary,hide_index=True)
    st.caption("Deltakelsesflagget er bare en forhåndsdefinert 20 % minimumssjekk, "
               "ikke en lønnsomhetsgodkjenning. Åpne sluttposisjoner verdsettes med estimert lukkekostnad. "
               "Dager med gap eller manglende midnatt vises som ufullstendige; GAP_FLAT er kunstig. "
               "Ingen kandidat velges automatisk på testdata.")
    st.download_button("Eksporter alle dagsresultater",pd.DataFrame(rows).to_csv(index=False),
                       "phase-minute-batch.csv",key="phase:batch_csv")
