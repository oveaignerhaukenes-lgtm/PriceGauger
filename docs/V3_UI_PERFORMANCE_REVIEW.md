# V3 UI performance review

| Surface | Current dependencies and next check |
| --- | --- |
| AutoTrader V3 | Registry/bootstrap, configuration, policy, authority, worker status, 24-hour event count, exact Saxo P/L, order diagnostics and filter state. Closed administration previously ran the full shared panel for every instance. Load it on demand and keep exact-scope order warnings visible. Check click-to-render latency with several enrolled instances. |
| Markedsfilter and Live-Sim Lab | Current gate state and PAPER comparisons have distinct responsibilities. Keep the shared filter UI and keep PAPER accounting separate from LIVE order truth. |
| Markedsmodeller | Instrument registry loads on entry. Historical bars and model computation already require explicit form submission, with results kept per session. Measure submitted runs by lookback and number of instruments before changing the model. |
| Legacy AutoTrader POC | Still reachable from two TradingDesk surfaces. It owns older controls and strategy-history views, and is the production caller of `build_fleet_read_model_v3` and `render_autotrader_v3_fleet_preview`. Retire links and check unique capabilities before removing the page or its backend. |
| V4 / Phase Resonance research | Research panel uses batch sweeps beyond the current V3 Phase view. Keep the unique tools reachable under Forskning · PAPER. |
| TradingDesk | The light chart, periodic model analysis and AutoManager are all mounted by the page. The manager and analysis each load active context on a full run. The unused snapshot/companion wrappers are cleanup candidates. Treat chart responsiveness and feature parity with TradingView as a separate track after V3. |

V3 Fleet still fetches live Saxo P/L at exact account and product scope and reads local status per instance. Measure Saxo latency separately from database/render time. For the next pass, assess batching read-only status and counts and loading P/L independently of control interactions. Preserve source timestamps and keep execution-critical reads in the existing exact-scope control path. Validate on mobile and with multiple instances, including a locked order. This review used static code inspection and execution-path tests. It did not measure authenticated browser response time.
