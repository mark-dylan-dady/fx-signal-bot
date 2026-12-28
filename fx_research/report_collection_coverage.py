"""Read-only collection coverage report for ORION's five FX pairs."""

from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection


SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")


def report_collection_coverage():
    now = datetime.now(timezone.utc)
    since_5d = now - timedelta(days=5)
    since_24h = now - timedelta(hours=24)

    query = """
        SELECT
            symbol,
            COUNT(*) AS total_bars,
            MIN(timestamp) AS first_timestamp,
            MAX(timestamp) AS latest_timestamp,
            COUNT(*) FILTER (WHERE timestamp >= %s) AS bars_5d,
            COUNT(*) FILTER (WHERE timestamp >= %s) AS bars_24h
        FROM price_bars
        WHERE symbol = ANY(%s)
        GROUP BY symbol
        ORDER BY symbol
    """

    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (since_5d, since_24h, list(SYMBOLS)))
            rows = cur.fetchall()

    by_symbol = {row[0]: row[1:] for row in rows}

    print("=" * 92)
    print("PROJECT ORION: PRICE COLLECTION COVERAGE")
    print(f"Report time: {now:%Y-%m-%d %H:%M:%S UTC}")
    print("Database mode: READ ONLY")
    print("=" * 92)
    print(
        f"{'SYMBOL':8s} | {'TOTAL':>9s} | {'FIRST (UTC)':19s} | "
        f"{'LATEST (UTC)':19s} | {'LAST 5D':>8s} | {'LAST 24H':>8s}"
    )
    print("-" * 92)

    for symbol in SYMBOLS:
        values = by_symbol.get(symbol)
        if values is None:
            print(
                f"{symbol:8s} | {'0':>9s} | {'NO DATA':19s} | "
                f"{'NO DATA':19s} | {'0':>8s} | {'0':>8s}"
            )
            continue

        total, first, latest, bars_5d, bars_24h = values
        first_text = first.strftime("%Y-%m-%d %H:%M") if first else "NO DATA"
        latest_text = latest.strftime("%Y-%m-%d %H:%M") if latest else "NO DATA"
        print(
            f"{symbol:8s} | {total:9,d} | {first_text:19s} | "
            f"{latest_text:19s} | {bars_5d:8,d} | {bars_24h:8,d}"
        )

    print("-" * 92)
    print("This report reads price_bars only. No rows are inserted, updated, or deleted.")
    print("=" * 92)


if __name__ == "__main__":
    report_collection_coverage()
