"""Manual observed-feed and historical PAPER comparison; never submits orders."""
from datetime import datetime, timedelta, timezone
from dataclasses import asdict
import pandas as pd
import streamlit as st
from database import connect
from autotrader_impulse_catcher_replay_v1 import prepare_impulse_quotes
from frozen_market_strategies_paper_v01 import CANDIDATES, OSLO, boundaries, replay_day, summarize

def render_frozen_market_research():
    st.subheader("Market Reversal v0.1 · fire låste PAPER-modeller")
    st.warning("Ikke LIVE-klar. Oppdagelsen brukte uregelmessige femminutters prisprøver. "
               "Her brukes et fast 5m-rutenett og lagret sekund-BBO; resultatene må verifiseres på nytt.")
    st.dataframe([dict(modell=c.key,side=c.side,hold_min=c.hold_minutes,
                       periode="Etter 15.30 Oslo" if c.phase==2 else "Alle faser",
                       regel=c.description) for c in CANDIDATES],hide_index=True)
    now=datetime.now(timezone.utc)
    today=now.astimezone(OSLO).date()
    day=st.date_input("Siste dato",today,max_value=today,key="frozen:day")
    count=st.slider("Antall kalenderdager",1,30,1,key="frozen:days")
    if st.button("Sjekk tilgjengelig sekundhistorikk",key="frozen:coverage"):
        try:
            with connect("pricegauger.db") as db:
                earliest=db.execute("""SELECT quote_at FROM lsim_hyper_quotes_1s WHERE provider_uic=4912 AND asset_type=\'CfdOnIndex\' ORDER BY quote_at ASC LIMIT 1""").fetchone()
                latest=db.execute("""SELECT quote_at FROM lsim_hyper_quotes_1s WHERE provider_uic=4912 AND asset_type=\'CfdOnIndex\' ORDER BY quote_at DESC LIMIT 1""").fetchone()
            st.session_state["frozen:coverage_result"]=(str(earliest["quote_at"]) if earliest else None,str(latest["quote_at"]) if latest else None)
        except Exception as exc:
            st.session_state.pop("frozen:coverage_result",None)
            st.error("Historikk kunne ikke leses: "+type(exc).__name__)
    if "frozen:coverage_result" in st.session_state:
        first,last=st.session_state["frozen:coverage_result"]
        st.write({"første_lagrede_BBO":first,"siste_lagrede_BBO":last})
        st.caption("Ytterpunktene beviser ikke kontinuerlig dekning; per-dag-tall rapporteres ved kjøring.")
    delay=st.selectbox("Forsinkelse etter signal (sek)",[300,5,10,15],key="frozen:delay",
                       help="300s ligner diagnostikkens neste 5m-prøve. 5–15s er et annet eksekusjonsscenario.")
    cost=st.number_input("Ekstra kostnad per rundtur (indekspoeng)",min_value=0.,value=2.,step=.5,key="frozen:cost")
    offset=st.selectbox("Forskyvning av 35m beslutningsklokke",[0,5,10,15,20,25,30],key="frozen:offset")
    st.caption("Fast 35m beslutningsklokke per fase, samme muligheter for alle modellene. "
               "LONG/FLAT eller SHORT/FLAT, ingen pyramidering. Ingen ordre eller strategibytte. "
               "Fasegrensene er forskningsvinduene i Oslo-tid, ikke dynamisk børskalender.")
    if st.button("Kjør / oppdater med lagret BBO",key="frozen:run"):
        all_rows=[];coverage=[]
        try:
            progress=st.progress(0.,text="Leser én avgrenset dag om gangen")
            for index,d in enumerate(day-timedelta(days=i) for i in range(count-1,-1,-1)):
                start,_,_,end=boundaries(d)
                asof=min(now,end)
                with connect("pricegauger.db") as db:
                    rows=db.execute("""SELECT quote_at,received_at,bid,ask FROM lsim_hyper_quotes_1s
                       WHERE provider_uic=4912 AND asset_type='CfdOnIndex'
                       AND quote_at>=? AND quote_at<=? ORDER BY quote_at LIMIT 120001""",
                       ((start-timedelta(minutes=65)).isoformat(),asof.isoformat())).fetchall()
                if len(rows)>120000:
                    raise ValueError("quote limit")
                quotes=prepare_impulse_quotes(rows)
                result=replay_day(quotes,d,asof=asof,delay_s=delay,extra_points=cost,offset_minutes=offset)
                all_rows.extend(result)
                coverage.append(dict(dato=str(d),rå_quotes=len(rows),gyldige_quotes=len(quotes),
                                     seneste_quote=quotes[-1].at if quotes else None))
                progress.progress((index+1)/count,text=f"{index+1}/{count} dager")
            st.session_state["frozen:result"]=(all_rows,coverage,now,delay,cost,offset,day,count)
        except Exception as exc:
            st.session_state.pop("frozen:result",None)
            st.error("Kunne ikke kjøre PAPER: "+type(exc).__name__)
    result=st.session_state.get("frozen:result")
    if result is None:return
    rows,coverage,at,used_delay,used_cost,used_offset,used_day,used_count=result
    st.caption(f"Siste kjøring {at.astimezone(OSLO):%Y-%m-%d %H:%M:%S} · {used_count} kalenderdager til {used_day} · delay {used_delay}s · ekstra {used_cost} pkt · offset {used_offset}m.")
    st.dataframe(coverage,hide_index=True)
    st.dataframe(summarize(rows),hide_index=True)
    if not rows:return
    df=pd.DataFrame([asdict(r) for r in rows])
    latest=df.sort_values("signal_at").groupby("model",as_index=False).tail(1)
    st.markdown("**Siste observerte PAPER-beslutning per modell**")
    st.dataframe(latest,hide_index=True)
    done=df[df.status=="COMPLETED"].copy()
    if not done.empty:
        done["dato"]=pd.to_datetime(done.exit_at,utc=True).dt.tz_convert(OSLO).dt.date
        daily=done.groupby(["dato","model"]).net.sum().unstack()
        st.markdown("**Daglig realisert PAPER-netto (punkter)**")
        st.dataframe(daily)
        st.line_chart(daily.fillna(0).cumsum())
    st.dataframe(df,hide_index=True)
    st.download_button("Last ned PAPER-resultat",df.to_csv(index=False),"market-reversal-paper.csv",mime="text/csv",key="frozen:csv")
    st.caption("MISSING / GAP / OPEN er ikke nullresultat eller realisert fortjeneste. "
               "Netto omfatter observert bid/ask og valgt ekstra kostnad, ikke verifiserte "
               "Saxo-fills, finansiering, margin, valuta eller kontoavkastning. "
               "Drawdown i tabellen er basert på avsluttede handler; MAE er ugunstigste observerte markering per fullført handel.")
