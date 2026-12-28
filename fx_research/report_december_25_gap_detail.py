"""Read-only inspection of five-pair coverage around the 2026-12-25 gap."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
LABELS = ("AJ", "EJ", "EU", "UJ", "AU")
START = datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 13, 0, tzinfo=timezone.utc)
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


def report():
    rows = load_coverage()
    by_timestamp = {row[0]: row[1:] for row in rows}
    expected = []
    timestamp = START
    while timestamp <= END:
        expected.append(timestamp)
        timestamp += BAR_INTERVAL

    pair_present = {symbol: 0 for symbol in SYMBOLS}
    coverage_counts = {count: 0 for count in range(6)}
    all_pair_absent = []

    print("=" * 92)
    print("PROJECT ORION: DECEMBER 25 FIVE-PAIR GAP DETAIL")
    print(f"Window: {START:%Y-%m-%d %H:%M} to {END:%H:%M} UTC")
    print("Database mode: READ ONLY")
    print("=" * 92)
    print("UTC TIME | AJ EJ EU UJ AU | PAIRS PRESENT")
    print("-" * 52)

    for timestamp in expected:
        flags = by_timestamp.get(timestamp, (False,) * len(SYMBOLS))
        count = sum(bool(flag) for flag in flags)
        coverage_counts[count] += 1
        for symbol, present in zip(SYMBOLS, flags):
            if present:
                pair_present[symbol] += 1
        if count == 0:
            all_pair_absent.append(timestamp)

        pattern = " ".join("Y" if flag else "-" for flag in flags)
        present_names = ",".join(
            label for label, flag in zip(LABELS, flags) if flag
        ) or "NONE"
        print(f"{timestamp:%H:%M}   | {pattern} | {count}/5 ({present_names})")

    print("\nCOVERAGE SUMMARY")
    print(f"Expected five-minute timestamps: {len(expected)}")
    print(f"Stored timestamps (any pair):    {len(by_timestamp)}")
    print(f"All five pairs absent:           {len(all_pair_absent)}")
    for count in range(5, -1, -1):
        print(f"{count} pairs present: {coverage_counts[count]} timestamps")
    print("\nPRESENT BARS BY PAIR")
    for symbol in SYMBOLS:
        print(f"{symbol:8s} | {pair_present[symbol]}")

    print("\nALL-PAIR ABSENT TIMESTAMPS")
    if all_pair_absent:
        print(", ".join(f"{ts:%H:%M}" for ts in all_pair_absent))
    else:
        print("None")

    print("\nNOTES")
    print("- The expected grid is generated at exact five-minute intervals.")
    print("- A timestamp absent for all five pairs is shown as NONE.")
    print("- Presence/absence does not establish why a bar is missing.")
    print("- This report reads price_bars only; no rows are inserted, updated, or deleted.")
    print("=" * 92)


if __name__ == "__main__":
    report()
