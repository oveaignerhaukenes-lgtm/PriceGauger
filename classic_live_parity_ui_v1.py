"""On-demand LIVE Classic control view; no LIVE configuration writes."""
from datetime import datetime,timedelta,timezone
import pandas as pd
import streamlit as st

from classic_live_parity_v1 import (
    KEYS,SIDES,discover,validate_cohort,config_check,load_comparison,return_correlation,
)


def _frame(rows):
    return pd.DataFrame(rows).set_index("at") if rows else pd.DataFrame()


def _metric(rows,field):
    samples=[r for r in rows if r["complete"]]
    if not samples:
        return "—"
    n=sum(r[field+"_match"] for r in samples)
    return f"{100*n/len(samples):.1f} % · {n}/{len(samples)}"


def _chart(frame,columns):
    if not frame.empty and all(c in frame.columns for c in columns):
        st.line_chart(frame[list(columns)])
    else:
        st.caption("Ingen sammenlignbare målinger ennå.")


def render_classic_live_parity():
    st.subheader("LIVE-kontroll · A + B mot C")
    st.caption("Kun lesing av eksisterende LIVE-telemetri og Saxo-kontosnapshots. "
               "Ingen ordre, nye Saxo-kall eller databasetabeller.")
    try:
        available=discover()
    except Exception as exc:
        st.warning("Kan ikke lese kontrolloppsettet: "+type(exc).__name__)
        return
    cohort={}
    for k in SIDES:
        options=[r for r in available if r["strategy_key"]==KEYS[k]]
        if not options:
            st.info(f"Mangler {k} med riktig Classic-strategi. Kontroller lagret V3-oppsett.")
            return
        cohort[k]=st.selectbox(f"{k} · {dict(A='LONG',B='SHORT',C='original')[k]}",
            options,format_func=lambda r:f"{r['account_id']} · {r['market_name']} · {r['instance_id'][:8]}",
            key="classic-live-parity:"+k) if len(options)>1 else options[0]
    try:
        earliest=validate_cohort(cohort)
        cfg=config_check(cohort)
    except (ValueError,KeyError,TypeError) as exc:
        st.warning("Ugyldig kontrolloppsett: "+str(exc))
        return
    st.dataframe(cfg,hide_index=True)
    st.caption("Filterstatus gjelder lagret oppsett nå; ikke bevis på uendret historisk policy. "
               "SHADOW påvirker ikke ordrene. STOP, LIVE-regime, ulikt tapsvern eller ulike "
               "kapitalrammer kan gi reelle forskjeller. Behold ordinære ordre- og risikovern.")
    if not all(r["armed"] and r["mode"]=="Manuell" for r in cfg):
        st.warning("Ikke alle tre er armert i Manuell-modus.")
    if (len({r["modifiers"] for r in cfg})!=1 or
        len({(r["budget"],r["exposure"]) for r in cfg})!=1 or
        any(r["regime"]=="LIVE" or r["stop"]!="GO" for r in cfg)):
        st.warning("Filter-/kapitalvilkår kan avvike. Råsignal og godkjent mål vises separat.")
    hours=st.selectbox("Målevindu (timer)",(6,12,24,48),index=2,key="classic-live-parity:hours")
    now=datetime.now(timezone.utc)
    start=max(earliest,now-timedelta(hours=hours))
    st.caption(f"Felles målevindu fra {start:%d.%m %H:%M:%S} UTC "
               f"(aldri før siste lagrede strategioppsett). Oppdater for nye målinger.")
    st.button("Oppdater kontroll",key="classic-live-parity:refresh")
    if start>=now:
        st.info("Venter på nye målinger etter konfigurasjonsendringen.")
        return
    try:
        data=load_comparison(cohort,start,now)
    except Exception as exc:
        st.warning("Kontrolldata ikke tilgjengelig: "+type(exc).__name__)
        return
    signals=data["signals"]
    matched=[r for r in signals if r["complete"]]
    cols=st.columns(3)
    cols[0].metric("Råsignal",_metric(signals,"raw"))
    cols[1].metric("Godkjent mål",_metric(signals,"approved"))
    cols[2].metric("Observert posisjon",_metric(signals,"actual"))
    st.caption(f"{len(matched)} av {len(signals)} observerte signalbarer har alle tre kilder; "
               f"{data['bad']} ugyldige/sene/dupliserte målinger. "
               "Ikke en kontinuerlig tidsandel: barer uten noen telemetri er ikke med. "
               "Posisjoner er worker-observasjoner før ordre, ikke etterfølgende fill.")
    df=_frame(signals)
    st.markdown("**Målposisjoner og faktisk beholdning (lot)**")
    a,b,c=st.tabs(("Råsignal","Godkjent mål","Observert posisjon"))
    for field,tab in zip(("raw","approved","actual"),(a,b,c)):
        with tab:
            _chart(df,[field+"_"+k for k in ("A","B","AB","C")])
            _chart(df,[field+"_delta"])
            st.caption("Avvik = A + B − C. Samtidig LONG og SHORT teller som avvik også ved netto null.")
    if matched:
        st.caption(f"Maks tidsforskjell mellom worker-observasjoner: "
                   f"{max(r['skew_s'] for r in matched):.1f} s. "
                   "Ulike observasjonstidspunkter kan forklare midlertidige posisjonsavvik.")
    deviations=[r for r in signals if not r["complete"] or not all(
        r[f+"_match"] for f in ("raw","approved","actual"))]
    with st.expander(f"Avvikslogg ({len(deviations)})",expanded=False):
        if deviations:
            st.dataframe(deviations,hide_index=True)
        else:
            st.caption("Ingen avvik blant observerte, komplette signalbarer." if matched else "Ingen målinger.")
    st.markdown("**Kontoverdiendring i NOK · Saxo**")
    equity=data["equity"]
    common=[r for r in equity if r["complete"]]
    ef=_frame(equity)
    if common:
        last=common[-1]
        cols=st.columns(3)
        cols[0].metric("A + B",f"{last['AB']:+.2f} kr")
        cols[1].metric("C",f"{last['C']:+.2f} kr")
        cols[2].metric("Avvik",f"{last['difference']:+.2f} kr")
        _chart(ef,["A","B","AB","C"])
        _chart(ef,["difference"])
    else:
        st.info("Venter på felles verifiserte NOK-kontosnapshots.")
    corr,n=return_correlation(equity)
    st.caption(f"Korrelasjon av tilstøtende 5m verdiendringer: "
               f"{corr:.3f}" if corr is not None else "Korrelasjon: utilstrekkelig variasjon eller datagrunnlag.")
    st.caption(f"{len(common)} felles verifiserte av {len(equity)} observerte kontoslots; "
               f"{n} tilstøtende endringspar. Maks 60 s tidsforskjell per slot. "
               "Nullstilt ved første felles måling. Ikke isolert strategi-P/L: "
               "TotalValue inkluderer andre posisjoner, finansiering og inn-/utbetalinger. "
               "Manglende målinger fylles ikke med null eller fremover.")
    st.markdown("**Avstemte ordrehendelser**")
    events=data["executions"]
    st.caption("Eksakt V3-instans, konto og instrument. Reconciled beholdning etter ordren; "
               "ikke alle manuelle handler eller verifisert fillpris.")
    if events:
        st.dataframe(events,hide_index=True)
    else:
        st.caption("Ingen lagrede avstemte ordrehendelser i vinduet.")
