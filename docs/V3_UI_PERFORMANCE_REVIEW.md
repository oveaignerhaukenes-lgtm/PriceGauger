# V3 UI performance review

| Surface | Current dependencies and next check |
| --- | --- |
| AutoTrader V3 | Initial render reads registry, configuration, policy, authority, worker status, 24-hour events, order diagnostics and filter state. Administration loads for opened instances. A separate panel fetches exact Saxo P/L on request. Check click-to-render latency with several enrolled instances. |
| Markedsfilter and Live-Sim Lab | Current gate state and PAPER comparisons have distinct responsibilities. Keep the shared filter UI and keep PAPER accounting separate from LIVE order truth. |
| Markedsmodeller | Instrument registry loads on entry. Historical bars and model computation already require explicit form submission, with results kept per session. Measure submitted runs by lookback and number of instruments before changing the model. |
| Legacy AutoTrader POC | Still reachable from two TradingDesk surfaces. It owns older controls and strategy-history views, and is the production caller of `build_fleet_read_model_v3` and `render_autotrader_v3_fleet_preview`. Retire links and check unique capabilities before removing the page or its backend. |
| V4 / Phase Resonance research | Research panel uses batch sweeps beyond the current V3 Phase view. Keep the unique tools reachable under Forskning · PAPER. |
| TradingDesk | The light chart, periodic model analysis and AutoManager are all mounted by the page. The manager and analysis each load active context on a full run. The unused snapshot/companion wrappers are cleanup candidates. Treat chart responsiveness and feature parity with TradingView as a separate track after V3. |

V3 Fleet reads heartbeats and 24-hour execution counts in two queries per render. The independent P/L panel reports elapsed time for an exact account/product snapshot from Saxo, with an explicit retrieval timestamp. Configuration, policy, authority and diagnostics still have per-instance reads. Measure authenticated browser latency and validate on mobile with multiple instances, including a locked order. The current pass verifies execution paths with tests.

## Comparing response times

1. Use the same account, instrument, chart window and selected indicators before and after a change. Record cold page entry separately from a warm click. In V3, sample the overview with controls closed, then open one administration panel, then fetch P/L separately. In TradingDesk, record both full graph updates and one-candle updates.
2. Open **Vis responstidsmåling** on either page. The table shows last, median, P95 and maximum server milliseconds by phase, with sample size and measured call counts. Workload counts help explain changes between runs. The last 40 samples per type are retained in the current session. Export JSON to retain a baseline. Measurements contain phase names, durations and workload counts. They do not write to Postgres or include order data.
3. Record the same click separately in browser DevTools Performance. Measure input to the intended paint, look for main-thread work and review WebSocket frames in Network. Chart-library loading, client rendering, network transit and time before the Python function starts are outside the server timers. Compare corresponding runs with equivalent workload when choosing the next improvement.
4. For a hosting comparison, run the same revision and repeat the same interactions from the same browser. Use a read-only or PAPER setup for local profiling. Moving Streamlit changes network distances but preserves the rerun model and the cost of remote DB and broker calls. Drawings and graph interaction already handled in the browser can remain there. A dedicated web client is another option if browser traces show Python reruns still dominate after the workload has been isolated.
