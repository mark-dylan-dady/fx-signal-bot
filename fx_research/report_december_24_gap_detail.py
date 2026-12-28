"""Read-only detail report for Dec 24, 2026 five-pair coverage (UTC)."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
START = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)
GRID_SIZE = 288


def load_rows():
    end = START + INTERVAL * (GRID_SIZE - 1)
    query = """
        SELECT timestamp, symbol
        FROM price_bars
        WHERE timestamp >= %s
          AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (START, end, list(SYMBOLS)))
            return cur.fetchall()


def format_time(index):
    return (START + INTERVAL * index).strftime("%H:%M")


def make_runs(indices):
    if not indices:
        return []
    runs = []
    first = previous = indices[0]
    for value in indices[1:]:
        if value != previous + 1:
            runs.append((first, previous))
            first = value
        previous = value
    runs.append((first, previous))
    return runs


def show_runs(label, indices):
    runs = make_runs(indices)
    if not runs:
        print(f"{label}: none")
        return
    parts = []
    for first, last in runs:
        if first == last:
            parts.append(format_time(first))
        else:
            parts.append(f"{format_time(first)}-{format_time(last)}")
    print(f"{label}: " + ", ".join(parts))


def report():
    stored = {}
    for timestamp, symbol in load_rows():
        # Database timestamps are expected to be timezone-aware UTC.
        index = int((timestamp - START).total_seconds() // 300)
        if 0 <= index < GRID_SIZE and (timestamp - START) % INTERVAL == timedelta(0):
            stored.setdefault(index, set()).add(symbol)

    counts = [len(stored.get(i, set())) for i in range(GRID_SIZE)]
    print("=" * 96)
    print("PROJECT ORION: DECEMBER 24 FIVE-PAIR GAP DETAIL")
    print("Window: 2026-12-24 00:00 to 23:55 UTC")
    print("Database mode: READ ONLY")
    print("=" * 96)
    print("COVERAGE LEVELS")
    for n in range(5, -1, -1):
        print(f"{n}/5 pairs present: {counts.count(n)} timestamps")

    print("\nPAIR SUMMARY AND MISSING INTERVALS")
    for symbol in SYMBOLS:
        present = [i for i in range(GRID_SIZE) if symbol in stored.get(i, set())]
        missing = [i for i in range(GRID_SIZE) if symbol not in stored.get(i, set())]
        print(f"\n{symbol}: present={len(present)}/288 ({len(present)/288:.1%})")
        show_runs("  Present", present)
        show_runs("  Missing", missing)

    partial = [i for i, count in enumerate(counts) if 1 <= count <= 4]
    absent = [i for i, count in enumerate(counts) if count == 0]
    print("\nPARTIAL-COVERAGE TIMESTAMPS (at least one pair missing, at least one present)")
    for i in partial:
        present = [s for s in SYMBOLS if s in stored.get(i, set())]
        missing = [s for s in SYMBOLS if s not in stored.get(i, set())]
        print(f"{format_time(i)} UTC | present: {', '.join(present)} | missing: {', '.join(missing)}")

    print("\nALL-FIVE-PAIR-ABSENT INTERVALS")
    show_runs("  Absent", absent)
    print("\nNOTES")
    print("- This report describes stored price_bars, not confirmed market trading activity.")
    print("- Missing records do not by themselves establish a collection failure or market closure.")
    print("- Holiday schedules and causes are not inferred.")
    print("- The database transaction is READ ONLY; no data is changed.")
    print("=" * 96)


if __name__ == "__main__":
    report()
