from __future__ import annotations

import os

import streamlit as st

from database import using_postgres
from instrument_registry_v2 import list_subscribed_sources_v2
from paper_stream_control_v1 import (
    PAPER_STREAMS,
    load_paper_stream_overrides,
    save_paper_stream_override,
)


st.set_page_config(page_title="Datastrømmer · PriceGauger", page_icon="🛰️", layout="wide")
st.title("Datastrømmer")
st.caption("Se innsamling og bakgrunnsjobber, og velg hvilke PAPER-jobber som skal kjøre.")

st.subheader("Delte kilder og LIVE-drift")
st.markdown(
    "Saxo-priser, prisreparasjon, ordre- og kontodata, risikokontroll og avstemming "
    "styres ikke her. Telegram, nyheter og delte analysejobber beholdes uendret "
    "til det er avklart hvilke aktive funksjoner som bruker dem."
)
if using_postgres():
    with st.expander("Vis registrerte Saxo-abonnementer"):
        try:
            sources = list_subscribed_sources_v2(provider="saxo")
        except Exception:
            st.warning("Abonnementsregisteret kunne ikke leses.")
        else:
            if sources:
                st.table([
                    {"Marked": source.market_name, "Instrument": source.display_name,
                     "Produkttype": source.asset_type, "UIC": source.provider_instrument_id}
                    for source in sources
                ])
            else:
                st.info("Ingen aktive abonnementer i registeret.")
            st.caption("Dette er registrerte abonnementer, ikke en komplett liste over den faktiske Saxo-strømmen.")

st.subheader("PAPER og forskningsjobber")
st.caption(
    "Av stopper nye jobbsykluser, ikke en syklus som allerede kjører. "
    "På forutsetter at jobben er tillatt i den aktuelle tjenesten. "
    "Lagret valg er ikke det samme som bekreftet drift. "
    "Pauser kan gi hull i fremovertestene; eksisterende historikk slettes ikke."
)
if not using_postgres():
    st.info("Koble til den delte PostgreSQL-databasen for å vise eller styre workernes innstillinger.")
    st.stop()

try:
    saved = load_paper_stream_overrides()
except Exception:
    st.error("Kunne ikke lese innstillingene. Ingen endringer er gjort.")
    st.stop()

st.table([
    {"Jobb": item.name, "Bruk": item.description,
     "Lagret valg": ("På" if saved[item.key][0] else "Av") if item.key in saved else "Tjenestens standard",
     "Sist endret (UTC)": saved[item.key][1][:19] if item.key in saved else "—",
     "Krever eksisterende opt-in": "Ja" if item.environment_opt_in else "Nei"}
    for item in PAPER_STREAMS
])

if len(os.getenv("PRICEGAUGER_STREAM_CONTROL_TOKEN", "")) < 32:
    st.info("Kun visning: operatørnøkkel for Datastrømmer er ikke konfigurert.")
    st.stop()

labels = {item.key: item.name for item in PAPER_STREAMS}
notice_key = "datastrommer:notice"
token_key = "datastrommer:operator-token"
job_key = "datastrommer:job"
enabled_key = "datastrommer:enabled"


def submit_paper_choice() -> None:
    token = st.session_state.get(token_key, "")
    st.session_state[token_key] = ""
    try:
        save_paper_stream_override(
            st.session_state[job_key], st.session_state[enabled_key], token=token,
        )
    except PermissionError:
        st.session_state[notice_key] = ("error", "Operatørnøkkelen ble ikke godkjent. Ingen endring er gjort.")
    except Exception:
        st.session_state[notice_key] = (
            "error", "Lagringen kunne ikke bekreftes. Last siden på nytt for å se gjeldende valg.",
        )
    else:
        st.session_state[notice_key] = ("success", "Valget er lagret. Workeren leser det ved neste relevante syklus.")


notice = st.session_state.pop(notice_key, None)
if notice:
    (st.success if notice[0] == "success" else st.error)(notice[1])

with st.form("datastrommer:operator"):
    st.selectbox("Velg bakgrunnsjobb", options=list(labels), format_func=labels.__getitem__, key=job_key)
    st.radio("Sett valg", options=(False, True), format_func=lambda value: "På" if value else "Av",
             horizontal=True, key=enabled_key)
    st.text_input("Operatørnøkkel", type="password", key=token_key)
    st.form_submit_button("Lagre valg", on_click=submit_paper_choice)
