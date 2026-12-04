# V3 closeout / organization backlog — 2026-12-03

## Consolidation checkpoint — 2026-12-04

- Database/volume/retention excluded by operator; local export and fresh DB to be planned separately. No reset or deletion. Last measured usage 18.99/20 GB.
- 47 navigation routes retained; V3 operations front, research and legacy separated. #913 tests route identity; no account or order changes.
- Closed as archived/deferred (not merged): #900, #895, #882, #881, #863, #862, #850, #835, #804, #795. Each PR comment preserves branch and exact commit. No source branches deleted. Unique research is available for later port/reopen.
- Retain open for dedicated review: #889 macro capture, #877 source-delay documentation; #887 policy binding changes; #885 emergency recovery, #833 Saxo order classification, #797 PriceTrend LIVE route, #721 loss-lock draft. Not approved for merge in housekeeping. No branch deletion.
- Railway pending branch change neutralized (main → main) but a no-op staged patch remains; connector lacks a discard action. Do not deploy staged config merely for cleanup. User may discard it from dashboard.
- Remaining deeper consolidation: review real module imports/callers and unique research functionality before combining labs; check scheduled jobs and cost sources read-only. Never delete active tables or turn off collectors solely because names resemble old versions.

## Decision
AutoTrader V3 is the current product. V4 is a future architecture/research track, not a parallel production control plane. Preserve experimental results and immutable history. No LIVE authority, account settings, trading permissions, data deletion or service removal during housekeeping.

## Canonical ownership
- V3 Fleet and TradingDesk: shared `autotrader_v3_instance_controls_ui_v1.py`; `v3_filter_effect_ui_v1.py` is the shared filter-research component. Markedsfilter owns the current market regime controls; link or share UI rather than duplicate policy writers.
- Live-Sim Lab: ongoing PAPER/reference comparisons, separate from calibrated LIVE Mirror; same underlying V3 reducer, separate ledgers. Phase settings and state are PAPER-only. Historical minute/second replays are independent research scenarios; do not treat normalized points as account NOK.
- `pages/0_AutoTrader_V4.py`: research-only Market Reversal and Phase Resonance sweep/batch charts. It is still in the primary navigation. Keep URL and research content; next reorganization should move/label it under research (not remove advanced parameter/batch tools).
- `phase_resonance_research_ui_v01.py` overlaps V3 historical Phase controls but adds parameter sweeps and chronological batch studies. Consolidate common settings/chart/export components after feature parity; retain unique research tools.
- `pages/0_AutoTrader_Gate_Lab.py`, loss lab, Strategy Lab (old + V2), Live-Sim Lab, Signal Studio and tempo/second-impulse labs: classify current workflow vs research vs legacy; no blind deletion. `navigation_config.py` is the explicit navigation authority.
- `PROJECT_STATE.md` is current entry point; `docs/PROJECT_HANDOFF.md` still starts with PriceGauger v2 architecture, which describes a distinct generation of the overall app, not AutoTrader V3/V4. Clarify this distinction in the next documentation pass. Preserve changelog.

## Open older PRs (observed after #910 merge; review individually)
| PR | Disposition to investigate |
|---|---|
| #900 IC14 handoff | Likely documentation superseded; compare unique facts with current state. |
| #863, #862 Trade Gate full FLAT replay | Related older research, different STOP-to-FLAT semantics; preserve as references, compare before closing. |
| #882 V5 quantized loss feedback, #881 V4 repeated-trap exits, #795 V4 architecture | Future/research tracks; no auto-merge, preserve evidence. |
| #895 IC v1.5 structure, #850 rhythm phase, #804 Probability Desk, #797 PriceTrend, #721 loss lock draft | Research/strategy candidates; check unique reusable work and current supersession. |
| #889 macro archive + regime UI | Separate macro BBO capability may still be useful; reconcile UI overlap. |
| #887 instance-based controls / autosave | Changes LIVE policy binding semantics; conflicts with current legacy default contract, requires explicit review before any merge. |
| #885 emergency watchdog, #833 Saxo automatic order classification | Safety/order semantics; separate risk review; never merge as cleanup. |
| #877 yield proxy docs, #835 NFP probe | Separate data/diagnostic evidence; compare against current implementation. |

## Branch remnants
`feature/v3-phase-forward-20261203` was a one-commit precursor; its optional gate change was superseded by #911 on `feature/v3-phase-paper-final-20261203`. Do not merge the old branch. Delete/archive only after verifying no unique changes and with branch maintenance access. #905–#911 are merged; their source branches need not remain active development targets.

## Proposed next session
1. Verify current production service/CI SHA, actual fresh PAPER events and runtime errors; inspect existing PostgreSQL tables by ownership (no raw secret or account exports).
2. Classify all pages: Operations, Analysis, Research, Legacy; preserve URLs and canonical control ownership. Remove duplicated menu entries only after checking references/tests.
3. Compare older PR diffs with main, preserve unique experiments and explicitly close superseded PRs; leave safety work separate.
4. Inventory active Railway services, scheduled jobs, DB retention and cost drivers. No new service was added by filter work. Never apply unrelated staged changes or delete tables/services blindly.
5. Consolidate shared filter/replay interfaces, tests and docs, verify import/reference coverage before pruning orphan modules. Keep existing LIVE configuration/authority unchanged.

## Known evidence limits
- 96% was conditional decision agreement, not actual fill/independent trade parity.
- Registered PAPER pairs/loop statuses do not prove completed virtual trades; verify event evidence.
- Forward combined-filter effect includes all configured external filters; isolated historical effect is separate. Configuration edits start new epochs, history retained.
- Historic canonical 1m bars may be revised/backfilled, so no verified as-of historical inputs. BBO archives preserve receipt clock; no fabricated quotes or actual broker fill claims.
