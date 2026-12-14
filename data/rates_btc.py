"""Weekly 2-year yield, Fed funds target, and Bitcoin series from January 2016."""

import logging

import pandas as pd

logger = logging.getLogger(__name__)

# Matches the left edge of the reference chart: the first year label is 2016.
RATES_BTC_START = "2016-01-01"
YIELD_SERIES = "DGS2"
FUNDS_SERIES = "DFEDTARU"
FUNDS_FALLBACK_SERIES = "FEDFUNDS"
BTC_TICKER = "BTC-USD"

# Vertical markers drawn on the reference chart.
EVENT_MARKERS = (
    (pd.Timestamp("2018-12-31"), "31 Dec '18"),
    (pd.Timestamp("2022-11-28"), "28 Nov '22"),
)


def _series_from_frame(df: pd.DataFrame, value_col: str | None = None) -> pd.Series:
    """Return a tz-naive daily series indexed by date."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")

    frame = df.copy()
    if "Date" not in frame.columns:
        frame = frame.reset_index()
        first = frame.columns[0]
        if first != "Date":
            frame = frame.rename(columns={first: "Date"})

    if value_col is None or value_col not in frame.columns:
        candidates = [column for column in frame.columns if column != "Date"]
        if not candidates:
            return pd.Series(dtype="float64")
        value_col = candidates[0]

    frame["Date"] = pd.to_datetime(frame["Date"], utc=True).dt.tz_localize(None).dt.normalize()
    frame[value_col] = pd.to_numeric(frame[value_col], errors="coerce")
    frame = frame.dropna(subset=["Date", value_col]).sort_values("Date")
    frame = frame.drop_duplicates(subset="Date", keep="last")
    series = frame.set_index("Date")[value_col]
    series.index = pd.DatetimeIndex(series.index)
    return series


def _weekly_last(series: pd.Series) -> pd.Series:
    if series.empty:
        return series
    return series.resample("W-FRI").last().dropna()


def prepare_rates_btc(
    yield_df: pd.DataFrame,
    funds_df: pd.DataFrame,
    btc_df: pd.DataFrame,
    start: str = RATES_BTC_START,
) -> pd.DataFrame:
    """
    Align the three series on Friday week-ends from `start` through the latest print.

    The policy rate is forward-filled because it holds between FOMC decisions.
    Rows need a yield, a rate, and a positive Bitcoin price.
    """
    start_ts = pd.Timestamp(start)
    us02y = _weekly_last(_series_from_frame(yield_df, YIELD_SERIES))

    funds_daily = _series_from_frame(funds_df)
    if not funds_daily.empty:
        funds_daily = funds_daily.resample("D").last().ffill()
    fed_funds = _weekly_last(funds_daily)

    btc = _weekly_last(_series_from_frame(btc_df, "value"))

    frame = pd.concat(
        [
            us02y.rename("us02y"),
            fed_funds.rename("fed_funds"),
            btc.rename("btc"),
        ],
        axis=1,
    )
    frame = frame.loc[frame.index >= start_ts]
    frame["fed_funds"] = frame["fed_funds"].ffill()
    frame = frame.dropna(subset=["us02y", "fed_funds", "btc"])
    frame = frame.loc[frame["btc"] > 0]
    frame = frame.reset_index()
    if "Date" not in frame.columns:
        frame = frame.rename(columns={frame.columns[0]: "Date"})
    return frame[["Date", "us02y", "fed_funds", "btc"]]


def load_rates_and_bitcoin(fred_client, yahoo_client, start: str = RATES_BTC_START) -> dict:
    """Fetch live series and return the weekly frame plus the latest prints."""
    yield_df = fred_client.get_series(YIELD_SERIES, start_date=start, frequency="D")
    try:
        funds_df = fred_client.get_series(FUNDS_SERIES, start_date=start, frequency="D")
    except Exception:
        logger.warning(
            "Fed funds target upper limit (%s) unavailable; using effective funds rate",
            FUNDS_SERIES,
            exc_info=True,
        )
        funds_df = fred_client.get_series(FUNDS_FALLBACK_SERIES, start_date=start, frequency="M")

    btc_df = yahoo_client.get_historical_prices(BTC_TICKER, start_date=start, frequency="1d")
    frame = prepare_rates_btc(yield_df, funds_df, btc_df, start=start)
    if frame.empty:
        raise ValueError(f"No rates and Bitcoin data from {start}")

    as_of = pd.Timestamp(frame["Date"].iloc[-1])
    return {
        "data": frame,
        "start": start,
        "as_of": as_of.strftime("%Y-%m-%d"),
        "latest_us02y": float(frame["us02y"].iloc[-1]),
        "latest_fed_funds": float(frame["fed_funds"].iloc[-1]),
        "latest_btc": float(frame["btc"].iloc[-1]),
    }
