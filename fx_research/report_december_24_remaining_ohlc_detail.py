"""Read-only raw OHLC inspection for the remaining three pairs on Dec 24."""
from datetime import datetime, timezone

from fx_research.db import get_connection

START = datetime(2026, 12, 24, 21, 35, tzinfo=timezone.utc)
END = datetime(2026, 12, 24, 22, 30, tzinfo=timezone.utc)
SYMBOLS = ("EUR/USD", "USD/JPY", "AUD/USD")


def main():
    query = """
        SELECT 'YAHOO' AS source, timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        UNION ALL
        SELECT 'DUKASCOPY' AS source, timestamp, symbol, open, high, low, close
        FROM dukascopy_price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol, source
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (START, END, list(SYMBOLS),
                               START, END, list(SYMBOLS)))
            rows = cur.fetchall()

    print("=" * 112)
    print("PROJECT ORION: DECEMBER 24 REMAINING THREE PAIRS - RAW OHLC DETAIL")
    print("Window: 2026-12-24 21:35 to 22:30 UTC")
    print("Symbols:", ", ".join(SYMBOLS))
    print("Database mode: READ ONLY")
    print("=" * 112)
    print("UTC   SYMBOL   SOURCE      OPEN        HIGH         LOW       CLOSE")
    for source, ts, symbol, o, h, low, c in rows:
        print(f"{ts:%H:%M} {symbol:7s} {source:9s} "
              f"{o:11.5f} {h:11.5f} {low:11.5f} {c:11.5f}")

    print("-" * 112)
    print("Rows returned:", len(rows))
    print("Compare Yahoo and Dukascopy OHLC values for all three pairs.")
    print("Check whether any source has fully flat OHLC bars from 22:00 UTC.")
    print("=" * 112)


if __name__ == "__main__":
    main()
