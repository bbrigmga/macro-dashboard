"""Tests for the rates and Bitcoin chart window."""

import pandas as pd

from data.rates_btc import RATES_BTC_START, load_rates_and_bitcoin, prepare_rates_btc
from visualization.charts import THEME, create_rates_btc_chart


def _sample_frames():
    dates = pd.bdate_range("2015-06-01", "2016-04-29")
    yield_df = pd.DataFrame({
        "Date": dates,
        "DGS2": [0.8 + (i % 20) * 0.01 for i in range(len(dates))],
    })
    funds_df = pd.DataFrame({
        "Date": pd.to_datetime(["2015-12-17", "2016-03-16"]),
        "DFEDTARU": [0.50, 0.75],
    })
    btc_dates = pd.date_range("2015-06-01", "2016-04-29", freq="D")
    btc_df = pd.DataFrame({
        "Date": btc_dates,
        "value": [400 + i * 0.2 for i in range(len(btc_dates))],
    })
    return yield_df, funds_df, btc_df


def test_prepare_rates_btc_starts_in_2016_and_holds_the_policy_rate():
    yield_df, funds_df, btc_df = _sample_frames()
    frame = prepare_rates_btc(yield_df, funds_df, btc_df)

    assert not frame.empty
    assert frame["Date"].min() >= pd.Timestamp(RATES_BTC_START)
    assert frame["Date"].min() < pd.Timestamp("2016-01-15")
    gaps = frame["Date"].sort_values().diff().dropna()
    assert (gaps == pd.Timedelta(days=7)).all()

    before_hike = frame.loc[frame["Date"] < pd.Timestamp("2016-03-16"), "fed_funds"]
    after_hike = frame.loc[frame["Date"] >= pd.Timestamp("2016-03-18"), "fed_funds"]
    assert (before_hike == 0.50).all()
    assert (after_hike == 0.75).all()
    assert (frame["btc"] > 0).all()


def test_load_rates_and_bitcoin_requests_history_from_2016():
    yield_df, funds_df, btc_df = _sample_frames()
    calls = []

    class FakeFred:
        def get_series(self, series_id, start_date=None, end_date=None, periods=None, frequency="M"):
            calls.append((series_id, start_date, frequency))
            if series_id == "DGS2":
                return yield_df.copy()
            if series_id == "DFEDTARU":
                return funds_df.copy()
            raise AssertionError(series_id)

    class FakeYahoo:
        def get_historical_prices(self, ticker, start_date=None, end_date=None, periods=None, frequency="1d"):
            calls.append((ticker, start_date, frequency))
            assert ticker == "BTC-USD"
            return btc_df.copy()

    result = load_rates_and_bitcoin(FakeFred(), FakeYahoo())

    assert ("DGS2", RATES_BTC_START, "D") in calls
    assert ("DFEDTARU", RATES_BTC_START, "D") in calls
    assert ("BTC-USD", RATES_BTC_START, "1d") in calls
    assert result["start"] == RATES_BTC_START
    assert result["data"]["Date"].min() >= pd.Timestamp(RATES_BTC_START)
    assert result["as_of"] == result["data"]["Date"].max().strftime("%Y-%m-%d")
    assert result["latest_fed_funds"] == 0.75


def test_chart_matches_the_two_panel_layout():
    dates = pd.date_range("2016-01-01", "2026-06-30", freq="W-FRI")
    frame = pd.DataFrame({
        "Date": dates,
        "us02y": [min(5.0, 1.0 + (i % 40) * 0.05) for i in range(len(dates))],
        "fed_funds": [min(5.5, 0.25 + (i // 30) * 0.25) for i in range(len(dates))],
        "btc": [500 * (1.01 ** (i / 4)) for i in range(len(dates))],
    })
    fig = create_rates_btc_chart({
        "data": frame,
        "start": RATES_BTC_START,
        "as_of": "2026-06-26",
        "latest_us02y": float(frame["us02y"].iloc[-1]),
        "latest_fed_funds": float(frame["fed_funds"].iloc[-1]),
        "latest_btc": float(frame["btc"].iloc[-1]),
    })

    assert len(fig.data) == 3
    assert [trace.name for trace in fig.data] == ["US02Y", "Interest Rates", "BTC"]
    assert fig.data[1].line.shape == "hv"
    assert fig.layout.yaxis.side == "right"
    assert fig.layout.yaxis.range == (0, 6)
    assert fig.layout.yaxis2.type == "log"
    assert fig.layout.yaxis2.side == "right"
    assert pd.Timestamp(fig.layout.xaxis.range[0]) == pd.Timestamp(RATES_BTC_START)
    assert fig.layout.paper_bgcolor == THEME["paper_bgcolor"]
    assert fig.layout.plot_bgcolor == THEME["background"]
    assert fig.data[0].line.color == THEME["line_colors"]["primary"]
    assert fig.data[1].line.color == THEME["line_colors"]["success"]
    assert fig.data[2].line.color == THEME["line_colors"]["warning"]

    marker_labels = [annotation.text for annotation in fig.layout.annotations]
    assert "31 Dec '18" in marker_labels
    assert "28 Nov '22" in marker_labels
    assert "US02Y" in marker_labels
    assert "Interest Rates" in marker_labels
    assert "BTC" in marker_labels
    assert sum(1 for shape in fig.layout.shapes if shape.line.dash == "dot") == 4
