"""Read-only synchronized-return correlation report for ORION's five FX pairs.

Run with:
    python -m fx_research.report_pair_relationships --days 30

This report reads price_bars only. It does not write to Neon or modify source data.
Only structurally valid OHLC bars and exact consecutive five-minute returns are used.
Flat candles are retained: a zero-movement candle is not automatically bad data.
"""

import argparse
import math
from datetime import datetime, timedelta, timezone
from itertools import combinations

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
BAR_INTERVAL = timedelta(minutes=5)
DEFAULT_DAYS = 30
DEFAULT_MIN_SAMPLES = 30


def valid_ohlc(open_price, high, low, close):
    """Return True only when all OHLC values are finite, positive and coherent."""
    try:
        values = tuple(float(value) for value in (open_price, high, low, close))
    except (TypeError, ValueError):
        return False

    if not all(math.isfinite(value) and value > 0 for value in values):
        return False

    open_value, high_value, low_value, close_value = values
    return (
        high_value >= low_value
        and high_value >= max(open_value, close_value)
        and low_value <= min(open_value, close_value)
    )


def pearson_correlation(x_values, y_values):
    """Calculate Pearson's r without requiring NumPy."""
    count = len(x_values)
    if count < 2:
        return None

    x_mean = math.fsum(x_values) / count
    y_mean = math.fsum(y_values) / count
    x_delta = [value - x_mean for value in x_values]
    y_delta = [value - y_mean for value in y_values]

    x_sum_sq = math.fsum(value * value for value in x_delta)
    y_sum_sq = math.fsum(value * value for value in y_delta)
    if x_sum_sq <= 0 or y_sum_sq <= 0:
        return None

    covariance = math.fsum(
        x * y for x, y in zip(x_delta, y_delta)
    )
    result = covariance / math.sqrt(x_sum_sq * y_sum_sq)
    return max(-1.0, min(1.0, result))


def load_bars(days):
    """Load the requested window under a read-only transaction."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    placeholders = ", ".join(["%s"] * len(SYMBOLS))
    query = f"""
        SELECT timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s
          AND symbol IN ({placeholders})
        ORDER BY symbol, timestamp
    """

    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (since, *SYMBOLS))
            return cur.fetchall()


def build_returns(rows):
    """Create timestamp-aligned returns; never bridge a missing 5-minute bar."""
    bars_by_symbol = {symbol: [] for symbol in SYMBOLS}
    rejected_by_symbol = {symbol: 0 for symbol in SYMBOLS}

    for timestamp, symbol, open_price, high, low, close in rows:
        if symbol not in bars_by_symbol:
            continue
        if not valid_ohlc(open_price, high, low, close):
            rejected_by_symbol[symbol] += 1
            continue
        bars_by_symbol[symbol].append((timestamp, float(close)))

    returns_by_symbol = {}
    for symbol, bars in bars_by_symbol.items():
        returns = {}
        previous_time = None
        previous_close = None

        for timestamp, close in bars:
            if (
                previous_time is not None
                and timestamp - previous_time == BAR_INTERVAL
                and previous_close > 0
            ):
                change_pct = (close / previous_close - 1.0) * 100.0
                if math.isfinite(change_pct):
                    returns[timestamp] = change_pct

            previous_time = timestamp
            previous_close = close

        returns_by_symbol[symbol] = returns

    # Exclude timestamps where all five pairs have a valid, exactly zero
    # close-to-close return. These synchronized flat intervals can reflect
    # market-wide inactivity (for example, a closure) and can inflate
    # correlations without representing useful price discovery.
    common_all_pair_times = set.intersection(
        *(set(returns_by_symbol[symbol]) for symbol in SYMBOLS)
    )
    inactive_times = {
        timestamp
        for timestamp in common_all_pair_times
        if all(returns_by_symbol[symbol][timestamp] == 0.0 for symbol in SYMBOLS)
    }
    for symbol in SYMBOLS:
        for timestamp in inactive_times:
            returns_by_symbol[symbol].pop(timestamp, None)

    return returns_by_symbol, rejected_by_symbol, bars_by_symbol, len(inactive_times)


def report(days, min_samples):
    rows = load_bars(days)
    returns_by_symbol, rejected, bars_by_symbol, excluded_inactive = build_returns(rows)

    print("=" * 78)
    print("PROJECT ORION: FIVE-PAIR SYNCHRONIZED RETURN CORRELATION")
    print(f"Window: last {days} days | Bar interval: 5 minutes")
    print("Database mode: READ ONLY")
    print(f"Synchronized all-five zero-return intervals excluded: {excluded_inactive:,}")
    print("=" * 78)

    print("\nDATA COVERAGE")
    for symbol in SYMBOLS:
        print(
            f"{symbol:8s} | valid OHLC bars={len(bars_by_symbol[symbol]):6d} "
            f"| valid returns={len(returns_by_symbol[symbol]):6d} "
            f"| rejected OHLC={rejected[symbol]:4d}"
        )

    print("\nPAIRWISE CORRELATION (same 5-minute return timestamps)")
    print("Pair                    Samples       Pearson r       Assessment")
    print("-" * 78)

    for first, second in combinations(SYMBOLS, 2):
        common_times = sorted(
            set(returns_by_symbol[first])
            & set(returns_by_symbol[second])
        )
        x_values = [returns_by_symbol[first][t] for t in common_times]
        y_values = [returns_by_symbol[second][t] for t in common_times]
        correlation = pearson_correlation(x_values, y_values)

        if len(common_times) < min_samples:
            assessment = f"INSUFFICIENT (<{min_samples})"
            correlation_text = "N/A"
        elif correlation is None:
            assessment = "UNDEFINED (zero variance)"
            correlation_text = "N/A"
        else:
            correlation_text = f"{correlation:+.4f}"
            if correlation >= 0.7:
                assessment = "strong positive"
            elif correlation >= 0.3:
                assessment = "moderate positive"
            elif correlation <= -0.7:
                assessment = "strong negative"
            elif correlation <= -0.3:
                assessment = "moderate negative"
            else:
                assessment = "weak / near zero"

        pair_label = f"{first:8s} - {second:8s}"
        print(
            f"{pair_label:23s} {len(common_times):8d} "
            f"{correlation_text:>14s}   {assessment}"
        )

    print("\nNOTES")
    print("- Only timestamps shared by both pairs are compared.")
    print("- Returns are calculated only across exact consecutive 5-minute bars.")
    print("- Invalid OHLC rows are excluded; flat candles are retained individually.")
    print("- Intervals with valid zero returns in all five pairs are excluded.")
    print("- This filter marks synchronized inactivity; it does not prove a market closure.")
    print("- Correlation is descriptive, not proof of causation or predictability.")
    print("- Pairwise sample counts can differ; interpret small samples cautiously.")
    print("=" * 78)


def main():
    parser = argparse.ArgumentParser(
        description="Read-only synchronized-return correlation report for ORION."
    )
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    parser.add_argument("--min-samples", type=int, default=DEFAULT_MIN_SAMPLES)
    args = parser.parse_args()

    if args.days < 1:
        parser.error("--days must be at least 1")
    if args.min_samples < 2:
        parser.error("--min-samples must be at least 2")

    report(args.days, args.min_samples)


if __name__ == "__main__":
    main()
