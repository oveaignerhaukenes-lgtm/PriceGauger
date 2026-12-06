"""Align price series to a common completed candle before rebasing."""

from trading_desk import utc


def align_comparison_bars_v1(primary_name, primary_bars, comparison_bars):
    series = {primary_name: primary_bars,
              **{name: bars for name, bars in comparison_bars.items() if bars}}
    if len(series) < 2:
        return {}
    common = set.intersection(*(
        {utc(bar.bar_time) for bar in bars if bar.close > 0}
        for bars in series.values()
    ))
    if not common:
        return {}
    anchor = min(common)
    return {name: tuple(bar for bar in bars if utc(bar.bar_time) >= anchor)
            for name, bars in series.items()}
