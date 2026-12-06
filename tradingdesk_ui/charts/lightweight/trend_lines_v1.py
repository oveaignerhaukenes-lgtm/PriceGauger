"""Browser-local, two-point trend lines for the TradingDesk price pane."""

TREND_LINES_JS = """
function addTrendLineTools(LWC, chart, candles, root, pane, theme, scope) {
    const storageKey = 'pg:tradingdesk:trend-lines:v1:' + scope;
    const drawn = [];
    const limit = 32;
    let drawing = false;
    let first = null;
    const toolbar = document.createElement('div');
    Object.assign(toolbar.style, {
        position: 'absolute', right: '8px', bottom: '36px', zIndex: '21',
        display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', gap: '4px',
    });
    const draw = document.createElement('button');
    const undo = document.createElement('button');
    draw.type = undo.type = 'button';
    undo.textContent = 'Fjern siste linje';
    for (const button of [draw, undo]) {
        Object.assign(button.style, {
            background: theme.background, color: theme.text, border: '1px solid ' + theme.border,
            borderRadius: '5px', padding: '4px 8px', cursor: 'pointer',
        });
        toolbar.appendChild(button);
    }
    root.appendChild(toolbar);

    function refreshButtons() {
        draw.textContent = !drawing ? 'Tegn linje' : first ? 'Velg sluttpunkt' : 'Velg startpunkt';
        draw.setAttribute('aria-pressed', String(drawing));
        draw.title = drawing ? 'Trykk her for å avbryte' : 'Velg to punkter i prisgrafen';
        draw.disabled = drawn.length >= limit;
        undo.disabled = !drawn.length;
    }
    function add(points) {
        const series = chart.addSeries(LWC.LineSeries, {
            color: '#a855f7', lineWidth: 2, priceLineVisible: false,
            lastValueVisible: false, crosshairMarkerVisible: false,
            autoscaleInfoProvider: () => null,
        }, pane);
        series.setData(points);
        drawn.push({ points, series });
    }
    function persist() {
        try {
            localStorage.setItem(storageKey, JSON.stringify(drawn.map(item => item.points)));
        } catch (_) { /* Drawing is also usable without local storage. */ }
    }
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey) || '[]');
        if (Array.isArray(saved)) {
            for (const points of saved.slice(0, limit)) {
                if (Array.isArray(points) && points.length === 2 &&
                    points.every(p => Number.isSafeInteger(p?.time) && Number.isFinite(p?.value)) &&
                    points[0].time < points[1].time) add(points);
            }
        }
    } catch (_) { /* Ignore unreadable saved drawings. */ }

    draw.onclick = () => {
        drawing = !drawing;
        first = null;
        refreshButtons();
    };
    undo.onclick = () => {
        const item = drawn.pop();
        if (item) chart.removeSeries(item.series);
        persist();
        refreshButtons();
    };
    chart.subscribeClick(event => {
        if (!drawing || event.paneIndex !== pane || !event.point ||
            !Number.isSafeInteger(event.time) || !event.seriesData?.has(candles)) return;
        const value = candles.coordinateToPrice(event.point.y);
        if (!Number.isFinite(value)) return;
        const point = {time: event.time, value};
        if (!first) first = point;
        else if (first.time !== point.time) {
            add([first, point].sort((a, b) => a.time - b.time));
            persist();
            drawing = false;
            first = null;
        }
        refreshButtons();
    });
    refreshButtons();
}
"""
