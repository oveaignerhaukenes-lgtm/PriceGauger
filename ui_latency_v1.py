"""Bounded, per-session UI server timings. No logging or database writes."""

from contextlib import contextmanager
import json
from math import ceil
from time import perf_counter

import streamlit as st


_SAMPLE_LIMIT = 40
_STATE_KEY = 'pg:ui-latency-v1'


class UiLatency:
    def __init__(self, clock=perf_counter):
        self.clock = clock
        self.started = clock()
        self.phases = {}

    @contextmanager
    def phase(self, label):
        started = self.clock()
        try:
            yield
        finally:
            seconds, calls = self.phases.get(label, (0.0, 0))
            self.phases[label] = (seconds + self.clock() - started, calls + 1)

    def call(self, label, fn, *args, **kwargs):
        with self.phase(label):
            return fn(*args, **kwargs)

    def record(self, state, name, **workload):
        phases = {'Totalt på serveren': (self.clock() - self.started, 1), **self.phases}
        history = state.setdefault(_STATE_KEY, {})
        history[name] = [*history.get(name, [])[-(_SAMPLE_LIMIT - 1):], (phases, workload)]


def summarize_ui_latency_v1(samples):
    grouped = {}
    for phases, _ in samples:
        for label, (seconds, calls) in phases.items():
            grouped.setdefault(label, []).append((seconds * 1000, calls))

    def percentile(ordered, fraction):
        return round(ordered[ceil(len(ordered) * fraction) - 1], 1)

    rows = []
    for label, values in grouped.items():
        ordered = sorted(ms for ms, _ in values)
        rows.append({'Fase': label, 'Runder': len(values), 'Sist (ms)': round(values[-1][0], 1),
                     'P50 (ms)': percentile(ordered, .5), 'P95 (ms)': percentile(ordered, .95),
                     'Maks (ms)': round(ordered[-1], 1), 'Kall sist': values[-1][1]})
    return rows


@st.fragment
def render_ui_latency_v1(*, key):
    if not st.toggle('Vis responstidsmåling', key=f'pg:ui-latency-panel:{key}'):
        return
    history = st.session_state.get(_STATE_KEY, {})
    if not history:
        st.caption('Ingen målinger i denne økten ennå.')
        return
    run = st.selectbox('Måling', tuple(history), key=f'pg:ui-latency-run:{key}')
    samples = history[run]
    st.caption(f'{len(samples)} siste målinger i denne økten. Tidene gjelder serverarbeidet.')
    st.table(summarize_ui_latency_v1(samples))
    _, workload = samples[-1]
    if workload:
        st.caption('Siste måling · ' + ' · '.join(f'{label.replace("_", " ")} {value}'
                                                 for label, value in workload.items()))
    st.download_button('Last ned målingene', json.dumps(history, ensure_ascii=False),
                       file_name='pricegauger-responstid.json', mime='application/json',
                       key=f'pg:ui-latency-download:{key}', on_click='ignore')
