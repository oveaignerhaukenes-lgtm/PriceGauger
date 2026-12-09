from datetime import datetime,timedelta,timezone
from math import sin
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path

import pytest

from classic_adaptive_research_v1 import (
    ClassicProfile, MarketGate, AdaptiveConfig, _scores, decide_profile,
    fixed_replay, market_evidence, market_allows, select_profile, study,
    classic_parity, compare_classic_parity,
)
from phase_resonance_gate_v01 import GateConfig
from strategy_lab_v2_replay import ReplayCostsV2,replay_v3_strategy_v2

START=datetime(2026,12,1,tzinfo=timezone.utc)
COSTS=ReplayCostsV2(1.,4.,0.,0.,lot_step=1.,max_lots=3.,starting_nav_nok=1e6)


def bars(n=850):
    out=[]
    for i in range(n):
        p=26000+35*sin(i/11)+65*sin(i/43)+i*.025
        q=p+2*sin(i)
        out.append(SimpleNamespace(bar_time=START+timedelta(minutes=i),
            market_name="Tech100",open=p,close=q,high=max(p,q)+1.,
            low=min(p,q)-1.,volume=1.))
    return tuple(out)


def test_default_both_sides_matches_frozen_classic_replay():
    data=bars()
    ref=replay_v3_strategy_v2(strategy_key="macd-stoch-v2-1",
                              bars=data,costs=COSTS,timeframe="5m")
    got=fixed_replay(data,COSTS,ClassicProfile(),0)
    assert ref.events
    assert [(e.at,e.kind,e.after_lots) for e in got.events]==[
        (e.at,e.kind,e.after_lots) for e in ref.events]
    assert [p.nav_nok for p in got.points]==pytest.approx([p.nav_nok for p in ref.points])


def test_long_and_short_independent_direction_and_weak_exit():
    data=bars()
    for side in (1,-1):
        got=fixed_replay(data,COSTS,ClassicProfile(),side)
        assert got.events
        assert all(p.lots*side>=0 for p in got.points)
    p=ClassicProfile()
    assert decide_profile(p,(-.6,(-.5,)),1,1,COSTS)[0]==0
    assert decide_profile(p,(.05,(.6,)),-1,-1,COSTS)[0]==0
    assert decide_profile(p,(-.6,(-.5,)),0,1,COSTS)[0]==0
    assert decide_profile(p,(.6,(.5,)),0,-1,COSTS)[0]==0


def test_internal_settings_and_build_threshold():
    p=ClassicProfile()
    assert decide_profile(p,(.5,(.4,)),1,1,COSTS)[0]==2
    assert decide_profile(replace(p,build=.15),(.5,(.4,)),1,1,COSTS)[0]==1
    assert decide_profile(replace(p,confirmations=3),(.5,(.4,)),0,1,COSTS)[0]==0
    assert decide_profile(replace(p,entry=.6),(.5,(.4,)),0,1,COSTS)[0]==0
    with pytest.raises(ValueError):
        ClassicProfile(entry=.1,exit=.2)
    with pytest.raises(ValueError):
        ClassicProfile(macd_fast=26,macd_slow=12)


def test_market_filters_only_block_expansion_and_missing_evidence():
    g=MarketGate(.3,.9,0.)
    assert not market_allows(g,(.5,.95,1.),1)
    assert market_allows(g,(.5,.95,1.),-1)
    assert not market_allows(g,None,1)
    assert market_allows(MarketGate(),None,1)
    data=bars()
    marks=market_evidence(data)
    assert all(at>=START+timedelta(minutes=31) for at in marks)
    strict=fixed_replay(data,COSTS,ClassicProfile(),1,
                        market=MarketGate(min_move_bps=100.),market_marks=marks)
    assert not strict.events
    assert any(p.signal=="MARKET_VETO" for p in strict.points)


def test_adaptive_retains_positive_incumbent_and_requires_positive_challenger():
    settings=AdaptiveConfig(minimum_episodes=3,improvement=10.)
    assert select_profile("A",{"A":(3.,3),"B":(100.,4)},settings)[0]=="A"
    assert select_profile("A",{"A":(-20.,4),"B":(11.,3)},settings)[0]=="B"
    assert select_profile("A",{"A":(-20.,4),"B":(100.,2)},settings)[0] is None
    assert select_profile(None,{"A":(5.,4)},settings)[0] is None
    assert select_profile(None,{"A":None,"B":(-5.,4)},settings)[0] is None


def test_complete_study_is_causal_and_does_not_switch_open_positions():
    data=bars(850)
    manual=replace(ClassicProfile(),timeframe="3m",macd_weight=.8,
                   macd_fast=8,macd_slow=20,macd_signal=5)
    settings=(AdaptiveConfig(60,15,1,0.),)*2
    markets=(MarketGate(),)*2
    phases=(GateConfig(winners=0),)*2
    base,full=study(data,COSTS,manual,ClassicProfile(),settings,markets,phases)
    cutoff=START+timedelta(minutes=700)
    _,prefix=study(data[:700],COSTS,manual,ClassicProfile(),settings,markets,phases)
    for side in (1,-1):
        a=full[side];b=prefix[side]
        assert a["journal"]
        assert tuple(j for j in a["journal"] if j["at"]<=cutoff)==b["journal"]
        for name,run in a["lanes"].items():
            other=b["lanes"][name]
            assert [(p.at,p.lots) for p in run.points if p.at<=cutoff]==[
                (p.at,p.lots) for p in other.points]
            assert [p.nav_nok for p in run.points if p.at<=cutoff]==pytest.approx(
                [p.nav_nok for p in other.points])
        inv={p.at:p.lots for p in a["lanes"]["Adaptiv"].points}
        assert all(inv[j["at"]]==0 for j in a["journal"])
    assert full[1]["profiles"]["Egen"]!=full[-1]["profiles"]["Egen"]


def test_ui_is_opt_in_and_research_has_no_live_actions():
    page=Path("pages/0_Markedsfilter.py").read_text()
    assert 'st.toggle("Classic 2.1 · adaptiv PAPER"' in page
    assert "render_classic_adaptive_ui()" in page
    for name in ("classic_adaptive_research_v1.py","classic_adaptive_ui_v1.py"):
        source=Path(name).read_text()
        for forbidden in ("place_order(","set_live_authority","save_autotrader_config","INSERT INTO"):
            assert forbidden not in source


@pytest.mark.parametrize("gap",[False,True])
@pytest.mark.parametrize("fixed_fee",[0.,2.])
def test_independent_long_short_reproduce_classic_every_minute_and_fill(gap,fixed_fee):
    data=bars(1700)
    if gap:
        data=data[:850]+data[853:]
    costs=replace(COSTS,fixed_fee_nok=fixed_fee,variable_fee_bps=.7)
    result,base,long,short=classic_parity(data,costs)
    assert result.status=="100 % SAMSVAR",result
    assert result.long_rounds and result.short_rounds
    assert result.unmatched_steps==result.mismatched_minutes==result.overlap_minutes==0
    assert result.max_inventory_delta==0
    assert result.max_liquidation_delta<1e-6
    assert result.max_equity_delta<1e-6
    assert abs(result.cost_delta)<1e-6
    assert base.points[-1].nav_nok==pytest.approx(
        long.points[-1].nav_nok+short.points[-1].nav_nok-costs.starting_nav_nok,
        abs=1e-6,rel=0)


def test_parity_rejects_hidden_path_difference_even_when_final_equity_is_unchanged():
    result,base,long,short=classic_parity(bars(),COSTS)
    points=list(long.points)
    points[500]=replace(points[500],nav_nok=points[500].nav_nok+1.)
    corrupt=replace(long,points=tuple(points))
    got=compare_classic_parity(base,corrupt,short,COSTS)
    assert got.status=="AVVIK"
    assert got.mismatched_minutes==1
    assert got.max_equity_delta==pytest.approx(1.,abs=1e-6)
    corrupt=replace(long,events=long.events[1:])
    got=compare_classic_parity(base,corrupt,short,COSTS)
    assert got.status=="AVVIK"
    assert got.unmatched_steps==1


def test_no_trades_is_not_verified_parity():
    got,*_=classic_parity(bars(60),COSTS)
    assert got.status=="UTILSTREKKELIG DATA"
    got,*_=classic_parity(bars(),COSTS,start=START+timedelta(days=30))
    assert got.status=="UTILSTREKKELIG DATA"


def test_control_is_default_and_experiments_require_parity():
    source=Path("classic_adaptive_ui_v1.py").read_text()
    assert 'st.checkbox("Aktiver parameterforsøk",value=False' in source
    assert 'if experiment and parity.status=="100 % SAMSVAR":' in source
    assert "Kontroller Classic-paritet" in source


def test_registered_live_direction_wrappers_match_original_replay():
    from autotrader_v3_classic_direction_v1 import LONG_CLASSIC_KEY,SHORT_CLASSIC_KEY
    data=bars(1700)
    for costs in (COSTS,replace(COSTS,fixed_fee_nok=2.,variable_fee_bps=.7)):
        ref,long,short=(replay_v3_strategy_v2(strategy_key=k,bars=data,costs=costs,timeframe="5m")
                        for k in ("macd-stoch-v2-1",LONG_CLASSIC_KEY,SHORT_CLASSIC_KEY))
        result=compare_classic_parity(ref,long,short,costs)
        assert result.status=="100 % SAMSVAR",result


@pytest.mark.parametrize("side",[1,-1])
def test_live_direction_adapter_inherits_exact_classic_and_rejects_wrong_side(side,tmp_path):
    from autotrader_macd_dry_run_v2 import MacdObservationV2
    from autotrader_v3_domain import TargetInventoryV3
    from autotrader_v3_classic_direction_v1 import (
        LONG_CLASSIC_KEY,SHORT_CLASSIC_KEY,classic_long_target_v3,classic_short_target_v3)
    from autotrader_v3_macd_stoch_v21 import macd_stoch_v21_target_v3
    from autotrader_v3_macd_trailing_v1 import MacdTrailingConfigV3
    from autotrader_v3_strategy_registry_v1 import evaluate_strategy_bar_v3,strategy_adapter_v3
    from autotrader_v3_registry_v1 import live_config_issues_v3,sim_config_issues_v3
    from autotrader_v3_regime_gate_v1 import strategy_entry_directions_v1
    key=LONG_CLASSIC_KEY if side>0 else SHORT_CLASSIC_KEY
    func=classic_long_target_v3 if side>0 else classic_short_target_v3
    data=tuple(SimpleNamespace(high=101.,low=99.,close=100.) for _ in range(40))
    cfg=MacdTrailingConfigV3()
    def obs(i,x):
        return MacdObservationV2(bar_time=START+timedelta(minutes=5*i),macd=x,signal=0.)
    def evaluate(current,now,prior):
        return dict(current_target=TargetInventoryV3(current),observation=obs(1,now),
                    previous_observation=obs(0,prior),bars=data,config=cfg)
    allowed=evaluate(0.,side*1.,side*1.)
    assert func(**allowed)==macd_stoch_v21_target_v3(**allowed)
    assert func(**evaluate(0.,-side*1.,-side*1.)).target.amount==0
    assert func(**evaluate(-side*.01,-side*1.,-side*1.)).target.amount==0
    assert strategy_adapter_v3(key).live_route_enabled
    assert strategy_entry_directions_v1(key)==(("LONG",) if side>0 else ("SHORT",))
    for check in (live_config_issues_v3,sim_config_issues_v3):
        assert not check(strategy_key=key,timeframe="5m",control_mode="Manuell",modifiers=())
    db_path=str(tmp_path/"direction.db")
    def step(i,x):
        return evaluate_strategy_bar_v3(strategy_key=key,trader_id="direction",
            observation=obs(i,x),bars=data,config=cfg,db_path=db_path)
    step(0,-side)
    assert step(1,-side).decision.target.amount==0
    assert step(2,side).decision.target.amount==0
    assert step(3,side).decision.target.amount==pytest.approx(side*.01)
    assert step(3,side).decision.action=="HOLD_DUPLICATE"
    assert step(4,-side).decision.target.amount==0
