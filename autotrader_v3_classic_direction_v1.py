"""Frozen Classic 2.1 direction restriction; no broker or account authority."""
from dataclasses import replace
from autotrader_v3_domain import TargetInventoryV3
from autotrader_v3_macd_stoch_v21 import macd_stoch_v21_target_v3

LONG_CLASSIC_KEY="macd-stoch-v21-classic-long-flat-v1"
SHORT_CLASSIC_KEY="macd-stoch-v21-classic-short-flat-v1"
CLASSIC_DIRECTION_KEYS=frozenset((LONG_CLASSIC_KEY,SHORT_CLASSIC_KEY))


def _direction(side, **kwargs):
    result=macd_stoch_v21_target_v3(**kwargs)
    current=kwargs["current_target"].amount
    if side*current<0:
        return replace(result,target=TargetInventoryV3(0.),action="DIRECTION_FLAT",
                       reason=result.reason+"; inherited opposite inventory; flatten")
    if side*result.target.amount<0:
        return replace(result,target=TargetInventoryV3(0.),action="DIRECTION_VETO",
                       reason=result.reason+"; opposite direction prohibited")
    return result


def classic_long_target_v3(**kwargs):
    return _direction(1,**kwargs)


def classic_short_target_v3(**kwargs):
    return _direction(-1,**kwargs)
