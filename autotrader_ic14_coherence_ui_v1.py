"""Diagnostic IC14 comparison. No trading controls."""
from datetime import timedelta
from zoneinfo import ZoneInfo
import streamlit as st
from autotrader_ic14_coherence_v1 import (
    Trade,signal_trades,broker_trades,compare_trades,status)
from autotrader_ic14_live_comparison_v1 import load_evidence,compare_signals

OSLO=ZoneInfo("Europe/Oslo")
def stamp(t):
    return t.astimezone(OSLO).strftime("%d.%m %H:%M:%S.%f")[:-3]
def pct(x):
    return "—" if x is None else f"{100*x:.2f} %"
def seconds(x):
    return "—" if x is None else f"{x:.2f} s"

def render_report(label,sim,live,*,tolerance,complete=False):
    result=compare_trades(sim.trades,live.trades,tolerance_s=tolerance)
    st.markdown("**"+label+"**")
    a,b,c,d=st.columns(4)
    a.metric("Observert koherens",pct(result.score))
    b.metric("SIM / LIVE",f"{result.sim_count} / {result.live_count}")
    c.metric("Treff",len(result.matches))
    d.metric("Antallssamsvar",pct(result.count_agreement))
    a,b,c,d=st.columns(4)
    a.metric("Median |entry-avvik|",seconds(result.entry_mae))
    b.metric("Median |exit-avvik|",seconds(result.exit_mae))
    c.metric("Bare SIM",len(result.sim_only))
    d.metric("Bare LIVE",len(result.live_only))
    evidence_complete=complete and not (sim.boundary or live.boundary or sim.invalid or live.invalid)
    code=status(result,complete=evidence_complete)
    if code=="BELOW_THRESHOLD":
        st.error("Observert delutvalg under 98 % innen valgt toleranse. Manglende evidens kan påvirke scoren; ikke et endelig estimat.")
    elif code=="PASS":
        st.success("Numerisk test bestått. Ingen automatisk LIVE-godkjenning.")
    elif code=="NO_TRADES":
        st.info("Ingen fullførte sammenlignbare handler. Ikke en bestått test.")
    else:
        st.warning("Ikke validert: "+("for lite utvalg" if code=="SMALL_SAMPLE" else "ufullstendig eller ikke dokumentert historisk evidens")+".")
    if not evidence_complete:
        st.caption("Ufullstendig evidens: score og timing gjelder bare observerte, sammenlignbare handler. Ikke bevis for at manglende arkivdata er reelle handelsavvik.")
    st.caption(f"Grense-/uferdige handler SIM/LIVE: {sim.boundary}/{live.boundary}. Ugyldige eller uattribuerte hendelser: {sim.invalid}/{live.invalid}.")
    with st.expander(label+" · detaljert avvik"):
        rows=[dict(status="TREFF",sim_entry=stamp(m.sim.entry),live_entry=stamp(m.live.entry),
                   sim_exit=stamp(m.sim.exit),live_exit=stamp(m.live.exit),
                   entry_avvik_s=m.entry_delta,exit_avvik_s=m.exit_delta,hold_avvik_s=m.hold_delta,
                   sim_exit_årsak=m.sim.reason,live_exit_årsak=m.live.reason) for m in result.matches]
        rows += [dict(status="BARE SIM",sim_entry=stamp(t.entry),sim_exit=stamp(t.exit),sim_exit_årsak=t.reason) for t in result.sim_only]
        rows += [dict(status="BARE LIVE",live_entry=stamp(t.entry),live_exit=stamp(t.exit),live_exit_årsak=t.reason) for t in result.live_only]
        if rows:st.dataframe(rows,hide_index=True,use_container_width=True)
    return result

def render_coherence(*,trader_id,key,side,start,end,trace,report,root):
    from autotrader_ic14_coherence_v1 import Pairing
    st.caption("Koherens = én-til-én-treff på begge ender / størst antall fullførte handler. Ikke Pearson-korrelasjon. Minstekrav 98 %; foreslått minst 50 handler i begge serier på tvers av flere vinduer før en senere validering. Denne fanen undersøker ett vindu. Grensehandler må avklares separat.")
    st.caption(f"Valgt intervall (Oslo): {stamp(start)} – {stamp(end)}. Dagens lagrede parametre, ikke dokumentert historisk konfigurasjon eller modelltilstand.")
    tol=st.slider("Timingtoleranse per entry og exit (s)",0,30,5,step=1,key=root+":coherence-tolerance")
    if not st.toggle("Beregn koherens · lagret konfigurasjon",key=root+":coherence-run"):
        return
    events,executions,state=load_evidence(trader_id=trader_id,key=key,start=start,end=end)
    sim=signal_trades((r["at"],r["decision"]) for r in trace if start<=r["at"]<=end and r.get("decision"))
    worker=signal_trades((r["quote_at"],r["action"]) for r in events)
    exact,details=compare_signals([r for r in trace if start<=r["at"]<=end],events)
    if exact:st.dataframe(exact,hide_index=True,use_container_width=True)
    st.caption("Eksakte signaltreff krever samme timestamp og exit-årsak; handelstreff nedenfor krever begge tidspunktene, men kan ha forskjellig exit-årsak.")
    render_report("1 · SIM-signaler mot LIVE-worker-signaler",sim,worker,tolerance=tol)
    if not executions:
        st.info("Ingen brokeravstemte ordre i perioden. Signaltest alene kan ikke validere gjennomføring.")
    known=sum(r.get("strategy_key")==key for r in executions)
    unknown=sum(r.get("strategy_key") is None for r in executions)
    other=len(executions)-known-unknown
    verified=sum(r.get("strategy_key")==key and r.get("fill_evidence")=="SAXO_FINAL_FILL" for r in executions)
    st.caption(f"Brokerhendelser: {known} knyttet til valgt variant · {unknown} uten strategibevis · {other} andre strategier. Verifiserte fills: {verified}/{known}.")
    rec=broker_trades(executions,side=side,key=key)
    fills=broker_trades(executions,side=side,key=key,clock="filled_at")
    paper=Pairing(tuple(Trade(t.entry_fill,t.exit_fill) for t in report.trades),
                  report.incomplete+int(report.carry_in),report.skipped)
    st.caption(f"SIM bruker den valgte PAPER-forsinkelsen. Dekning av BBO: {pct(report.coverage)}. Ufullstendige/utelatte PAPER-handler vises, aldri skjult i et godkjent resultat.")
    render_report("2 · PAPER-fills mot brokeravstemming (ikke fill-tid)",paper,rec,tolerance=tol)
    st.caption("Utførelsesutvalget avgrenses etter tidspunkt for brokeravstemming; faktiske fill-tider kan ligge rett utenfor vinduet.")
    render_report("3 · PAPER-fills mot arkiverte Saxo FinalFill",paper,fills,tolerance=tol)
    st.warning("Historisk sammenligning er diagnostikk. Det finnes ikke dokumentert felles starttilstand/parameterhistorikk og fullstendig gjennomføringslogg for dette vinduet. Ingen score her gir LIVE-fullmakt.")
