"""Read-only comparison of five-pair coverage across Dec 22-25, 2026 UTC."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
DATES = (
    datetime(2026, 12, 22, tzinfo=timezone.utc),
    datetime(2026, 12, 23, tzinfo=timezone.utc),
    datetime(2026, 12, 24, tzinfo=timezone.utc),
    datetime(2026, 12, 25, tzinfo=timezone.utc),
)
BAR_INTERVAL = timedelta(minutes=5)


def load_rows():
    start = DATES[0]
    end = DATES[-1] + timedelta(days=1) - BAR_INTERVAL
    query = """
        SELECT
            timestamp,
            symbol
        FROM price_bars
        WHERE timestamp >= %s
          AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (start, end, list(SYMBOLS)))
            return cur.fetchall()


def make_runs(values):
    if not values:
        return []
    runs = []
    current = values[0]
    start = 0
    for index in range(1, len(values)):
        if values[index] != current:
            runs.append((current, start, index - 1))
            current = values[index]
            start = index
    runs.append((current, start, len(values) - 1))
    return runs


def report():
    rows = load_rows()
    stored = {}
    for timestamp, symbol in rows:
        stored.setdefault(timestamp, set()).add(symbol)

    print("=" * 104)
    print("PROJECT ORION: FOUR-DAY FIVE-PAIR COVERAGE COMPARISON")
    print("Window: 2026-12-22 00:00 to 2026-12-25 23:55 UTC")
    print("Database mode: READ ONLY")
    print("=" * 104)
    print("DATE       | DAY | ANY-PAIR BARS | 5/5 BARS | 1-4/5 BARS | 0/5 BARS")
    print("-" * 78)

    for day in DATES:
        grid = [day + BAR_INTERVAL * i for i in range(288)]
        counts = [len(stored.get(ts, set())) for ts in grid]
        any_count = sum(count > 0 for count in counts)
        full_count = counts.count(5)
        partial_count = sum(1 for count in counts if 1 <= count <= 4)
        absent_count = counts.count(0)
        print(
            f"{day:%Y-%m-%d} | {day:%a} | {any_count:13d} | "
            f"{full_count:8d} | {partial_count:10d} | {absent_count:8d}"
        )

    print("\nPAIR PRESENCE BY DAY")
    print("DATE       | SYMBOL   | BARS | FIRST UTC | LAST UTC")
    print("-" * 60)
    for day in DATES:
        grid = [day + BAR_INTERVAL * i for i in range(288)]
        for symbol in SYMBOLS:
            present = [ts for ts in grid if symbol in stored.get(ts, set())]
            first = f"{present[0]:%H:%M}" if present else "none"
            last = f"{present[-1]:%H:%M}" if present else "none"
            print(f"{day:%Y-%m-%d} | {symbol:8s} | {len(present):4d} | {first:9s} | {last}")

    print("\nCOVERAGE LEVELS BY DAY")
    for day in DATES:
        grid = [day + BAR_INTERVAL * i for i in range(288)]
        counts = [len(stored.get(ts, set())) for ts in grid]
        levels = " ".join(f"{n}/5={counts.count(n)}" for n in range(5, -1, -1))
        print(f"{day:%Y-%m-%d} ({day:%a}): {levels}")

    print("\nNOTES")
    print("- Each day contains 288 expected five-minute UTC timestamps.")
    print("- Counts describe stored price_bars only; they do not establish market trading activity.")
    print("- Holiday and early-close schedules are not inferred by this report.")
    print("- A missing bar is not automatically a collection failure.")
    print("- The transaction is READ ONLY; no rows are inserted, updated, or deleted.")
    print("=" * 104)


if __name__ == "__main__":
    report()
