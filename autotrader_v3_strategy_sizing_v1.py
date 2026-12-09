from __future__ import annotations

"""Resolve pure V3 strategy amount parameters from Saxo instrument rules.

The strategy owns behavior in *tranches*. Saxo owns what one legal amount tranche is.
This keeps strategy semantics independent from a Tech100-specific 0.01 assumption.
"""

from autotrader_open_sizing_v2 import EntryInstrumentRulesV2, minimum_legal_amount_v2
from autotrader_v3_domain import TargetInventoryV3
from autotrader_v3_macd_histogram_v1 import (
    STRATEGY_KEY_V3 as HISTOGRAM_KEY,
    MacdHistogramConfigV3,
)
from autotrader_v3_macd_histogram_flip_build_v1 import (
    STRATEGY_KEY_V3 as HISTOGRAM_FLIP_BUILD_KEY,
)
from autotrader_v3_macd_histogram_peak_flip_v1 import STRATEGY_KEY_V3 as PEAK_FLIP_KEY
from autotrader_v3_macd_flip_v1 import STRATEGY_KEY_V3 as FLIP_KEY
from autotrader_v3_macd_stoch_v1 import STRATEGY_KEY_V3 as STOCH_KEY
from autotrader_v3_macd_stoch_v2 import STRATEGY_KEY_V3 as STOCH_V2_KEY
from autotrader_v3_classic_direction_v1 import (CLASSIC_DIRECTION_KEYS, LONG_CLASSIC_KEY, SHORT_CLASSIC_KEY, classic_long_target_v3, classic_short_target_v3)
from autotrader_v3_macd_stoch_v21 import STRATEGY_KEY_V3 as STOCH_V21_KEY
from autotrader_v3_macd_stoch_v21_split_v1 import SPLIT_KEYS_V3
from autotrader_v3_macd_stoch_v21_split_v3 import ALL_SPLIT_KEYS_V3
from autotrader_v3_macd_stoch_v22_flip import STRATEGY_KEY_V3 as STOCH_V22_KEY
from autotrader_v3_macd_stoch_v23_hybrid import RUNTIME_KEY as HYBRID_KEY
from autotrader_v3_macd_stoch_rhythm_build_v1 import STRATEGY_KEY_V3 as RHYTHM_BUILD_KEY
from autotrader_v3_rhythm_trend_v1 import STRATEGY_KEY_V3 as RHYTHM_TREND_KEY
from autotrader_v3_fractal_rhythm_variants_v1 import (
    RHYTHM_BUILD_FRACTAL_KEY_V3,RHYTHM_TREND_FRACTAL_KEY_V3,
)
from autotrader_v3_vwap_regime_histogram_v1 import STRATEGY_KEY_V3 as VWAP_REGIME_KEY
from autotrader_v3_macd_regime_histogram_v1 import STRATEGY_KEY_V3 as MACD_REGIME_HIST_KEY
from autotrader_v3_aen2_sticky_regime_v1 import STRATEGY_KEY_V3 as AEN2_STICKY_KEY
from autotrader_v3_aen21_sticky_fast_exit_v1 import STRATEGY_KEY_V3 as AEN21_FAST_EXIT_KEY
from autotrader_v3_precross_price_v1 import PRECROSS_KEY_V3,HIST_PRICE_KEY_V3
from autotrader_v3_pricetrend_v1 import STRATEGY_KEY_V3 as PRICETREND_KEY,BASELINE_KEY_V3 as SMA_BASELINE_KEY
from autotrader_v3_hyper_chase_live_v1 import HYPER_RUNTIME_KEYS
from autotrader_v3_tick_shadow_live_v1 import TICK_RUNTIME_KEYS
from autotrader_v3_aen_core_bridge_v1 import AEN_CORE_KEYS_V3
from autotrader_v3_fraktal1_bridge_v1 import FRAKTAL1_RUNTIME_KEYS_V3
from autotrader_v3_macd_trailing_v1 import (
    STRATEGY_KEY_V3 as TRAILING_KEY,
    MacdTrailingConfigV3,
)

DEFAULT_MAX_TRANCHES_V3 = 10


def strategy_amount_config_v3(
    *,
    strategy_key: str,
    rules: EntryInstrumentRulesV2,
    max_tranches: int = DEFAULT_MAX_TRANCHES_V3,
):
    """Return the amount config for one runtime strategy and exact Saxo product.

    V3's current inventory domain has 0.01 precision. Fail closed rather than
    silently rounding an instrument that needs finer amount precision.
    """

    count = int(max_tranches)
    if count <= 0:
        raise ValueError("max_tranches must be positive")

    tranche = float(minimum_legal_amount_v2(rules))
    canonical = TargetInventoryV3(tranche).amount
    if abs(canonical - tranche) > 1e-9:
        raise ValueError(
            f"Saxo legal amount {tranche:g} is finer than V3 inventory precision"
        )
    maximum = tranche * count

    if strategy_key in {TRAILING_KEY, FLIP_KEY, STOCH_KEY, STOCH_V2_KEY, STOCH_V21_KEY, LONG_CLASSIC_KEY, SHORT_CLASSIC_KEY, STOCH_V22_KEY, RHYTHM_BUILD_KEY, RHYTHM_BUILD_FRACTAL_KEY_V3} | ALL_SPLIT_KEYS_V3:
        return MacdTrailingConfigV3(tranche=tranche, max_inventory=maximum)
    if strategy_key in (HYPER_RUNTIME_KEYS | TICK_RUNTIME_KEYS | {HYBRID_KEY,PRICETREND_KEY,SMA_BASELINE_KEY,PRECROSS_KEY_V3,HIST_PRICE_KEY_V3,HISTOGRAM_KEY, HISTOGRAM_FLIP_BUILD_KEY, PEAK_FLIP_KEY, VWAP_REGIME_KEY, MACD_REGIME_HIST_KEY, AEN2_STICKY_KEY, AEN21_FAST_EXIT_KEY} | AEN_CORE_KEYS_V3 | FRAKTAL1_RUNTIME_KEYS_V3 | {RHYTHM_TREND_KEY, RHYTHM_TREND_FRACTAL_KEY_V3}):

        return MacdHistogramConfigV3(tranche=tranche, max_inventory=maximum)
    raise ValueError(f"unsupported V3 amount-config strategy: {strategy_key}")


__all__ = ["DEFAULT_MAX_TRANCHES_V3", "strategy_amount_config_v3"]
