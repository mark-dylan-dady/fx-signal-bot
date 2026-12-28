"""Read-only five-pair timestamp synchronization report for ORION."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
WINDOW_DAYS = 5


def report():
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)

    query = """
        SELECT
            timestamp,
            COUNT(DISTINCT symbol) AS pair_count,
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
            rows = cur.fetchall()

    coverage_counts = {count: 0 for count in range(1, 6)}
    missing_counts = {symbol: 0 for symbol in SYMBOLS}

    for row in rows:
        pair_count = int(row[1])
        coverage_counts[pair_count] += 1
        for symbol, present in zip(SYMBOLS, row[2:]):
            if not present:
                missing_counts[symbol] += 1

    print("=" * 86)
    print("PROJECT ORION: FIVE-PAIR TIMESTAMP SYNCHRONIZATION")
    print(f"Window start: {since:%Y-%m-%d %H:%M:%S UTC}")
    print(f"Report time:  {now:%Y-%m-%d %H:%M:%S UTC}")
    print("Database mode: READ ONLY")
    print("=" * 86)
    print(f"Observed distinct timestamps: {len(rows):,}")
    print("\nTIMESTAMP COVERAGE")
    print("Pairs present | Timestamp count")
    print("-" * 36)
    for count in range(5, 0, -1):
        print(f"{count:12d} | {coverage_counts[count]:,}")

    print("\nABSENT PAIR COUNTS")
    print("(Counted only at timestamps where at least one of the five pairs exists.)")
    print("-" * 54)
    for symbol in SYMBOLS:
        print(f"{symbol:8s} | absent at {missing_counts[symbol]:,} observed timestamps")

    print("\nNOTES")
    print("- Timestamps are matched exactly; no rounding or nearest-time matching is used.")
    print("- A timestamp is counted when at least one selected pair has a stored bar.")
    print("- Missing pairs are not automatically classified as collection failures.")
    print("- This report does not identify market closures or infer their causes.")
    print("- Reads price_bars only; no rows are inserted, updated, or deleted.")
    print("=" * 86)


if __name__ == "__main__":
    report()
