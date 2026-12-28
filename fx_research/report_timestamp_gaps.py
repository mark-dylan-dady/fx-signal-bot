"""Read-only time-pattern report for missing five-pair timestamps in ORION."""

from collections import Counter
from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
WINDOW_DAYS = 5
BAR_INTERVAL = timedelta(minutes=5)


def load_timestamp_coverage(since):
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
          AND symbol = ANY(%s)
        GROUP BY timestamp
        ORDER BY timestamp
    """

    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (since, list(SYMBOLS)))
            return cur.fetchall()


def analyze(rows):
    missing_by_symbol = {symbol: 0 for symbol in SYMBOLS}
    hour_counts = {symbol: Counter() for symbol in SYMBOLS}
    weekday_counts = {symbol: Counter() for symbol in SYMBOLS}
    run_counts = {symbol: 0 for symbol in SYMBOLS}
    longest_run = {symbol: (0, None, None) for symbol in SYMBOLS}

    active_run = {
        symbol: {"length": 0, "start": None, "last": None}
        for symbol in SYMBOLS
    }

    def finish_run(symbol):
        run = active_run[symbol]
        if run["length"] == 0:
            return
        run_counts[symbol] += 1
        if run["length"] > longest_run[symbol][0]:
            longest_run[symbol] = (
                run["length"], run["start"], run["last"]
            )
        run["length"] = 0
        run["start"] = None
        run["last"] = None

    previous_timestamp = None
    for row in rows:
        timestamp = row[0]
        present_flags = row[1:]

        # A gap run is continuous only across consecutive observed 5-minute
        # timestamps. A missing union timestamp breaks the run.
        if (
            previous_timestamp is not None
            and timestamp - previous_timestamp != BAR_INTERVAL
        ):
            for symbol in SYMBOLS:
                finish_run(symbol)

        for symbol, present in zip(SYMBOLS, present_flags):
            run = active_run[symbol]
            if present:
                finish_run(symbol)
                continue

            missing_by_symbol[symbol] += 1
            hour_counts[symbol][timestamp.hour] += 1
            weekday_counts[symbol][timestamp.strftime("%a")] += 1

            if run["length"] == 0:
                run["start"] = timestamp
            run["length"] += 1
            run["last"] = timestamp

        previous_timestamp = timestamp

    for symbol in SYMBOLS:
        finish_run(symbol)

    return missing_by_symbol, hour_counts, weekday_counts, run_counts, longest_run


def report():
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    rows = load_timestamp_coverage(since)
    missing, hours, weekdays, runs, longest = analyze(rows)

    print("=" * 88)
    print("PROJECT ORION: FIVE-PAIR TIMESTAMP GAP PATTERNS")
    print(f"Window start: {since:%Y-%m-%d %H:%M:%S UTC}")
    print(f"Report time:  {now:%Y-%m-%d %H:%M:%S UTC}")
    print("Database mode: READ ONLY")
    print("=" * 88)
    print(f"Observed distinct timestamps: {len(rows):,}")
    print("\nPAIR GAP SUMMARY")
    print("SYMBOL   | Missing observed timestamps | Gap runs | Longest run")
    print("-" * 72)
    for symbol in SYMBOLS:
        length, start, end = longest[symbol]
        if length:
            duration = length * 5
            longest_text = (
                f"{length} bars / {duration} min "
                f"({start:%m-%d %H:%M} to {end:%H:%M} UTC)"
            )
        else:
            longest_text = "none"
        print(
            f"{symbol:8s} | {missing[symbol]:26,d} | "
            f"{runs[symbol]:8,d} | {longest_text}"
        )

    print("\nMISSING TIMESTAMPS BY UTC HOUR")
    print("Only nonzero hour buckets are shown.")
    for symbol in SYMBOLS:
        entries = ", ".join(
            f"{hour:02d}:00={count}"
            for hour, count in sorted(hours[symbol].items())
        ) or "none"
        print(f"{symbol:8s} | {entries}")

    print("\nMISSING TIMESTAMPS BY UTC WEEKDAY")
    for symbol in SYMBOLS:
        entries = ", ".join(
            f"{day}={weekdays[symbol][day]}"
            for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
            if weekdays[symbol][day]
        ) or "none"
        print(f"{symbol:8s} | {entries}")

    print("\nNOTES")
    print("- Counts include only timestamps where at least one selected pair has a bar.")
    print("- A gap run requires consecutive observed timestamps exactly five minutes apart.")
    print("- Runs are not extended across timestamps absent for all five pairs.")
    print("- UTC hour and weekday patterns are descriptive, not causal explanations.")
    print("- Missing timestamps are not automatically classified as collection failures.")
    print("- This report reads price_bars only; no rows are inserted, updated, or deleted.")
    print("=" * 88)


if __name__ == "__main__":
    report()
