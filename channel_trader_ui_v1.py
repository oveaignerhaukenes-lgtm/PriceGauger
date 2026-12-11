"""Visual Channel Trader observer. Reads existing market archive on demand."""
from datetime import datetime,timedelta,timezone
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from database import connect
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from instrument_registry_v2 import list_subscribed_sources_v2
from channel_trader_observer_v1 import observe,utc,qualifies

MAX_QUOTES=15000


def load_archive(source,hours,now):
    start=now-timedelta(hours=hours)
    warm=start-timedelta(minutes=60)
    bars=CanonicalMarketBarStoreV2().load_instrument_range(
        instrument_id=int(source.instrument_id),start=warm,
        end=now-timedelta(minutes=1),limit=300)
    with connect() as db:
        quotes=db.execute("""SELECT quote_at,received_at,bid,ask
          FROM lsim_hyper_quotes_1s WHERE provider_uic=? AND asset_type=?
          AND quote_at>=? AND quote_at<=? AND received_at<=?
          ORDER BY quote_at LIMIT ?""",(int(source.provider_instrument_id),str(source.asset_type),
            warm.isoformat(),now.isoformat(),now.isoformat(),MAX_QUOTES+1)).fetchall()
    if len(quotes)>MAX_QUOTES:
        raise ValueError("For mange sekundkurser; velg kortere vindu.")
    return bars,[dict(q) for q in quotes],start


def load_observation(source,hours,now):
    bars,quotes,start=load_archive(source,hours,now)
    return observe(bars,quotes,now),start


def channel_figure(result,start,show_shadows=True):
    fig=go.Figure()
    pts=[p for p in result.points if p.at>=start]
    if pts:
        # Break plotted price across missing minutes, not fabricated interpolation.
        x=[];y=[]
        for p in pts:
            if x and p.at-x[-1]>timedelta(minutes=1):
                x.append(p.at-timedelta(seconds=1));y.append(None)
            x.append(p.at);y.append(p.price)
        fig.add_trace(go.Scatter(x=x,y=y,mode="lines",name="1m sluttpris",
            line=dict(color="#9ba6b5",width=2),connectgaps=False))
    def envelope(c,first,last,ghost=False,fit=False):
        first=max(first,start)
        if first>=last:
            return
        x=[first,last]
        low,high=zip(*(c.bounds(t) for t in x))
        color="#30b987" if c.side>0 else "#e47777"
        shade="rgba(48,185,135,0.10)" if c.side>0 else "rgba(228,119,119,0.10)"
        label=("Tilpasset historikk" if fit else "Tidligere kanal" if ghost else "Aktiv kanal")
        line=dict(color=color,width=1 if ghost or fit else 2,
                  dash="dot" if fit else "dash" if ghost else "solid")
        fig.add_trace(go.Scatter(x=x,y=low,mode="lines",line=line,opacity=.36 if ghost else .55 if fit else 1,
            name=label,showlegend=False,hovertemplate=label+" v"+str(c.version)+"<br>%{y:.2f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=x,y=high,mode="lines",line=line,opacity=.36 if ghost else .55 if fit else 1,
            fill="tonexty",fillcolor=shade if not ghost and not fit else "rgba(140,150,160,0.025)",
            name=label,showlegend=False,hovertemplate=label+" v"+str(c.version)+"<br>%{y:.2f}<extra></extra>"))
    for v in result.revisions:
        if not show_shadows:
            continue
        # A shadow is the exact old geometry, extended up to 5 minutes after
        # adjustment for visual comparison only, never used for new decisions.
        end=v.end
        if show_shadows and v.reason=="tightened parallel envelope":
            end=min(result.at,end+timedelta(minutes=5))
        envelope(v.channel,v.channel.version_at,end,ghost=True)
    c=result.active
    if c:
        envelope(c,c.version_at,result.at)
        if c.version==1:
            envelope(c,c.origin,c.detected,fit=True)
    styles={"FORMATION":("triangle-up","#30b987","Kanal etablert"),
            "ADJUST":("diamond","#dca851","Justert"),
            "BREAK":("x","#e47777","Brudd"),
            "GAP":("x","#9ba6b5","Databrudd")}
    for action,(symbol,color,label) in styles.items():
        events=[e for e in result.events if e.action==action and e.at>=start]
        if events:
            fig.add_trace(go.Scatter(x=[e.at for e in events],y=[e.price for e in events],
                text=[e.reason+" · "+e.source for e in events],mode="markers",
                marker=dict(symbol=symbol,size=10,color=color),name=label,
                hovertemplate="%{x}<br>%{y:.2f}<br>%{text}<extra></extra>"))
    fig.update_layout(height=540,margin=dict(l=8,r=8,t=12,b=8),
        hovermode="closest",dragmode="pan",legend=dict(orientation="h",y=1.02),
        xaxis=dict(title="Tid (UTC)",rangeslider=dict(visible=False)),
        yaxis=dict(title="Pris",side="right"),uirevision="channel-v1")
    return fig


def render_channel_trader():
    model=st.radio("Kanalmodell",("V1.1 · kanalhierarki","V1 · kontroll"),
        horizontal=True,key="channel:model")
    if model.startswith("V1.1"):
        from channel_trader_ui_v11 import render_hierarchy
        render_hierarchy()
        return
    render_v1()


def render_v1():
    st.subheader("Channel Trader · observasjon v1")
    st.caption("Geometrisk strategiobservatør. Ingen ordre, manuelle kanalendringer, "
        "nye Saxo-kall eller lagring. Kanalgrensene er modellhypoteser, ikke handelssignaler som er validert.")
    try:
        sources=list_subscribed_sources_v2(provider="saxo")
    except Exception as exc:
        st.warning("Instrumentregister utilgjengelig: "+type(exc).__name__)
        return
    if not sources:
        st.info("Ingen abonnerte instrumenter.")
        return
    default=next((i for i,s in enumerate(sources)
        if str(s.provider_instrument_id)=="4912" and s.asset_type=="CfdOnIndex"),0)
    source=st.selectbox("Marked / eksakt instrument",sources,index=default,
        format_func=lambda s:f"{s.market_name} · {s.display_name} · UIC {s.provider_instrument_id}",
        key="channel:source")
    a,b,c=st.columns(3)
    hours=a.selectbox("Vis siste timer",(1,2,3),index=1,key="channel:hours")
    shadows=b.checkbox("Vis tidligere kanalgrenser",True,key="channel:shadows")
    auto=c.checkbox("Oppdater hvert 30. sekund",False,key="channel:auto")
    if auto:
        st_autorefresh(interval=30000,key="channel:refresh-timer")
    st.button("Oppdater observasjon",key="channel:refresh")
    now=datetime.now(timezone.utc)
    try:
        result,start=load_observation(source,hours,now)
    except Exception as exc:
        st.warning("Kan ikke hente kanaldata: "+type(exc).__name__+" · "+str(exc)[:180])
        return
    if not result.points:
        st.info("Ingen ferdige minuttbarer i valgt vindu.")
        return
    c=result.active
    latest=result.last_bar
    fresh=latest is not None and now-latest<=timedelta(seconds=65)
    quote_fresh=result.last_quote is not None and now-result.last_quote<=timedelta(seconds=10)
    a,b,d,e=st.columns(4)
    a.metric("Kanal",("STIGENDE" if c.side>0 else "FALLENDE") if c else ("SEARCH" if fresh else "DATA STALE"))
    b.metric("Observert kanalalder",f"{(now-c.detected).total_seconds()/60:.1f} min" if c else "—")
    d.metric("Helning",f"{c.slope:+.2f} pkt/min" if c else "—")
    e.metric("Versjon",str(c.version) if c else "—")
    st.plotly_chart(channel_figure(result,start,shadows),use_container_width=True,
        config=dict(scrollZoom=True,displaylogo=False),key="channel:chart:"+str(source.instrument_id))
    st.caption("Heltrukne grenser = aktiv versjon. Svake stiplede grenser = avsluttede/erstattede versjoner. "
        "Prikket før etablering = tilpasningsvindu, ikke kjent kanal på det tidspunktet. "
        "Gamle justerte grenser forlenges visuelt opptil 5 min. Markører viser modellens tidspunkt for etablering, innsnevring og brudd.")
    if c:
        a,b,d,e=st.columns(4)
        a.metric("Vertikal bredde",f"{c.width:.2f} pkt")
        b.metric("Ortogonal bredde",f"{c.orthogonal_width:.2f} norm. enheter")
        d.metric("Vinkel",f"{c.angle:+.1f}°")
        e.metric("Fremdrift / bredde",f"{abs(c.slope)*(now-c.detected).total_seconds()/60/c.width:.2f}")
        st.caption(f"Oppdaget {c.detected:%H:%M:%S} UTC · tilpasningsvindu {c.window} min · "
            "fast geometrisk skala: 1 min og 1 bp av referansepris. Vinkel/bredde er uavhengig av zoom. "
            "Helningen låses; kanaljusteringer kan bare snevre inn parallelle grenser.")
    st.caption(f"Siste ferdige bar {latest:%d.%m %H:%M:%S} UTC · "
        f"{result.quote_count} gyldige arkiverte BBO i vindu inkl. oppvarming · "
        f"siste BBO-mottak {result.last_quote.isoformat() if result.last_quote else 'ingen'}.")
    if not fresh:
        st.warning("Minuttdata er foreldet. Ingen aktiv kanal kan bekreftes nå.")
    if not quote_fresh:
        st.warning("Ingen fersk sekundkurs. Brudd mellom minuttlukkinger kan være uobserverte.")
    with st.expander("Kanalstruktur på flere skalaer",expanded=True):
        st.dataframe([dict(vindu=f"{v.window}m",retning="LONG" if v.side>0 else "SHORT",
            helning_pkt_min=round(v.slope,3),bredde_pkt=round(v.width,3),
            ortogonal_bredde=round(v.orthogonal_width,3),effektivitet=round(v.efficiency,3),
            kvalitet=round(v.quality,3),kvalifisert=qualifies(v)) for v in result.candidates],hide_index=True)
    with st.expander("Kanalhistorikk og begrunnelse",expanded=False):
        st.dataframe([dict(tid=e.at,handling=e.action,grunn=e.reason,pris=e.price,
            retning="LONG" if e.side>0 else "SHORT",kilde=e.source)
            for e in reversed(result.events) if e.at>=start],hide_index=True)
    st.caption("Kanalhistorikken rekonstrueres fra et begrenset rullerende vindu og kan endres ved "
        "etterreviderte/backfill-barrer eller når eldre oppvarming faller ut. "
        "Sekundbrudd registreres på mottakstid for observerte kurser; ikke kontinuerlig sanntidsvakt, "
        "ikke faktiske fills. Kanalalder regnes fra modellens første deteksjon i rekonstruksjonen.")
