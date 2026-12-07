import argparse
import logging
import math
from datetime import time, timedelta
from zoneinfo import ZoneInfo

from fx_research.db import get_connection


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

BAR_INTERVAL_MINUTES = 5
BAR_INTERVAL_SECONDS = BAR_INTERVAL_MINUTES * 60

NEW_YORK = ZoneInfo("America/New_York")

SYMBOLS = (
    "AUD/JPY",
    "EUR/JPY",
    "EUR/USD",
    "USD/JPY",
    "AUD/USD",
)


def is_market_open(timestamp) -> bool:
    """ニューヨーク時間を基準にFX市場の週末休場を判定する。"""

    local_time = timestamp.astimezone(NEW_YORK)
    weekday = local_time.weekday()
    clock = local_time.time()

    if weekday == 5:
        return False
    if weekday == 6:
        return clock >= time(17, 0)
    if weekday == 4:
        return clock < time(17, 0)
    return True


def count_open_slots(previous, current) -> int:
    """2本の足の間にある市場営業時間内の5分区間を数える。"""

    count = 0
    timestamp = previous + timedelta(minutes=BAR_INTERVAL_MINUTES)

    while timestamp < current:
        if is_market_open(timestamp):
            count += 1
        timestamp += timedelta(minutes=BAR_INTERVAL_MINUTES)

    return count


def classify_gap(previous, current, duration):
    """データ間隔を市場休場・取得元欠損・判定不能に分類する。"""

    duration_seconds = duration.total_seconds()

    if duration_seconds <= 0 or duration_seconds % BAR_INTERVAL_SECONDS != 0:
        return "UNKNOWN", 0

    open_slots = count_open_slots(previous, current)

    if open_slots == 0:
        return "MARKET_CLOSED", 0

    return "SOURCE_GAP", open_slots


def is_valid_ohlc(open_price, high, low, close) -> bool:
    """OHLCの有限性と価格の大小関係を確認する。"""

    prices = (open_price, high, low, close)

    if not all(math.isfinite(float(price)) for price in prices):
        return False

    if high < low:
        return False
    if high < open_price or high < close:
        return False
    if low > open_price or low > close:
        return False

    return True


def fetch_price_rows(conn):
    """5通貨ペアの全履歴を時系列順に取得する。"""

    sql = """
        SELECT
            symbol,
            timestamp,
            open,
            high,
            low,
            close,
            LAG(timestamp) OVER (
                PARTITION BY symbol
                ORDER BY timestamp
            ) AS previous_timestamp
        FROM price_bars
        WHERE symbol = ANY(%s)
        ORDER BY symbol, timestamp
    """

    with conn.cursor() as cur:
        cur.execute(sql, (list(SYMBOLS),))
        return cur.fetchall()


def inspect_rows(rows):
    """全履歴を検査し、集計結果と欠損履歴候補を返す。"""

    results = {
        symbol: {
            "total": 0,
            "invalid": 0,
            "gaps": 0,
            "market_closed": 0,
            "source_gap": 0,
            "unknown": 0,
            "last_timestamp": None,
        }
        for symbol in SYMBOLS
    }
    gap_records = []

    for (
        symbol,
        timestamp,
        open_price,
        high,
        low,
        close,
        previous,
    ) in rows:
        result = results[symbol]
        result["total"] += 1
        result["last_timestamp"] = timestamp

        if not is_valid_ohlc(open_price, high, low, close):
            result["invalid"] += 1

        if previous is None:
            continue

        duration = timestamp - previous
        if duration <= timedelta(minutes=BAR_INTERVAL_MINUTES):
            continue

        result["gaps"] += 1
        classification, open_slots = classify_gap(
            previous,
            timestamp,
            duration,
        )

        result[classification.lower()] += 1

        if classification == "UNKNOWN":
            duration_minutes = duration.total_seconds() / 60
            missing_bars = 0
        else:
            duration_minutes = open_slots * BAR_INTERVAL_MINUTES
            missing_bars = open_slots

        gap_records.append(
            (
                symbol,
                previous,
                timestamp,
                duration_minutes,
                missing_bars,
                classification,
            )
        )

    return results, gap_records


def save_gap_history(conn, gaps: list) -> int:
    """欠損履歴を保存し、既存レコードは最終検出時刻と回数を更新する。"""

    if not gaps:
        return 0

    sql = """
        INSERT INTO data_gaps (
            symbol,
            previous_timestamp,
            next_timestamp,
            duration_minutes,
            missing_bars,
            classification
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (
            symbol,
            previous_timestamp,
            next_timestamp
        )
        DO UPDATE SET
            duration_minutes = EXCLUDED.duration_minutes,
            missing_bars = EXCLUDED.missing_bars,
            classification = EXCLUDED.classification,
            last_detected_at = NOW(),
            detection_count = data_gaps.detection_count + 1
    """

    with conn.cursor() as cur:
        cur.executemany(sql, gaps)
        return cur.rowcount


def print_report(results, gap_records, saved_count=None):
    """検査結果を表示する。"""

    print("\n========== PROJECT ORION ==========")
    print("       HISTORICAL DATA QUALITY CHECK")
    print("===================================")
    print(f"検査対象: {', '.join(SYMBOLS)}")
    print(f"欠損履歴候補: {len(gap_records)}件")

    if gap_records:
        print("\\n--- GAP DETAILS ---")
        for index, gap in enumerate(gap_records, start=1):
            (
                symbol,
                previous,
                next_timestamp,
                duration_minutes,
                missing_bars,
                classification,
            ) = gap
            print(
                f"{index:02d}. {symbol} | "
                f"{classification} | "
                f"{previous.isoformat()} -> {next_timestamp.isoformat()} | "
                f"間隔: {(next_timestamp - previous).total_seconds() / 60:.1f}分 | "
                f"市場時間内の欠損候補: {missing_bars}本"
            )

    for symbol in SYMBOLS:
        result = results[symbol]
        print(f"\n--- {symbol} ---")
        print(f"価格データ本数       : {result['total']}")
        print(f"最新データ時刻       : {result['last_timestamp']}")
        print(f"OHLC整合性エラー     : {result['invalid']}")
        print(f"5分超の時間間隔      : {result['gaps']}")
        print(f"MARKET_CLOSED        : {result['market_closed']}")
        print(f"SOURCE_GAP           : {result['source_gap']}")
        print(f"UNKNOWN              : {result['unknown']}")

        if result["total"] == 0:
            print("判定: データがありません")
        elif result["invalid"] > 0 or result["source_gap"] > 0 or result["unknown"] > 0:
            print("判定: 要確認項目があります")
        else:
            print("判定: 基本チェック合格")

    if saved_count is None:
        print("\nDBへの書き込み: なし（読み取り専用）")
    else:
        print(f"\n欠損履歴の登録・更新件数: {saved_count}")

    print("HISTORICAL DATA CHECK FINISHED")
    print("-----------------------------------")


def check_data(save_gaps=False):
    """全履歴を検査する。既定では読み取り専用で実行する。"""

    with get_connection() as conn:
        rows = fetch_price_rows(conn)
        results, gap_records = inspect_rows(rows)

        saved_count = None
        if save_gaps:
            saved_count = save_gap_history(conn, gap_records)

    print_report(results, gap_records, saved_count)


def main():
    parser = argparse.ArgumentParser(
        description="ORIONの全履歴FX価格データ品質チェック"
    )
    parser.add_argument(
        "--save-gaps",
        action="store_true",
        help="検出した欠損履歴をdata_gapsへ登録・更新する（既定は読み取り専用）",
    )
    args = parser.parse_args()

    check_data(save_gaps=args.save_gaps)


if __name__ == "__main__":
    main()
