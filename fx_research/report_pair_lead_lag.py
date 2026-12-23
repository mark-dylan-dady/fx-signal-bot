"""Read-only lead/lag correlation report for ORION's five FX pairs.

Run with:
    python -m fx_research.report_pair_lead_lag --days 30 --max-lag-bars 6

A positive lag means the first-listed pair's return is compared with the
second-listed pair's return later by that many five-minute bars. A negative
lag means the second-listed pair leads the first-listed pair.

This is exploratory correlation, not evidence of causation or a trading signal.
"""

import argparse
from datetime import timedelta
from itertools import combinations

from fx_research.report_pair_relationships import (
    BAR_INTERVAL,
    DEFAULT_DAYS,
    SYMBOLS,
    build_returns,
    load_bars,
    pearson_correlation,
)


DEFAULT_MAX_LAG_BARS = 6
DEFAULT_MIN_SAMPLES = 100


def lagged_values(first_returns, second_returns, lag_bars):
    """Align first[t] with second[t + lag]; positive lag means first leads."""
    delta = BAR_INTERVAL * lag_bars
    matched_times = sorted(
        timestamp
        for timestamp in first_returns
        if timestamp + delta in second_returns
    )
    first_values = [first_returns[timestamp] for timestamp in matched_times]
    second_values = [
        second_returns[timestamp + delta] for timestamp in matched_times
    ]
    return first_values, second_values, len(matched_times)


def describe_strength(correlation):
    if correlation is None:
        return "UNDEFINED"
    magnitude = abs(correlation)
    if magnitude >= 0.7:
        return "strong"
    if magnitude >= 0.3:
        return "moderate"
    return "weak"


def report(days, max_lag_bars, min_samples):
    rows = load_bars(days)
    returns_by_symbol, rejected, bars_by_symbol, excluded_inactive = build_returns(rows)

    print("=" * 88)
    print("PROJECT ORION: FIVE-PAIR LEAD/LAG CORRELATION")
    print(f"Window: last {days} days | Bar interval: 5 minutes")
    print(f"Lag range: -{max_lag_bars} to +{max_lag_bars} bars")
    print("Database mode: READ ONLY")
    print(f"Synchronized all-five zero-return intervals excluded: {excluded_inactive:,}")
    print("=" * 88)

    print("\nDATA COVERAGE")
    for symbol in SYMBOLS:
        print(
            f"{symbol:8s} | valid OHLC bars={len(bars_by_symbol[symbol]):6d} "
            f"| valid returns={len(returns_by_symbol[symbol]):6d} "
            f"| rejected OHLC={rejected[symbol]:4d}"
        )

    print("\nDATE COVERAGE")
    daily_counts = {}
    for symbol in SYMBOLS:
        timestamps = [timestamp for timestamp, _ in bars_by_symbol[symbol]]
        if not timestamps:
            print(f"{symbol:8s} | no valid timestamps")
            continue
        counts = {}
        for timestamp in timestamps:
            day = timestamp.date().isoformat()
            counts[day] = counts.get(day, 0) + 1
        daily_counts[symbol] = counts
        print(
            f"{symbol:8s} | first={min(timestamps)} | "
            f"last={max(timestamps)} | active_days={len(counts):2d}"
        )

    all_days = sorted({day for counts in daily_counts.values() for day in counts})
    print("\\nDAILY VALID OHLC BAR COUNTS")
    print("Date       " + " ".join(f"{symbol:>8s}" for symbol in SYMBOLS))
    for day in all_days:
        values = " ".join(
            f"{daily_counts.get(symbol, {}).get(day, 0):8d}"
            for symbol in SYMBOLS
        )
        print(f"{day} {values}")

    print("\nBEST ABSOLUTE CORRELATION PER PAIR")
    print("Pair                    Lead direction       Lag       Samples    Pearson r")
    print("-" * 88)

    for first, second in combinations(SYMBOLS, 2):
        candidates = []
        for lag_bars in range(-max_lag_bars, max_lag_bars + 1):
            x_values, y_values, sample_count = lagged_values(
                returns_by_symbol[first],
                returns_by_symbol[second],
                lag_bars,
            )
            if sample_count < min_samples:
                continue
            correlation = pearson_correlation(x_values, y_values)
            if correlation is not None:
                candidates.append((abs(correlation), correlation, lag_bars, sample_count))

        if not candidates:
            print(f"{first:8s} - {second:8s}  INSUFFICIENT (minimum {min_samples} samples)")
            continue

        _, correlation, lag_bars, sample_count = max(candidates, key=lambda item: item[0])
        if lag_bars > 0:
            direction = first + " leads"
        elif lag_bars < 0:
            direction = second + " leads"
        else:
            direction = "simultaneous"
        lag_minutes = abs(lag_bars) * 5
        lag_label = "0 min" if lag_bars == 0 else f"{lag_minutes} min"
        print(
            f"{first:8s} - {second:8s}  {direction:18s} "
            f"{lag_label:>8s}  {sample_count:8d}  {correlation:+.4f}"
        )

    print("\nFULL LAG SCAN")
    print("Pair                    Lag bars   Lag minutes   Samples    Pearson r   Strength")
    print("-" * 88)
    for first, second in combinations(SYMBOLS, 2):
        for lag_bars in range(-max_lag_bars, max_lag_bars + 1):
            x_values, y_values, sample_count = lagged_values(
                returns_by_symbol[first],
                returns_by_symbol[second],
                lag_bars,
            )
            correlation = (
                pearson_correlation(x_values, y_values)
                if sample_count >= min_samples
                else None
            )
            pair_label = f"{first:8s} - {second:8s}"
            correlation_text = f"{correlation:+.4f}" if correlation is not None else "N/A"
            strength = describe_strength(correlation)
            print(
                f"{pair_label:23s} {lag_bars:9d} "
                f"{lag_bars * 5:12d} {sample_count:9d} "
                f"{correlation_text:>12s}   {strength}"
            )

    print("\nINTERPRETATION")
    print("- Positive lag: the first-listed pair moves earlier; the second is measured later.")
    print("- Negative lag: the second-listed pair moves earlier; the first is measured later.")
    print("- Zero lag: both returns are measured in the same five-minute interval.")
    print("- Only exact timestamp offsets are matched; missing bars are never bridged.")
    print("- A strong result is a candidate relationship, not proof of causation or predictability.")
    print("- The strongest lag is selected from a scan; verify it in separate time windows.")
    print("- The five pairs share currencies, so common-currency exposure can create correlation.")
    print("- This report reads price_bars only and does not write to Neon.")
    print("=" * 88)


def main():
    parser = argparse.ArgumentParser(
        description="Read-only lead/lag correlation report for ORION."
    )
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    parser.add_argument("--max-lag-bars", type=int, default=DEFAULT_MAX_LAG_BARS)
    parser.add_argument("--min-samples", type=int, default=DEFAULT_MIN_SAMPLES)
    args = parser.parse_args()

    if args.days < 1:
        parser.error("--days must be at least 1")
    if args.max_lag_bars < 0:
        parser.error("--max-lag-bars must be zero or greater")
    if args.min_samples < 2:
        parser.error("--min-samples must be at least 2")

    report(args.days, args.max_lag_bars, args.min_samples)


if __name__ == "__main__":
    main()
