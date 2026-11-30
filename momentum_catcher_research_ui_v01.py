"""Manual, read-only research surface for stored Tech100 market data."""
from datetime import datetime, timedelta, timezone, time
from zoneinfo import ZoneInfo
import streamlit as st
import pandas as pd
from database import connect
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from autotrader_impulse_catcher_replay_v1 import prepare_impulse_quotes
from autotrader_impulse_catcher_v14 import config_v14, ImpulseCatcherV14
from autotrader_ic14_cost_preview_v1 import estimate_costs
from momentum_catcher_paper_v01 import ClosedContext, momentum_preview, blocked_outcomes

OSLO=ZoneInfo("Europe/Oslo")
UTC=timezone.utc

def load_inputs(instrument,start,end,*,veto=False):
    qstart=start-timedelta(minutes=3) if not veto else start
    qend=end+timedelta(minutes=61) if veto else end
    qend=min(qend,datetime.now(UTC))
    with connect("pricegauger.db") as db:
        rows=db.execute("""SELECT quote_at,received_at,bid,ask FROM lsim_hyper_quotes_1s
            WHERE provider_uic=4912 AND asset_type='CfdOnIndex'
            AND quote_at>=? AND quote_at<=? ORDER BY quote_at LIMIT 120001""",
            (qstart.isoformat(),qend.isoformat())).fetchall()
        events=db.execute("""SELECT e.instance_id,e.strategy_key,e.decision_key,e.action,
              e.direction,e.state,e.blocked_at FROM pg_v3_regime_block_event_v1 e
            JOIN autotrader_v3_engine_instances i ON i.instance_id=e.instance_id
            WHERE i.uic=4912 AND i.asset_type='CfdOnIndex' AND i.instrument_id=?
              AND e.blocked_at>=? AND e.blocked_at<? ORDER BY e.blocked_at LIMIT 5001""",
            (instrument,start.isoformat(),end.isoformat())).fetchall() if veto else ()
    if len(rows)>120000 or len(events)>5000:
        raise ValueError("Datagrense; velg kortere vindu")
    bars=CanonicalMarketBarStoreV2("pricegauger.db").load_instrument_range(
        instrument_id=instrument,start=qstart-timedelta(minutes=62),end=end,limit=2000)
    return prepare_impulse_quotes(rows),ClosedContext(bars),tuple(dict(r) for r in events)

def window(prefix,max_hours):
    now=datetime.now(OSLO)
    day=st.date_input("Dato (Oslo)",now.date(),key=prefix+":date")
    hour=st.number_input("Starttime (Oslo)",min_value=0,max_value=23,value=0 if max_hours==24 else max(0,now.hour-3),key=prefix+":hour")
    length=st.slider("Timer",1,max_hours,max_hours if max_hours==24 else 3,key=prefix+":hours")
    start=datetime.combine(day,time(int(hour)),tzinfo=OSLO).astimezone(UTC)
    end=min(start+timedelta(hours=length),datetime.now(UTC))
    if end<=start:
        st.warning("Vinduet ligger i fremtiden.")
        return None,None
    return start,end

def report_row(label,report):
    return dict(modell=label,handler=len(report.trades),vinnere=report.wins,
                tapere=sum(t.net<0 for t in report.trades),
                netto_punkter=round(report.net,2),spread_punkter=round(report.spread,2),
                brutto_signal=round(report.gross,2),forsinkelsesdrag=round(report.delay_drag,2),
                ufullstendige=report.incomplete,utelatte=report.skipped,
                dekning=round(100*report.coverage,1),
                median_hold_s=(round(float(pd.Series([(t.exit_fill-t.entry_fill).total_seconds() for t in report.trades]).median()),1) if report.trades else None))

def baseline(quotes,context,side,start,end,er60,er30,sideways):
    model=ImpulseCatcherV14(config=config_v14(side))
    trace=[]
    for q in quotes:
        if q.at>end:break
        c=context.at(q.at);state=c.state(er60,er30) if c else "UNKNOWN"
        allow=start<=q.at and (state==("BULL" if side=="LONG" else "BEAR") or (sideways and state=="SIDEWAYS"))
        d=model.on_quote(q.at,q.bid,q.ask,allow_entry=allow)
        trace.append(dict(at=q.at,mid=q.mid,target=model.target,decision=d.reason if d else None))
    return trace

def render_momentum_research(instrument):
    st.subheader("Momentum Catcher v0.1 · PAPER")
    st.caption("LONG/FLAT og SHORT/FLAT. IC14-inngang med 15/30s armer, 5s attack, 30s cooldown. Normal exit ved retrace over gjennomsnittet av minst tre ferdig observerte motsatte prisben siste 60m (1m-close). Terskelen oppdateres bare ved nytt gunstig ekstrempunkt. Ingen timebasert tvangs-exit; datahull avbryter signalet. Ikke LIVE.")
    start,end=window("momentum",6)
    a,b,c=st.columns(3)
    er60=a.slider("60m ER-grense",.05,.60,.32,.01,key="momentum:er60")
    er30=b.slider("30m ER-grense",.05,.70,.42,.01,key="momentum:er30")
    multiple=c.slider("Retrace × snitt",.5,3.,1.,.25,key="momentum:multiple")
    sideways=st.checkbox("PAPER-scenario: tillat også SIDEWAYS",value=False,key="momentum:sideways")
    delay=st.slider("Antatt fill-forsinkelse (s)",1,15,5,key="momentum:delay")
    extra=st.number_input("Ekstra rundturkostnad (punkter)",min_value=0.,value=0.,key="momentum:extra")
    if start is None or not st.button("Kjør begge retninger og IC14-kontroll",key="momentum:run"):return
    try:
        quotes,ctx,_=load_inputs(instrument,start,end)
        if not quotes:st.warning("Ingen gyldig historisk BBO.");return
        rows=[];detail=[]
        for side in ("LONG","SHORT"):
            mc=momentum_preview(quotes,ctx,side=side,start=start,end=end,er60=er60,er30=er30,
                                allow_sideways=sideways,retrace_multiple=multiple)
            ic=baseline(quotes,ctx,side,start,end,er60,er30,sideways)
            for name,trace in (("Momentum "+side,mc),("IC14 "+side,ic)):
                rep=estimate_costs(quotes,trace,side=side,start=start,end=end,delay_s=delay,extra_points=extra,max_gap_s=8.)
                rows.append(report_row(name,rep))
                for t in rep.trades:
                    detail.append(dict(modell=name,entry=t.entry_fill.astimezone(OSLO),exit=t.exit_fill.astimezone(OSLO),
                                       hold_s=(t.exit_fill-t.entry_fill).total_seconds(),netto=t.net,spread=t.spread))
            df=pd.DataFrame([r for r in mc if r["at"]>=start])
            if not df.empty:
                st.write(side+" · pris og adaptiv exit")
                st.line_chart(df.set_index("at")[["mid","exit_price"]])
        st.dataframe(rows,hide_index=True)
        if detail:st.dataframe(detail,hide_index=True)
        st.caption("Netto = historisk BBO-spread + antatt forsinkelse/ekstrakostnad; punkter per enhet, ikke NOK eller faktisk P/L. Separat signalreplay; ikke verifisert brokerstate. Manglende/åpne handler utelates; sammenlign dekningsgrad og utelatte handler.")
    except Exception as exc:
        st.error("PAPER-analyse kunne ikke gjennomføres: "+type(exc).__name__)

def render_veto_research(instrument):
    st.subheader("Regimeveto · retrospektiv kostnadsanalyse")
    st.caption("Én faktisk registrert OPEN/ADD-veto per beslutningsnøkkel. Kontrafaktisk inngang ved første gyldige BBO etter valgt forsinkelse, utgang etter 5/15/30/60m. Hver hendelse behandles uavhengig. Dette er ikke en full V3-strategireplay; overlappende hypotetiske handler kan ikke summeres til portefølje-P/L.")
    start,end=window("veto",24)
    delay=st.slider("Antatt inngangsforsinkelse (s)",1,30,5,key="veto:delay")
    extra=st.number_input("Ekstra rundturkostnad (punkter)",min_value=0.,value=0.,key="veto:extra")
    if start is None or not st.button("Analyser faktiske blokkerte signaler",key="veto:run"):return
    try:
        quotes,ctx,events=load_inputs(instrument,start,end,veto=True)
        outcomes=blocked_outcomes(events,quotes,ctx,delay_s=delay,extra_points=extra)
        st.metric("Registrerte unike vetoer",len(events))
        if not outcomes:st.info("Ingen kvalifiserte vetoer i vinduet.");return
        df=pd.DataFrame(outcomes)
        df["utfall"]=df.net_points.map(lambda v:"UKJENT" if pd.isna(v) else "VINNER" if v>0 else "TAPER" if v<0 else "NULL")
        st.dataframe(df.groupby(["side","horizon_min","utfall"]).size().unstack(fill_value=0).reset_index(),hide_index=True)
        scenarios=[]
        for col,label in (("context_state","0.32/0.42"),("candidate_020","0.20/0.30"),("candidate_010","0.10/0.20")):
            for (side,h),g in df.groupby(["side","horizon_min"]):
                eligible=g[g[col]==("BULL" if side=="LONG" else "BEAR")]
                known=eligible.dropna(subset=["net_points"])
                scenarios.append(dict(ER=label,side=side,minutter=h,sluppet_gjennom=len(eligible),
                    vinnere=int((known.net_points>0).sum()),tapere=int((known.net_points<0).sum()),
                    ukjent=len(eligible)-len(known),median_netto=known.net_points.median() if len(known) else None,
                    ukjent_regime=int((g[col]=="UNKNOWN").sum())))
        st.markdown("**Tre forhåndsdefinerte ER-scenarioer · kun blokkerte hendelser**")
        st.dataframe(scenarios,hide_index=True)
        st.caption("Kandidater er ikke optimalisert eller godkjent; historiske 1m-barer rekonstruerer dagens klassifikator, ikke garantert original runtime-state. Vetoer uten BBO nær begge endepunktene er UKJENT. Full V3-replay og separat holdout trengs før kalibrering.")
        st.dataframe(df,hide_index=True)
        st.download_button("Eksporter utfall (CSV)",df.to_csv(index=False),"regimeveto-paper.csv",mime="text/csv",key="veto:csv")
    except Exception as exc:
        st.error("Kunne ikke lese/analyse historisk evidens: "+type(exc).__name__)
