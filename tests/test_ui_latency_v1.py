import pytest

from ui_latency_v1 import UiLatency, summarize_ui_latency_v1


def test_phase_timing_accumulates_calls_and_preserves_failures():
    ticks = iter([0, 1, 2, 3, 5, 6])
    timer = UiLatency(clock=lambda: next(ticks))
    assert timer.call('Kilde', lambda: 'value') == 'value'
    with pytest.raises(ValueError):
        timer.call('Kilde', int, 'invalid')
    state = {}
    timer.record(state, 'test', Instanser=2)
    samples = state['pg:ui-latency-v1']['test']
    phase = summarize_ui_latency_v1(samples)[1]
    assert phase == {'Fase': 'Kilde', 'Runder': 1, 'Sist (ms)': 3000.0, 'P50 (ms)': 3000.0,
                     'P95 (ms)': 3000.0, 'Maks (ms)': 3000.0, 'Kall sist': 2}
    assert samples[0][1] == {'Instanser': 2}


def test_sample_window_is_bounded_and_percentiles_use_only_recent_rounds():
    state = {}
    for milliseconds in range(50):
        ticks = iter([0.0, milliseconds / 1000])
        UiLatency(clock=lambda: next(ticks)).record(state, 'test')

    samples = state['pg:ui-latency-v1']['test']
    assert len(samples) == 40
    totals, = summarize_ui_latency_v1(samples)
    assert totals['P50 (ms)'] == 29.0
    assert totals['P95 (ms)'] == 47.0
    assert totals['Sist (ms)'] == 49.0
