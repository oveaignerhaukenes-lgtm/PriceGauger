"""Channel hierarchy visualization and causal archive replay; no order access."""
from collections import defaultdict
from datetime import datetime,timedelta,timezone
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from instrument_registry_v2 import list_subscribed_sources_v2
from channel_trader_ui_v1 import load_archive
from channel_trader_hierarchy_v11 import observe_hierarchy, candidate, qualifies
from channel_trader_observer_v1 import WINDOWS

DASH={8:"dot",15:"dash",30:"solid",60:"longdash"}
COLORS={1:"#35cda1",-1:"#fa8383"}


def hierarchy_figure(result,start,scales,shadows=True):
    fig=go.Figure()
    groups=defaultdict(lambda: ([],[],[]))

    def envelope(track,first,last,kind):
        first=max(first,start)
        last=min(last,result.at)
        if first>=last or track.scale not in scales:
            return
        c=track.channel
        l0,h0=c.bounds(first)
        l1,h1=c.bounds(last)
        x,y,hover=groups[(track.scale,c.side,kind)]
        x.extend([first,last,last,first,first,None])
        y.extend([l0,l1,h1,h0,l0,None])
        detail=f"{track.scale}m · {track.identity} · v{c.version} · {kind}"
        hover.extend([detail]*5+[None])

    for segment in result.segments:
        t=segment.track
        envelope(t,t.channel.version_at,segment.end,"Historisk")
        if shadows and segment.reason=="adjusted":
            envelope(t,segment.end,segment.end+timedelta(minutes=5),"Skygge")
    for t in result.active:
        envelope(t,t.channel.version_at,result.at,"Aktiv")
    # Larger structures behind shorter ones; shadows behind real history.
    order={"Skygge":0,"Historisk":1,"Aktiv":2}
    for (n,side,kind),(x,y,hover) in sorted(groups.items(),
            key=lambda kv:(order[kv[0][2]],-kv[0][0],kv[0][1])):
        color=COLORS[side]
        shadow=kind=="Skygge"
        active=kind=="Aktiv"
        alpha=.13 if active else .075 if not shadow else .015
        rgb="53,205,161" if side>0 else "250,131,131"
        fig.add_trace(go.Scatter(x=x,y=y,text=hover,mode="lines",
            fill="toself",fillcolor=f"rgba({rgb},{alpha})",
            line=dict(color=color,width=(3 if n>=30 else 2.2) if not shadow else 1,
                      dash="dot" if shadow else DASH[n]),
            opacity=.95 if active else .70 if not shadow else .40,
            name=f"{n}m · {kind}",showlegend=False,
            hovertemplate="%{text}<br>%{x}<br>%{y:.2f}<extra></extra>"))
    x=[];y=[]
    for p in result.points:
        if p.at<start:
            continue
        if x and p.at-x[-1]>timedelta(minutes=1):
            x.append(p.at-timedelta(seconds=1));y.append(None)
        x.append(p.at);y.append(p.price)
    fig.add_trace(go.Scatter(x=x,y=y,mode="lines",name="1m sluttpris",
        line=dict(color="#d5dce5",width=2),connectgaps=False))
    for action,symbol,color,label in (
        ("FORMATION","triangle-up","#35cda1","Etablert"),
        ("ADJUST","diamond","#f0c35b","Justert"),
        ("BREAK","x","#fa8383","Brudd"),
        ("GAP","x","#9ba6b5","Datagap")):
        events=[e for e in result.events if e.at>=start and e.scale in scales and e.action==action]
        if not events:
            continue
        texts=[f"{e.scale}m · {e.reason} · {e.source}"
            +(f" · større likesinnet kanal består: {e.surviving_scales}" if e.surviving_scales else "")
            for e in events]
        fig.add_trace(go.Scatter(x=[e.at for e in events],y=[e.price for e in events],
            text=texts,mode="markers",marker=dict(symbol=symbol,size=[7 if e.scale<=15 else 11 for e in events],color=color),
            name=label,hovertemplate="%{text}<br>%{x}<br>%{y:.2f}<extra></extra>"))
    fig.update_layout(height=440,margin=dict(l=5,r=5,t=8,b=20),hovermode="closest",
        dragmode="pan",legend=dict(orientation="h",y=1.02,font=dict(size=10)),
        xaxis=dict(title="Tid (UTC)",range=[start,result.at],fixedrange=False),
        yaxis=dict(title=None,side="right",fixedrange=False),uirevision="hierarchy")
    return fig


def active_rows(result):
    tracks={t.scale:t for t in result.active}
    rows=[]
    for n in WINDOWS:
        t=tracks.get(n)
        if t is None:
            rows.append({"Skala":f"{n}m","Retning":"SEARCH","Alder min":None,
                "Helning pkt/min":None,"Bredde pkt":None,"Ortogonal":None,"Versjon":None})
            continue
        c=t.channel
        rows.append({"Skala":f"{n}m","Retning":"LONG" if c.side>0 else "SHORT",
            "Alder min":round((result.at-c.detected).total_seconds()/60,1),
            "Helning pkt/min":round(c.slope,2),"Bredde pkt":round(c.width,2),
            "Ortogonal":round(c.orthogonal_width,2),"Versjon":c.version})
    return rows


def render_hierarchy():
    st.caption("Channel Trader V1.1 · observasjon. Ingen ordre eller kontoforandringer.")
    chart=st.container()
    overview=st.container()
    with st.expander("Visning, marked og avspilling",expanded=False):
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
        source=st.selectbox("Eksakt instrument",sources,index=default,
            format_func=lambda s:f"{s.market_name} · UIC {s.provider_instrument_id}",key="channel11:source")
        hours=st.selectbox("Historikk (timer)",(1,2,3),index=1,key="channel11:hours")
        scales=st.multiselect("Vis skalaer",WINDOWS,default=[15,30],
            format_func=lambda n:f"{n} min",key="channel11:scales")
        shadows=st.checkbox("Skygger av gamle kanalversjoner",True,key="channel11:shadows")
        renderer=st.radio("Grafmiljø",("TradingView","Plotly (reserve)"),horizontal=True,key="channel11:renderer")
        playback=st.toggle("Historisk avspilling",False,key="channel11:playback")
        if playback:
            freeze_key="channel11:freeze"
            if freeze_key not in st.session_state or st.button("Frys nytt sluttpunkt",key="channel11:freeze-new"):
                st.session_state[freeze_key]=datetime.now(timezone.utc).replace(second=0,microsecond=0)
            now=st.session_state[freeze_key]
            st.caption(f"Fast arkivslutt: {now:%d.%m %H:%M} UTC")
            back=st.slider("Minutter tilbake",0,hours*60-1,0,key="channel11:back")
            seconds=st.slider("Sekunder før valgt minutt",0,59,0,key="channel11:seconds")
            cursor=now-timedelta(minutes=back,seconds=seconds)
            st.caption(f"Modelltid: {cursor:%d.%m %H:%M:%S} UTC")
        else:
            st.session_state.pop("channel11:freeze",None)
            now=datetime.now(timezone.utc)
            cursor=now
            auto=st.checkbox("Oppdater hvert 30. sekund",False,key="channel11:auto")
            if auto:
                st_autorefresh(interval=30000,key="channel11:refresh")
            st.button("Oppdater nå",key="channel11:manual")
    try:
        # Same warmup origin across all replay cursor positions.
        # Archive is reread, so later backfilled bars may change reconstruction.
        bars,quotes,start=load_archive(source,hours,now)
        result=observe_hierarchy(bars,quotes,cursor)
    except Exception as exc:
        chart.warning("Kan ikke hente kanaldata: "+type(exc).__name__+" · "+str(exc)[:160])
        return
    if not result.points:
        chart.info("Ingen ferdige minuttbarer før valgt tidspunkt.")
        return
    with chart:
        chart_key=f"channel11:{source.instrument_id}:{hours}:{playback}"
        if renderer=="TradingView":
            from channel_trader_tv_v1 import render_channel_tv
            render_channel_tv(bars,result,start,scales,shadows,key=chart_key)
            st.caption("1m OHLC med tidsstempel ved candle-lukking · norsk tid i grafen.")
        else:
            st.plotly_chart(hierarchy_figure(result,start,scales,shadows),use_container_width=True,
                config=dict(scrollZoom=True,displaylogo=False,displayModeBar=False),
                key=chart_key)
        st.caption("Grønn = stigende, rød = fallende. 8m prikket, 15m stiplet, "
            "30m heltrukket, 60m langstiplet. Trekant = etablert, diamant = justert, kryss = brudd/datagap. Historiske flater viser tidligere aktive grenser; "
            "svake skygger forlenger kun gammel geometri visuelt.")
    with overview:
        rows=active_rows(result)
        st.markdown("**Kanalstatus** · "+ " · ".join(
            f"{row['Skala']} {'↑' if row['Retning']=='LONG' else '↓' if row['Retning']=='SHORT' else '–'}"
            for row in rows))
        st.dataframe(rows,hide_index=True,use_container_width=True)
        last=result.last_bar
        fresh=last is not None and cursor-last<=timedelta(seconds=65)
        qfresh=result.last_quote is not None and cursor-result.last_quote<=timedelta(seconds=10)
        if not fresh:
            st.warning("Minuttdata foreldet ved modelltidspunktet.")
        if not qfresh:
            st.caption("Ingen fersk BBO ved modelltidspunktet; intraminuttbrudd kan være uobserverte.")
        st.caption(f"{source.market_name} · modelltid {cursor:%H:%M:%S} UTC · "
            f"siste ferdige bar {last:%H:%M:%S} UTC · {result.quote_count} gyldige BBO inkl. oppvarming")
    with st.expander("Kandidatstruktur og kanalhistorikk"):
        st.dataframe([dict(Skala=f"{c.window}m",Helning=round(c.slope,2),
            Bredde=round(c.width,2),Effektivitet=round(c.efficiency,3),
            Kvalitet=round(c.quality,3),Kvalifisert=qualifies(c)) for c in result.candidates],hide_index=True)
        st.dataframe([dict(Tid=e.at,Skala=e.scale,ID=e.identity,Hendelse=e.action,
            Grunn=e.reason,Kilde=e.source,Pris=e.price,
            Større_består=", ".join(str(n) for n in e.surviving_scales))
            for e in reversed(result.events) if e.at>=start],hide_index=True)
    st.caption("V1.1: uavhengige 8/15/30/60m spor, 1 bp tilpasningsmargin, "
        "0,5 bp bruddmargin. Begrenset vinkeljustering etter kontroll av gammel kanal. "
        "Større består betyr større aktivt spor i samme retning, ikke bevist geometrisk nesting. "
        "Avspilling modellerer minuttbarers tilgjengelighet ved lukking; etterreviderte/backfill-data "
        "kan endre rekonstruksjonen. Ingen permanent historikk, faktisk ordre eller kontinuerlig bruddvakt.")
