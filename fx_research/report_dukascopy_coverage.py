"""Read-only inventory of Dukascopy coverage for ORION's five FX pairs.

Run: python -m fx_research.report_dukascopy_coverage
Reads dukascopy_price_bars only. Never writes to the database.
"""
from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")


def main():
    inventory_sql = """
        SELECT symbol, COUNT(*) AS bars,
               MIN(timestamp) AS first_ts,
               MAX(timestamp) AS last_ts
        FROM dukascopy_price_bars
        WHERE symbol = ANY(%s)
        GROUP BY symbol
        ORDER BY symbol
    """
    daily_sql = """
        SELECT symbol,
               (timestamp AT TIME ZONE 'UTC')::date AS utc_date,
               COUNT(*) AS bars,
               MIN(timestamp) AS first_ts,
               MAX(timestamp) AS last_ts,
               COUNT(*) FILTER (
                   WHERE open = high AND high = low AND low = close
               ) AS fully_flat_ohlc
        FROM dukascopy_price_bars
        WHERE symbol = ANY(%s)
          AND timestamp >= TIMESTAMPTZ '2026-12-22 00:00:00+00'
          AND timestamp <  TIMESTAMPTZ '2026-12-27 00:00:00+00'
        GROUP BY symbol, (timestamp AT TIME ZONE 'UTC')::date
        ORDER BY utc_date, symbol
    """

    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(inventory_sql, (list(SYMBOLS),))
            inventory = cur.fetchall()
            cur.execute(daily_sql, (list(SYMBOLS),))
            daily = cur.fetchall()

    print("=" * 112)
    print("PROJECT ORION: DUKASCOPY DATABASE COVERAGE")
    print("Database mode: READ ONLY | Table: dukascopy_price_bars")
    print("Pairs:", ", ".join(SYMBOLS))
    print("=" * 112)

    print("\n1) ALL-TIME DATABASE INVENTORY")
    print("SYMBOL   TOTAL_BARS  FIRST_UTC                 LAST_UTC")
    indexed = {row[0]: row for row in inventory}
    for symbol in SYMBOLS:
        row = indexed.get(symbol)
        if row is None:
            print(f"{symbol:7s} {0:10d}  no records found")
        else:
            _, count, first_ts, last_ts = row
            print(f"{symbol:7s} {count:10d}  "
                  f"{first_ts:%Y-%m-%d %H:%M}  {last_ts:%Y-%m-%d %H:%M}")

    print("\n2) DAILY COVERAGE: 2026-12-22 THROUGH 2026-12-26 UTC")
    print("UTC_DATE   SYMBOL   BARS  FIRST_UTC  LAST_UTC  FULLY_FLAT_OHLC")
    daily_index = {(row[0], row[1]): row for row in daily}
    for day in ("2026-12-22", "2026-12-23", "2026-12-24",
                "2026-12-25", "2026-12-26"):
        for symbol in SYMBOLS:
            row = daily_index.get((symbol, __import__("datetime").date.fromisoformat(day)))
            if row is None:
                print(f"{day}  {symbol:7s} {0:5d}  no records")
            else:
                _, _, count, first_ts, last_ts, flat_count = row
                print(f"{day}  {symbol:7s} {count:5d}  "
                      f"{first_ts:%H:%M}      {last_ts:%H:%M}      {flat_count:5d}")

    print("\n3) INTERPRETATION NOTES")
    print("- Zero rows means no Dukascopy records are currently stored for that symbol/date.")
    print("- This does not prove Dukascopy itself has no downloadable historical data.")
    print("- FULLY_FLAT_OHLC counts bars where open, high, low and close are identical.")
    print("- This report is read-only and does not download, insert, update or delete data.")
    print("=" * 112)


if __name__ == "__main__":
    main()
