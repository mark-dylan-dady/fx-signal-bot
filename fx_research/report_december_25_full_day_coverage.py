"""Read-only five-pair coverage timeline for all of 2026-12-25 UTC."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
LABELS = ("AJ", "EJ", "EU", "UJ", "AU")
START = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 23, 55, tzinfo=timezone.utc)
BAR_INTERVAL = timedelta(minutes=5)


def load_coverage():
    query = """
        SELECT
            timestamp,
            BOOL_OR(symbol = 'AUD/JPY') AS aud_jpy,
            BOOL_OR(symbol = 'EUR/JPY') AS eur_jpy,
            BOOL_OR(symbol = 'EUR/USD') AS eur_usd,
            BOOL_OR(symbol = 'USD/JPY') AS usd_jpy,
            BOOL_OR(symbol = 'AUD/USD') AS aud_usd
        FROM price_bars
        WHERE timestamp >= %s
          AND timestamp <= %s
          AND symbol = ANY(%s)
        GROUP BY timestamp
        ORDER BY timestamp
    """

    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (START, END, list(SYMBOLS)))
            return cur.fetchall()


def make_runs(values):
    """Return consecutive (value, start_index, end_index) runs, inclusive."""
    if not values:
        return []
    runs = []
    run_value = values[0]
    run_start = 0
    for index in range(1, len(values)):
        if values[index] != run_value:
            runs.append((run_value, run_start, index - 1))
            run_value = values[index]
            run_start = index
    runs.append((run_value, run_start, len(values) - 1))
    return runs


def format_range(grid, start_index, end_index):
    start = grid[start_index]
    end = grid[end_index]
    if start == end:
        return f"{start:%H:%M}"
    return f"{start:%H:%M}-{end:%H:%M}"


def report():
    rows = load_coverage()
    by_timestamp = {row[0]: tuple(bool(value) for value in row[1:]) for row in rows}

    grid = []
    timestamp = START
    while timestamp <= END:
        grid.append(timestamp)
        timestamp += BAR_INTERVAL

    flags_by_pair = {
        symbol: [by_timestamp.get(ts, (False,) * len(SYMBOLS))[i]
                 for ts in grid]
        for i, symbol in enumerate(SYMBOLS)
    }
    pair_counts = {
        symbol: sum(flags)
        for symbol, flags in flags_by_pair.items()
    }
    coverage_counts = [sum(by_timestamp.get(ts, (False,) * len(SYMBOLS)))
                       for ts in grid]

    print("=" * 96)
    print("PROJECT ORION: DECEMBER 25 FULL-DAY FIVE-PAIR COVERAGE")
    print(f"Window: {START:%Y-%m-%d %H:%M} to {END:%H:%M} UTC")
    print("Database mode: READ ONLY")
    print("=" * 96)
    print(f"Expected five-minute timestamps: {len(grid)}")
    print(f"Observed timestamps (any pair): {len(rows)}")
    print(f"All-five-pairs-absent timestamps: {coverage_counts.count(0)}")

    print("\nPAIR PRESENCE")
    print("SYMBOL   | BARS | FIRST UTC | LAST UTC | PRESENCE INTERVALS")
    print("-" * 96)
    for symbol in SYMBOLS:
        flags = flags_by_pair[symbol]
        present_runs = [run for run in make_runs(flags) if run[0]]
        first = next((grid[i] for i, value in enumerate(flags) if value), None)
        last = next((grid[i] for i in range(len(flags) - 1, -1, -1) if flags[i]), None)
        intervals = ", ".join(format_range(grid, start, end)
                              for _, start, end in present_runs) or "none"
        first_text = f"{first:%H:%M}" if first else "none"
        last_text = f"{last:%H:%M}" if last else "none"
        print(f"{symbol:8s} | {pair_counts[symbol]:4d} | {first_text:9s} | "
              f"{last_text:8s} | {intervals}")

    print("\nCOVERAGE LEVELS")
    print("PAIRS PRESENT | FIVE-MINUTE TIMESTAMPS")
    print("-" * 40)
    for count in range(5, -1, -1):
        print(f"{count:13d} | {coverage_counts.count(count)}")

    print("\nCOVERAGE-LEVEL INTERVALS")
    print("Consecutive timestamps with the same number of pairs present.")
    for count, start, end in make_runs(coverage_counts):
        print(f"{count}/5 pairs | {format_range(grid, start, end)}")

    print("\nALL-PAIR ABSENT INTERVALS")
    absent_runs = [(start, end) for value, start, end in make_runs(coverage_counts)
                   if value == 0]
    if absent_runs:
        for start, end in absent_runs:
            print(format_range(grid, start, end))
    else:
        print("none")

    print("\nNOTES")
    print("- Presence intervals are based on the exact five-minute UTC grid.")
    print("- A missing bar is not automatically a collection failure.")
    print("- This report describes stored price_bars only; it does not infer causes.")
    print("- The transaction is READ ONLY; no rows are inserted, updated, or deleted.")
    print("=" * 96)


if __name__ == "__main__":
    report()
