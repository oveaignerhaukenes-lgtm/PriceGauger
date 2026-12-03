"""Classic 2.1 PAPER coherence primitives, using the actual LIVE signal functions.

No DB calls, Saxo requests, worker registration or LIVE mutations. A caller
must supply the point-in-time history snapshot and the actual cycle clock.
Current backfilled history is diagnostic only, not proof of past inputs.

The reducer retains the last evaluated bar and its MACD spread across gaps,
and allows the protective modifier to run on repeated observations. A DATA_MISSING
veto does not erase the base target (unlike an IMPULSE_PAUSE). This models the
observed protective path only; STOP/regime, cost, capacity and reconciliation
are separate layers. Never claim end-to-end LIVE parity from this module alone.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from autotrader_mtf_entry_shadow_v2 import closed_bars_v2, macd_observations_v2
from autotrader_macd_dry_run_v2 import MacdObservationV2
from autotrader_v3_macd_stoch_v21 import macd_stoch_v21_target_v3
from autotrader_v3_macd_trailing_v1 import MacdTrailingConfigV3
from autotrader_v3_domain import TargetInventoryV3
from autotrader_v3_protective_live_v1 import (
    impulse_evidence_v3, ProtectiveEvidenceV3, ProtectiveModifierV3,
    IMPULSE_LOOKBACK_S, utc,
)
from live_mirror_broker_v1 import MirrorAccount, execute_target
from impulse_exit_paper_v2 import ImpulseConfigV2, ImpulseStateV2, impulse_exit_v2


@dataclass(frozen=True)
class ClassicMemory:
    bar: datetime | None = None
    raw_target: float = 0.
    previous_spread: float | None = None
    impulse_status: str = "CLEAR"
    quiet_since: datetime | None = None
    impulse_v2: ImpulseStateV2 = ImpulseStateV2()


@dataclass(frozen=True)
class ClassicDecision:
    memory: ClassicMemory
    action: str
    raw: float
    approved: float
    impulse: ProtectiveEvidenceV3 | None
    score: float | None
    new_bar: bool


def signal_snapshot(points, *, now, market, timeframe):
    """Same close-only aggregation and MACD implementation as production.

    The supplied points must be the archived *as-of* view, not a future
    backfilled revision. No interpolation or contiguous-segment reset.
    """
    clock = utc(now)
    if timeframe not in (1, 2, 3, 5, 10, 15, 30, 60):
        raise ValueError("unsupported clock")
    start = clock - timedelta(days=14)
    rows = sorted(((utc(t), float(p)) for t,p in points), key=lambda p:p[0])
    if any(t > clock or not isfinite(p) or p <= 0 for t,p in rows):
        raise ValueError("invalid/future input")
    if len({t for t,_ in rows}) != len(rows):
        raise ValueError("ambiguous snapshot")
    rows = tuple((t.isoformat(),p) for t,p in rows if t>=start)[:20000]
    if not rows:
        return (), ()
    bars = closed_bars_v2(rows, market=market, timeframe_minutes=timeframe)
    obs = macd_observations_v2(bars, timeframe_minutes=timeframe) if bars else ()
    # Never evaluate a forming bar. If a historical snapshot contains current
    # minute observations, mark that discrepancy at capture, not as a fill.
    obs = tuple(o for o in obs if o.closed_at <= clock)
    if not obs:
        return (), ()
    bars = tuple(b for b in bars if utc(b.bar_time) <= obs[-1].bar_time)
    return bars, obs


def decide_cycle(*, memory, actual, bars, observations, config, now,
                 impulse_rows=(), impulse_enabled=True, impulse_v2_config=None):
    """Conditional diagnostic when actual is LIVE inventory; independent
    PAPER path when actual is a virtual broker's inventory. Never conflate them.
    """
    clock = utc(now)
    actual = float(actual)
    if not isfinite(actual):
        raise ValueError("invalid inventory")
    if not observations:
        return ClassicDecision(memory,"NO_SIGNAL",actual,actual,None,None,False)
    obs = observations[-1]
    if obs.closed_at > clock or not bars or utc(bars[-1].bar_time)!=obs.bar_time:
        raise ValueError("misaligned signal evidence")
    new = memory.bar is None or obs.bar_time > memory.bar
    if new:
        prev = (None if memory.previous_spread is None else MacdObservationV2(
            obs.bar_time, memory.previous_spread, 0.))
        result = macd_stoch_v21_target_v3(
            current_target=TargetInventoryV3(memory.raw_target),
            observation=obs, previous_observation=prev, bars=bars, config=config)
        raw, action, score = result.target.amount, result.action, result.composite_score
        cursor, spread = obs.bar_time, float(obs.spread)
    else:
        raw, action, score = memory.raw_target, "HOLD_DUPLICATE", None
        cursor, spread = memory.bar, memory.previous_spread
    evidence = None
    quiet = None
    status = "CLEAR"
    v2_state=memory.impulse_v2
    if impulse_enabled and impulse_v2_config is not None:
        if not isinstance(impulse_v2_config,ImpulseConfigV2):
            raise ValueError("invalid v2 config")
        result=impulse_exit_v2(rows=impulse_rows,now=clock,actual_amount=actual,
                               state=v2_state,config=impulse_v2_config)
        evidence,v2_state=result.evidence,result.state
        quiet,status=v2_state.quiet_since,evidence.status
    elif impulse_enabled:
        # Caller supplies exact product evidence for this cycle. Do not
        # silently drop delayed/future-received samples from a captured LIVE
        # snapshot; the shared detector must see them and report missing.
        if any(not clock-timedelta(seconds=IMPULSE_LOOKBACK_S)<=utc(r["quote_at"])<=clock
               for r in impulse_rows):
            raise ValueError("quote outside protective window")
        paused = memory.impulse_status=="IMPULSE_PAUSE"
        evidence,quiet = impulse_evidence_v3(
            rows=impulse_rows,now=clock,actual_amount=actual,
            was_paused=paused,quiet_since=memory.quiet_since)
        if paused and evidence.status=="DATA_MISSING":
            evidence=ProtectiveEvidenceV3("impulse-exit","IMPULSE_PAUSE",
                                          "BBO stale during protective pause; remain FLAT")
        status=evidence.status
    approved=raw
    if evidence is not None:
        approved=ProtectiveModifierV3("impulse-exit",evidence,actual).apply(
            None,TargetInventoryV3(raw))[0].amount
    # LIVE explicitly aligns target on a protective pause, but not on an
    # ordinary impulse DATA_MISSING expansion veto.
    retained=0. if status=="IMPULSE_PAUSE" else raw
    state=ClassicMemory(cursor,retained,spread,status,quiet,v2_state)
    return ClassicDecision(state,action,raw,approved,evidence,score,new)


@dataclass(frozen=True)
class PaperPending:
    decided_at: datetime
    target: float


@dataclass(frozen=True)
class ClassicPaperState:
    account: MirrorAccount
    memory: ClassicMemory = ClassicMemory()
    pending: PaperPending | None = None
    last_cycle: datetime | None = None
    # Quoted broker scenario: no repeated attempt of a rejected/expired
    # identical intent until a new bar or changed target/inventory.
    rejected_intent: tuple | None = None


def advance_paper(*, state, now, bars, observations, config, terms,
                  impulse_rows=(), execution_quotes=(), impulse_enabled=True,
                  impulse_v2_config=None):
    """One cycle of an independent virtual account, with shared BBO broker.

    No actual LIVE position/approved-target/fill is fed into the trajectory.
    Initial nonflat state requires explicit basis and prior memory. The
    broker model is a scenario, not a reproduction of Saxo margin or fees.
    Return (state, decision, fill); pending cycles do not evaluate a new
    strategy decision, matching the broad reconciliation ordering.
    """
    clock=utc(now)
    if state.last_cycle is not None and clock<=state.last_cycle:
        raise ValueError("nonmonotonic replay cycle")
    if state.pending is not None:
        p=state.pending
        fill=execute_target(state.account,p.target,decided_at=p.decided_at,
                            quotes=execution_quotes,now=clock,terms=terms)
        keep=p if fill.status=="WAIT_QUOTE" else None
        reject=state.rejected_intent
        memory=state.memory
        if keep is None:
            if fill.status=="FILLED":
                reject=None
                # Match the normal post-reconciliation alignment to actual
                # inventory without resetting prior spread or bar cursor.
                from dataclasses import replace
                memory=replace(memory,raw_target=fill.account.inventory)
            else:
                reject=(memory.bar,state.account.inventory,p.target)
        return ClassicPaperState(fill.account,memory,keep,clock,reject),None,fill
    decision=decide_cycle(memory=state.memory,actual=state.account.inventory,
        bars=bars,observations=observations,config=config,now=clock,
        impulse_rows=impulse_rows,impulse_enabled=impulse_enabled,
        impulse_v2_config=impulse_v2_config)
    target=decision.approved
    if target*state.account.inventory<0:
        target=0.
    key=(decision.memory.bar,state.account.inventory,target)
    pending=None
    if abs(target-state.account.inventory)>1e-9 and key!=state.rejected_intent:
        pending=PaperPending(clock,target)
    return ClassicPaperState(state.account,decision.memory,pending,clock,
                             state.rejected_intent),decision,None
