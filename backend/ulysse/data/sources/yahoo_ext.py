"""Backward extension of prices (decision D-006): same source and library as the kit
(Yahoo Finance via yfinance), downloaded 2016-01-01 -> 2022-03-31 so that the overlap with the
kit (2021-11-12 -> 2022-03-31) can be checked before splicing."""
from __future__ import annotations

import warnings
from datetime import date, timedelta

import pandas as pd

from ulysse.config import CACHE_DIR, EXT_OVERLAP_END, EXT_START

OUT = CACHE_DIR / "yahoo"


def fetch(tickers: list[str], start: str, end: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily bars and corporate actions, `end` included. Yahoo sometimes leaves a ticker out of a bulk reply: those are
    asked again one at a time. A ticker still absent from the result is the caller's decision."""
    import yfinance as yf  # data extra only

    warnings.filterwarnings("ignore", module="yfinance")      # pandas deprecations, dozens of lines per download
    end_excl = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    prices, actions = {}, []
    for attempt in range(3):
        missing = [t for t in tickers if t not in prices]
        if not missing:
            break
        raw = yf.download(missing, start=start, end=end_excl, auto_adjust=False, actions=True,
                          group_by="ticker", progress=False, threads=attempt == 0)
        for t in missing:
            if raw is None or t not in raw.columns.get_level_values(0):
                continue
            d = raw[t].dropna(subset=["Close", "Adj Close"]).reset_index()
            if d.empty:
                continue
            d["Date"] = pd.to_datetime(d["Date"]).dt.tz_localize(None).dt.normalize()
            prices[t] = pd.DataFrame({
                "date": d["Date"], "ticker": t, "open": d["Open"], "high": d["High"], "low": d["Low"],
                "close": d["Close"], "adj_close": d["Adj Close"], "volume": d["Volume"].fillna(0).astype("int64"),
            })
            for col, kind in (("Dividends", "dividend"), ("Stock Splits", "split")):
                if col in d:
                    for _, r in d.loc[d[col] > 0, ["Date", col]].iterrows():
                        actions.append({"ex_date": r["Date"], "ticker": t, "action": kind, "value": r[col]})
    if not prices:
        raise RuntimeError(f"Yahoo Finance returned no price for {start}..{end}")
    p = pd.concat(prices.values(), ignore_index=True).sort_values(["ticker", "date"])
    return p, pd.DataFrame(actions, columns=["ex_date", "ticker", "action", "value"])


def download(tickers: list[str], refresh: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    OUT.mkdir(parents=True, exist_ok=True)
    pf, af = OUT / "ext_prices.csv", OUT / "ext_actions.csv"
    if pf.exists() and af.exists() and not refresh:
        return pd.read_csv(pf, parse_dates=["date"]), pd.read_csv(af, parse_dates=["ex_date"])
    p, a = fetch(tickers, EXT_START, EXT_OVERLAP_END)
    missing = set(tickers) - set(p.ticker)
    if missing:         # never cache an incomplete answer: every later build would fail on it
        raise RuntimeError(f"Yahoo Finance returned no price for {', '.join(sorted(missing))}")
    p.to_csv(pf, index=False)
    a.to_csv(af, index=False)
    (OUT / "RETRIEVED.txt").write_text(f"retrieved {date.today().isoformat()} via yfinance; window {EXT_START}..{EXT_OVERLAP_END}\n")
    return p, a
