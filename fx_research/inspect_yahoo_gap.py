import argparse

import pandas as pd
import yfinance as yf


SYMBOLS = {
    "AUD/JPY": "AUDJPY=X",
    "EUR/JPY": "EURJPY=X",
}

DEFAULT_START = "2026-12-04T22:00:00+00:00"
DEFAULT_END = "2026-12-04T22:30:00+00:00"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Inspect Yahoo Finance 5-minute bars for a specified UTC period."
    )
    parser.add_argument(
        "--start",
        default=DEFAULT_START,
        help="Start timestamp with timezone, e.g. 2026-12-04T22:00:00+00:00",
    )
    parser.add_argument(
        "--end",
        default=DEFAULT_END,
        help="End timestamp (exclusive), with timezone.",
    )
    args = parser.parse_args()

    start = pd.Timestamp(args.start)
    end = pd.Timestamp(args.end)
    if start.tzinfo is None or end.tzinfo is None:
        parser.error("--start and --end must include a timezone.")
    if start >= end:
        parser.error("--start must be earlier than --end.")

    return start.tz_convert("UTC"), end.tz_convert("UTC")


def main():
    start, end = parse_args()
    # yfinance period="5d" only returns recent bars and cannot inspect
    # a specified historical date. Request the full UTC calendar days instead.
    download_start = start.strftime("%Y-%m-%d")
    download_end = (end.normalize() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")

    print("=" * 70)
    print("ORION Yahoo Finance Gap Inspection")
    print("Interval: 5m")
    print(f"Target (UTC, end exclusive): {start} to {end}")
    print(f"Download dates: {download_start} to {download_end} (end exclusive)")
    print("=" * 70)

    for symbol, ticker in SYMBOLS.items():
        print(f"\n--- {symbol} ({ticker}) ---")

        try:
            data = yf.download(
                ticker,
                start=download_start,
                end=download_end,
                interval="5m",
                auto_adjust=False,
                progress=False,
                threads=False,
            )

            if data.empty:
                print("Yahoo Finance returned no data for the requested dates.")
                continue

            if getattr(data.columns, "nlevels", 1) > 1:
                data.columns = data.columns.get_level_values(0)

            data.index = pd.to_datetime(data.index, utc=True)
            target = data[(data.index >= start) & (data.index < end)]

            print(f"Downloaded rows: {len(data)}")
            print(f"Target rows: {len(target)}")

            if target.empty:
                print("No data found in the requested target period.")
                continue

            print("\nTarget period data:")
            print(target[["Open", "High", "Low", "Close"]].to_string())

            print("\nOHLC-all-equal bars:")
            flat = target[
                (target["Open"] == target["High"])
                & (target["High"] == target["Low"])
                & (target["Low"] == target["Close"])
            ]
            if flat.empty:
                print("None")
            else:
                print(flat[["Open", "High", "Low", "Close"]].to_string())

            print("\nTime gaps greater than 5 minutes:")
            intervals = target.index.to_series().diff()
            gaps = intervals[intervals > pd.Timedelta(minutes=5)]
            if gaps.empty:
                print("None within the returned target rows.")
            else:
                for timestamp, interval in gaps.items():
                    previous = target.index[target.index.get_loc(timestamp) - 1]
                    print(f"Previous: {previous}")
                    print(f"Next:     {timestamp}")
                    print(f"Interval: {interval}")

        except Exception as exc:
            print(f"ERROR: {type(exc).__name__}: {exc}")

    print("\nInspection completed.")


if __name__ == "__main__":
    main()
