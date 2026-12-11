"""Channel overlays in the shared TradingView Lightweight Charts environment.

Display only. Minute OHLC is stamped at its CLOSE to align with the model
clock; gaps use whitespace, not synthetic prices. Second-resolution events
are drawn as primitives without introducing extra logical candles.
"""
from datetime import timedelta
from math import isfinite
from channel_trader_observer_v1 import utc, MINUTE


def _stamp(at):
    return int(utc(at).timestamp())


def build_channel_tv_payload(bars,result,start,scales,shadows=True):
    start=utc(start)
    first=((_stamp(start)+59)//60)*60
    last=(_stamp(result.at)//60)*60
    if last-first>4*3600:
        raise ValueError("channel chart exceeds bounded archive")
    observed={p.at for p in result.points}
    by={}
    for bar in bars:
        close=utc(bar.bar_time)+MINUTE
        t=_stamp(close)
        if close not in observed or not first<=t<=last:
            continue
        o,h,l,c=(float(getattr(bar,k)) for k in ("open","high","low","close"))
        if all(isfinite(x) and x>0 for x in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h:
            by[t]=dict(time=t,open=o,high=h,low=l,close=c)
    if not by:
        return {"candles":[],"channels":[],"events":[],"series":[]}
    candles=[by.get(t,{"time":t}) for t in range(first,last+1,60)]
    envelopes=[]
    def add(track,a,b,kind):
        a=max(utc(a),start)
        b=min(utc(b),result.at)
        if a>=b or track.scale not in scales:
            return
        c=track.channel
        # Preserve true epoch seconds (including fractional receipt time).
        l0,h0=c.bounds(a)
        l1,h1=c.bounds(b)
        envelopes.append(dict(start=a.timestamp(),end=b.timestamp(),low0=l0,high0=h0,
            low1=l1,high1=h1,scale=track.scale,side=c.side,version=c.version,
            identity=track.identity,kind=kind))
    for s in result.segments:
        add(s.track,s.track.channel.version_at,s.end,"history")
        if shadows and s.reason=="adjusted":
            add(s.track,s.end,s.end+timedelta(minutes=5),"shadow")
    for t in result.active:
        add(t,t.channel.version_at,result.at,"active")
    # Render historical geometry before current, widest scale behind smaller.
    order={"shadow":0,"history":1,"active":2}
    envelopes.sort(key=lambda v:(order[v["kind"]],-v["scale"],v["start"]))
    events=[dict(time=e.at.timestamp(),price=e.price,action=e.action,scale=e.scale,
        side=e.side,identity=e.identity) for e in result.events
        if start<=e.at<=result.at and e.scale in scales and isfinite(e.price)]
    return dict(title="Pris og kanaler",price_title="1m OHLC · lukketid",
        candles=candles,channels=envelopes,events=events,series=[],grid_start=first)


_CHANNEL_OVERLAY_JS = r"""
      // Exact time positions on a uniform minute grid, including whitespace.
      // Fractional logical index preserves second-level receipt timestamps.
      const xAt = t => chart.timeScale().logicalToCoordinate((t-payload.grid_start)/60);
      const yAt = p => candles.priceToCoordinate(p);
      const channels=payload.channels||[], events=payload.events||[];
      const dash={8:[2,4],15:[7,4],30:[],60:[12,5]};
      const color=s=>s>0?"#35cda1":"#fa8383";
      const finite=values=>values.every(v=>v!==null&&Number.isFinite(v));
      const geometryView={
        zOrder:()=>"bottom",
        renderer:()=>({draw:target=>target.useMediaCoordinateSpace(({context:ctx,mediaSize})=>{
          ctx.save();
          for(const c of channels){
            const x0=xAt(c.start),x1=xAt(c.end),l0=yAt(c.low0),h0=yAt(c.high0),
              l1=yAt(c.low1),h1=yAt(c.high1);
            if(!finite([x0,x1,l0,h0,l1,h1])||x1<0||x0>mediaSize.width)continue;
            const shadow=c.kind==="shadow",active=c.kind==="active";
            ctx.globalAlpha=active?.14:shadow?.025:.075;
            ctx.fillStyle=color(c.side);
            ctx.beginPath();ctx.moveTo(x0,l0);ctx.lineTo(x1,l1);
            ctx.lineTo(x1,h1);ctx.lineTo(x0,h0);ctx.closePath();ctx.fill();
            // Parallel boundaries only: no vertical walls or connected segments.
            ctx.globalAlpha=active?1:shadow?.38:.70;
            ctx.strokeStyle=color(c.side);ctx.lineWidth=shadow?1:active?2:1.5;
            ctx.setLineDash(shadow?[2,4]:(dash[c.scale]||[]));
            ctx.beginPath();ctx.moveTo(x0,l0);ctx.lineTo(x1,l1);
            ctx.moveTo(x0,h0);ctx.lineTo(x1,h1);ctx.stroke();
          }
          ctx.restore();
        })}
      };
      const eventView={
        zOrder:()=>"top",
        renderer:()=>({draw:target=>target.useMediaCoordinateSpace(({context:ctx,mediaSize})=>{
          ctx.save();ctx.lineWidth=1.5;
          for(const e of events){
            const x=xAt(e.time),y=yAt(e.price);
            if(!finite([x,y])||x<0||x>mediaSize.width||y<0||y>mediaSize.height)continue;
            const n=e.scale>=30?5:3.5;
            ctx.strokeStyle=e.action==="BREAK"?"#fa8383":e.action==="ADJUST"?"#f0c35b":
              e.action==="GAP"?"#9ba6b5":color(e.side);
            ctx.fillStyle=ctx.strokeStyle;
            ctx.beginPath();
            if(e.action==="BREAK"||e.action==="GAP"){
              ctx.moveTo(x-n,y-n);ctx.lineTo(x+n,y+n);ctx.moveTo(x-n,y+n);ctx.lineTo(x+n,y-n);ctx.stroke();
            }else if(e.action==="ADJUST"){
              ctx.moveTo(x,y-n);ctx.lineTo(x+n,y);ctx.lineTo(x,y+n);ctx.lineTo(x-n,y);ctx.closePath();ctx.fill();
            }else{
              ctx.moveTo(x,y-e.side*n);ctx.lineTo(x+n,y+e.side*n);ctx.lineTo(x-n,y+e.side*n);ctx.closePath();ctx.fill();
            }
          }
          ctx.restore();
        })}
      };
      try {
        candles.attachPrimitive({paneViews:()=>[geometryView,eventView]});
      } catch (err) {
        foot.textContent="Kanaloverlegg kunne ikke lastes. Velg Plotly-reservevisning.";
      }
"""


def build_channel_chart_js(base):
    anchor="      candles.setData(payload.candles);"
    if base.count(anchor)!=1:
        raise RuntimeError("Shared TradingView chart candle anchor changed")
    # Keep the established controls and viewport. Only this separate component
    # gets the overlay and a more compact default height.
    return base.replace(anchor,anchor+"\n"+_CHANNEL_OVERLAY_JS,1).replace(
        "logical: null, height: 520","logical: null, height: 440",1)


def render_channel_tv(bars,result,start,scales,shadows,*,key):
    import streamlit as st
    from live_sim_tv_charts_v1 import _TV_LAB_JS
    payload=build_channel_tv_payload(bars,result,start,scales,shadows)
    if not payload["candles"]:
        st.info("Ingen komplette OHLC-candles i valgt visningsvindu.")
        return
    component=st.components.v2.component("pricegauger_channel_tv_v1",
        js=build_channel_chart_js(_TV_LAB_JS),isolate_styles=False)
    component(key="channel-tv:"+key,data={"payload":payload,"state_key":"channel:"+key},
        height=720)
