import os

import psycopg


def main():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("環境変数 DATABASE_URL が設定されていません")

    # このトランザクション内では PostgreSQL 自身が書き込みを拒否する。
    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")

                print("=" * 64)
                print("PROJECT ORION: READ-ONLY MARKET DATA DIAGNOSTICS")
                print("Database transaction: READ ONLY")
                print("=" * 64)

                cur.execute("""
                    SELECT
                        symbol,
                        COUNT(*) AS bars,
                        MIN(timestamp) AS first_timestamp,
                        MAX(timestamp) AS latest_timestamp
                    FROM price_bars
                    GROUP BY symbol
                    ORDER BY symbol
                """)
                print("\n[PRICE BARS]")
                for row in cur.fetchall():
                    print(
                        f"{row[0]}: bars={row[1]}, "
                        f"first={row[2]}, latest={row[3]}"
                    )

                cur.execute("""
                    SELECT
                        symbol,
                        COUNT(*) AS invalid_bars
                    FROM price_bars
                    WHERE
                        open <= 0 OR high <= 0 OR low <= 0 OR close <= 0
                        OR high < low
                        OR high < GREATEST(open, close)
                        OR low > LEAST(open, close)
                    GROUP BY symbol
                    ORDER BY symbol
                """)
                print("\n[INVALID OHLC]")
                invalid_rows = cur.fetchall()
                if invalid_rows:
                    for row in invalid_rows:
                        print(f"{row[0]}: {row[1]}")
                else:
                    print("No invalid OHLC bars found.")

                cur.execute("""
                    SELECT
                        symbol,
                        COUNT(*) AS flat_bars,
                        MIN(timestamp) AS first_timestamp,
                        MAX(timestamp) AS latest_timestamp
                    FROM price_bars
                    WHERE open = high AND high = low AND low = close
                    GROUP BY symbol
                    ORDER BY symbol
                """)
                print("\n[OHLC-ALL-EQUAL BARS]")
                flat_rows = cur.fetchall()
                if flat_rows:
                    for row in flat_rows:
                        print(
                            f"{row[0]}: count={row[1]}, "
                            f"first={row[2]}, latest={row[3]}"
                        )
                else:
                    print("No OHLC-all-equal bars found.")

                cur.execute("""
                    SELECT symbol, timestamp, open, high, low, close
                    FROM price_bars
                    WHERE open = high AND high = low AND low = close
                    ORDER BY timestamp DESC, symbol
                    LIMIT 100
                """)
                print("\n[RECENT FLAT BAR DETAILS: MAX 100]")
                for row in cur.fetchall():
                    print(
                        f"{row[0]} | {row[1]} | "
                        f"O={row[2]} H={row[3]} L={row[4]} C={row[5]}"
                    )

                cur.execute("""
                    SELECT symbol, classification, COUNT(*)
                    FROM data_gaps
                    GROUP BY symbol, classification
                    ORDER BY symbol, classification
                """)
                print("\n[RECORDED DATA GAPS]")
                for row in cur.fetchall():
                    print(f"{row[0]} | {row[1]} | {row[2]}")

                cur.execute("""
                    SELECT comparison_status, COUNT(*)
                    FROM source_price_comparisons
                    GROUP BY comparison_status
                    ORDER BY comparison_status
                """)
                print("\n[SOURCE COMPARISONS]")
                for row in cur.fetchall():
                    print(f"{row[0]}: {row[1]}")

                print("\nCompleted. No database writes were permitted.")


if __name__ == "__main__":
    main()
