"""Keep the saved datapack up to date: `python -m ulysse.data.refresh`, or by itself in the local server (start()).

Each run fetches only what was published after the last saved date, from the same sources as the build, and writes a NEW
version folder next to the previous one (config.LIVE_DIR). A version gets its final name only once it is complete and
checked, so an interrupted or failed run leaves the last saved data in place. Requests never trigger a download.

Joining rules:
- adj_close: chained by returns to the last saved value (Yahoo restates its whole history after each dividend);
- close: Yahoo's value as is; saved closes, volumes and dividends are only rescaled when a split occurred (unit change);
- everything else is appended; a saved observation is never replaced.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from ulysse.config import DATAPACK_DIR, LIVE_DIR
from ulysse.data.datapack import Datapack, current_dir

log = logging.getLogger("uvicorn.error")        # visible in the server's console
ARRAYS = ("calendar", "pv_days", "adj_local", "close_local", "adj_cad", "close_cad", "volume", "fx_usdcad", "pageviews",
          "traded", "fx_published")
DOCS = ("meta", "macro", "etf_holdings", "corporate_actions")
MACRO_CA = ("V39079", "BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD", "STATIC_TOTALCPICHANGE")
MACRO_US = ("DFF", "DGS2", "DGS10", "CPIAUCSL", "UNRATE")
CLOSE_TOLERANCE = 0.005      # same check as scripts/extend_kit.py: largest gap between saved and re-read closes
SEC_FUNDS = ("QQQ", "ESGV")  # no issuer download: quarterly reports to the SEC
ETF_EVERY_DAYS = 7           # a composition moves slowly and weighs ~100 KB: one snapshot a week
DAILY_UTC_H = 10             # 5-6 a.m. in Toronto; a day is saved from this time on the next day (see last_complete_day)
DAY = np.timedelta64(1, "D")
KEPT = 3                     # versions kept: a long request may still read the one before (a daily refresh writes two)
RETRY_S = 3600               # a source that failed is tried again sooner

_running = threading.Lock()


def last_complete_day(now: datetime) -> date:
    """Last day that can be saved for good: the UTC day before, from DAILY_UTC_H on. Waiting for the night matters: hours
    after the close, Yahoo still lacks some New York closes and some of the day's dividends (seen on 2026-12-30: XBB.TO's
    came more than 5 h later), and a saved return is never corrected."""
    return (now.astimezone(timezone.utc) - timedelta(hours=DAILY_UTC_H)).date() - timedelta(days=1)


# ------------------------------------------------------------------------------------------------ one function per source
# Each one receives the datapack `p` (dict of arrays and documents, its own copy) and the last complete day; it returns
# True when it added something, and raises when the source fails (its copy is then dropped).

def _prices(p: dict, end: date) -> bool:
    import pandas as pd
    from ulysse.data.build import ffill_within_life
    from ulysse.data.sources import yahoo_ext

    assets, cal = p["meta"]["assets"], p["calendar"]
    tickers = [a["ticker"] for a in assets]
    last = [int(np.flatnonzero(p["traded"][:, i])[-1]) for i in range(len(tickers))]
    if cal[min(last)] >= np.busday_offset(np.datetime64(end), 0, roll="backward"):
        return False
    bars, acts = yahoo_ext.fetch(tickers, str(cal[min(last)]), str(end))    # from the last saved day, needed to chain
    bars = bars[bars.date <= pd.Timestamp(end)]

    sessions = bars.loc[~bars.ticker.isin([a["ticker"] for a in assets if a["asset_class"] == "crypto"]), "date"]
    days = np.unique(sessions[sessions.dt.day_of_week < 5].to_numpy(dtype="datetime64[D]"))
    n, days = len(cal), days[days > cal[-1]]
    p["calendar"] = full = np.concatenate([cal, days])
    for name, empty in (("adj_local", np.nan), ("close_local", np.nan), ("volume", 0.0), ("traded", False)):
        p[name] = np.concatenate([p[name], np.full((len(days), len(tickers)), empty, dtype=p[name].dtype)])
    p["fx_usdcad"] = np.concatenate([p["fx_usdcad"], np.full(len(days), np.nan)])
    p["fx_published"] = np.concatenate([p["fx_published"], np.zeros(len(days), dtype=bool)])

    adj, close, volume, traded = p["adj_local"], p["close_local"], p["volume"], p["traded"]
    refused, added = [], False
    for i, t in enumerate(tickers):
        b, k = bars[bars.ticker == t].set_index("date"), last[i]
        anchor = pd.Timestamp(cal[k])
        new = b[b.index.isin(full[k + 1:])]
        a = acts[(acts.ticker == t) & (acts.ex_date > anchor) & (acts.ex_date <= new.index.max())]
        ratio = float(a.value[a.action == "split"].prod())
        if anchor not in b.index or abs(close[k, i] / (b.close[anchor] * ratio) - 1) > CLOSE_TOLERANCE:
            refused.append(t)                                               # keeps its last saved price
            continue
        if new.empty:
            continue
        if ratio != 1.0:
            close[: k + 1, i] /= ratio
            volume[: k + 1, i] *= ratio
            for x in p["corporate_actions"]:
                if x["ticker"] == t and x["action"] == "dividend":
                    x["value"] /= ratio
            p["meta"].setdefault("refresh_splits", []).append({"ticker": t, "ratio": ratio, "after": str(anchor.date())})
        rows = np.searchsorted(full, new.index.to_numpy(dtype="datetime64[D]"))
        adj[k + 1:, i] = close[k + 1:, i] = np.nan                          # days that were carried forward until now
        adj[rows, i] = adj[k, i] * (new.adj_close / b.adj_close[anchor])
        close[rows, i], volume[rows, i], traded[rows, i] = new.close, new.volume, True
        p["corporate_actions"] += [{"ex_date": str(r.ex_date.date()), "ticker": t, "action": r.action, "value": float(r.value),
                                    "source": "yahoo_refresh"} for r in a.itertuples()]
        added = True
    if refused and not added:
        raise RuntimeError(f"cours manquants ou incohérents : {', '.join(refused)}")
    p["adj_local"], p["close_local"] = ffill_within_life(adj), ffill_within_life(close)
    p["corporate_actions"].sort(key=lambda x: (x["ticker"], x["ex_date"]))
    p["meta"]["calendar"].update(end=str(full[-1]), n_days=len(full))
    _convert(p, n)
    p["refused"] = refused
    return added


def _convert(p: dict, start: int) -> None:
    """Carry the last published USD/CAD over the unpublished days from `start` on, then convert (same formula as the build)."""
    fx = p["fx_usdcad"]
    for k in range(start, len(fx)):
        if not p["fx_published"][k]:
            fx[k] = fx[k - 1]
    usd = np.array([a["currency"] == "USD" for a in p["meta"]["assets"]])
    for name in ("adj", "close"):
        local = p[f"{name}_local"]
        p[f"{name}_cad"] = np.where(usd[None, :], local * fx[:, None], local)


def _fx(p: dict, end: date) -> bool:
    from ulysse.data.sources import boc_fred
    cal, k = p["calendar"], int(np.flatnonzero(p["fx_published"])[-1])
    if cal[k] >= min(cal[-1], np.datetime64(end)):
        return False
    s = boc_fred.boc("FXUSDCAD", True, str(cal[k] + DAY), str(end))
    days = s.date.to_numpy(dtype="datetime64[D]")
    new = (days > cal[k]) & np.isin(days, cal)
    if not new.any():
        return False
    if not s.value[new].between(1.0, 2.0).all():
        raise RuntimeError("USD/CAD hors de l'intervalle plausible [1, 2]")
    rows = np.searchsorted(cal, days[new])
    p["fx_usdcad"][rows], p["fx_published"][rows] = s.value[new], True
    _convert(p, k + 1)
    return True


def _macro(p: dict, end: date, series: tuple[str, ...], read) -> bool:
    from ulysse.data.build import available_from
    added = False
    for sid in series:
        m = p["macro"][sid]
        last = date.fromisoformat(m["date"][-1])
        if last >= end:                         # nothing to ask: the Bank of Canada answers an empty window with an error
            continue
        s = read(sid, True, str(last + timedelta(days=1)), str(end))
        for r in s[(s.date.dt.date > last) & (s.date.dt.date <= end)].sort_values("date").itertuples():
            m["date"].append(r.date.strftime("%Y-%m-%d"))
            m["value"].append(float(r.value))
            m["available_from"].append(available_from(sid, r.date))
            added = True
    return added


def _macro_ca(p: dict, end: date) -> bool:
    from ulysse.data.sources import boc_fred
    return _macro(p, end, MACRO_CA, boc_fred.boc)


def _macro_us(p: dict, end: date) -> bool:
    from ulysse.data.sources import boc_fred
    return _macro(p, end, MACRO_US, boc_fred.fred)


def _views(p: dict, end: date) -> bool:
    """Only the days every article has: a missing day would read as a drop in attention."""
    from ulysse.data.sources import wikipedia
    start = p["pv_days"][-1] + DAY
    if start > np.datetime64(end):
        return False
    v = wikipedia.download_all(True, (str(start).replace("-", ""), end.strftime("%Y%m%d")))
    last = [v.loc[v.ticker == t, "date"].max() for t in wikipedia.mapping().ticker]
    if any(d != d for d in last):                                           # NaT: not published yet for one article
        return False
    days = np.arange(start, np.datetime64(min(last), "D") + DAY)
    wide = v.pivot(index="date", columns="ticker", values="views").reindex(
        index=days.astype("datetime64[ns]"), columns=[a["ticker"] for a in p["meta"]["assets"]])
    p["pv_days"] = np.concatenate([p["pv_days"], days])
    p["pageviews"] = np.concatenate([p["pageviews"], wide.to_numpy(dtype="float64")])
    return True


def _etf(p: dict, end: date) -> bool:
    from ulysse.data.build import etf_snapshots, tag_universe
    funds = p["etf_holdings"]["funds"]
    if date.fromisoformat(min(s[-1]["as_of"] for f, s in funds.items() if f not in SEC_FUNDS)) > end - timedelta(days=ETF_EVERY_DAYS):
        return False
    new = tag_universe(etf_snapshots(True, history=False), {a["ticker"] for a in p["meta"]["assets"]})
    added = False
    for fund, snaps in new["funds"].items():
        if snaps[-1]["as_of"] > funds[fund][-1]["as_of"]:
            funds[fund].append(snaps[-1])
            added = True
    p["etf_holdings"]["sector_map_as_of"] = new["sector_map_as_of"]
    return added


def _etf_sec(p: dict, end: date) -> bool:
    """Quarterly reports: three short lists are read each day, a report only when it is new."""
    from ulysse.data.build import add_sec_filings
    return add_sec_filings(p["etf_holdings"]["funds"], {a["ticker"] for a in p["meta"]["assets"]}, True)


SOURCES = {                 # key -> (name shown, function); prices first: the others follow its calendar
    "prix": ("Cours et dividendes (Yahoo Finance)", _prices),
    "change": ("Change USD/CAD (Banque du Canada)", _fx),
    "macro_ca": ("Taux et inflation, Canada (Banque du Canada)", _macro_ca),
    "macro_us": ("Taux, inflation et chômage, États-Unis (FRED)", _macro_us),
    "vues": ("Pages vues (Wikipédia)", _views),
    "fnb": ("Composition de SPY, XIU et XBB (SSGA, iShares)", _etf),
    "fnb_sec": ("Composition de QQQ et ESGV (rapports trimestriels à la SEC)", _etf_sec),
}


# ------------------------------------------------------------------------------------------------ one run

def run(now: datetime | None = None, only: list[str] | None = None) -> dict:
    """Refresh every source (or `only` some), save a new version if anything was added, return and save the status."""
    now = now or datetime.now(timezone.utc)
    end, base = last_complete_day(now), current_dir()
    before = p = _read(base)
    status = _status()
    added = []
    for key in only or SOURCES:
        attempt = copy.deepcopy(p)
        try:
            if SOURCES[key][1](attempt, end):
                added.append(key)
                p = attempt
            refused = attempt.pop("refused", None)
            status[key] = {"verifie_le": now.isoformat(timespec="seconds"),
                           "erreur": f"cours non mis à jour : {', '.join(refused)}" if refused else None}
        except Exception as e:  # noqa: BLE001 - one source down must not stop the others, nor the app
            log.warning("market data: %s failed: %s", key, e)
            status[key] = {**status.get(key, {}), "erreur": str(e)[:200] or type(e).__name__}
    if added:
        p["meta"]["refreshed_at"] = now.isoformat(timespec="microseconds")
        _check(p, before)
        _publish(p, now)
    _write_json(LIVE_DIR / "status.json", status)
    return {"jusqu_au": str(p["calendar"][-1]), "ajouts": added, "erreurs": {k: s["erreur"] for k, s in status.items() if s["erreur"]}}


def _read(path: Path) -> dict:
    return {n: np.load(path / f"{n}.npy") for n in ARRAYS} | {n: json.loads((path / f"{n}.json").read_text(encoding="utf-8")) for n in DOCS}


def _check(p: dict, before: dict) -> None:
    n, cal = len(before["calendar"]), p["calendar"]
    saved = before["traded"]
    ok = (np.array_equal(cal[:n], before["calendar"]) and (np.diff(cal).astype(int) > 0).all()
          and np.array_equal(p["adj_local"][:n][saved], before["adj_local"][saved])          # saved returns never change
          and all(len(p[a]) == len(cal) for a in ("adj_local", "close_local", "adj_cad", "close_cad", "volume", "traded", "fx_usdcad", "fx_published"))
          and len(p["pageviews"]) == len(p["pv_days"])
          and all((p[a][n - 1:] > 0).all() for a in ("adj_local", "close_local", "adj_cad", "close_cad", "fx_usdcad")))
    if not ok:
        raise RuntimeError("refreshed datapack failed its checks; the previous one is kept")


def _publish(p: dict, now: datetime) -> None:
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    for old in LIVE_DIR.glob("tmp-*"):                                      # left by a run that was killed
        if time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(prefix="tmp-", dir=LIVE_DIR))
    try:
        for n in ARRAYS:
            np.save(tmp / f"{n}.npy", p[n])
        for n in DOCS:
            (tmp / f"{n}.json").write_text(json.dumps(p[n]), encoding="utf-8")
        os.replace(tmp, LIVE_DIR / f"v-{now.astimezone(timezone.utc):%Y%m%dT%H%M%S%f}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for old in sorted(LIVE_DIR.glob("v-*"))[:-KEPT]:
        shutil.rmtree(old, ignore_errors=True)


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _status() -> dict:
    try:
        return json.loads((LIVE_DIR / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------ what the app says

def fraicheur(dp: Datapack) -> dict:
    """How fresh each source is: date of its last saved observation, last successful check, last error. For prices also
    the last day of the ticker furthest behind (its market was closed, or Yahoo has not published its close yet)."""
    status, macro = _status(), dp.macro
    published = np.flatnonzero(np.load(dp.path / "fx_published.npy"))

    def macro_end(series):
        return max((macro[s]["date"][-1] for s in series if s in macro), default=None)
    ends = {"prix": str(dp.last_day), "change": str(dp.calendar[published[-1]]) if len(published) else None,
            "macro_ca": macro_end(MACRO_CA), "macro_us": macro_end(MACRO_US), "vues": str(dp.pv_days[-1]),
            **{k: max((s[-1]["as_of"] for f, s in dp.etf["funds"].items() if s and (f in SEC_FUNDS) == sec), default=None)
               for k, sec in (("fnb", False), ("fnb_sec", True))}}
    traded = np.load(dp.path / "traded.npy")
    return {"en_cours": _running.locked(), "cours_au_moins_au": str(dp.calendar[len(traded) - 1 - traded[::-1].argmax(axis=0).max()]),
            "sources": [{"cle": k, "nom": nom, "jusqu_au": ends[k], "verifie_le": status.get(k, {}).get("verifie_le"),
                         "erreur": status.get(k, {}).get("erreur")} for k, (nom, _) in SOURCES.items()]}


def message_absence() -> str:
    """No datapack at all: what a request answers meanwhile."""
    if _running.locked():
        return "Première préparation des données de marché en cours (quelques minutes). L'app s'ouvrira toute seule."
    err = _status().get("construction", {}).get("erreur")
    return "Aucune donnée de marché enregistrée" + (f" : la préparation a échoué ({err}). Nouvel essai dans l'heure." if err else ". Lance `make data`.")


# ------------------------------------------------------------------------------------------------ by itself, in the server

def start() -> None:
    """Refresh now, then once a day, in the background. Off with ULYSSE_ACTUALISATION=0. With a pinned ULYSSE_ASOF the
    saved data are left alone (reproducible demo); a missing datapack is still built."""
    if os.environ.get("ULYSSE_ACTUALISATION", "1") != "0":
        threading.Thread(target=_loop, name="market-data", daemon=True).start()


def _loop() -> None:
    retry = None                    # sources to try again; None = all
    while True:
        errors = _once(retry)
        if os.environ.get("ULYSSE_ASOF") and not errors:
            return
        now = datetime.now(timezone.utc)
        daily = now.replace(hour=DAILY_UTC_H, minute=0, second=0)
        daily += timedelta(days=daily <= now)
        due = min(daily, now + timedelta(seconds=RETRY_S)) if errors else daily
        retry = errors if errors and due < daily else None
        while datetime.now(timezone.utc) < due:         # wall clock, so that a laptop's sleep does not postpone the run
            time.sleep(30)


def _once(only: list[str] | None) -> list[str]:
    """One background run; returns the sources that failed."""
    with _running:
        try:
            if not (current_dir() / "meta.json").exists():
                log.info("market data: no datapack yet, first build (a few minutes)")
                from ulysse.data.build import build
                build()
                only = None
            if os.environ.get("ULYSSE_ASOF"):
                return []
            errors = []
            for keys in [only] if only else [["prix", "change"], ["macro_ca", "macro_us", "vues", "fnb"], ["fnb_sec"]]:     # prices within seconds; the SEC's first time takes a minute
                r = run(only=keys)
                log.info("market data: up to %s, added %s, errors %s", r["jusqu_au"], r["ajouts"], r["erreurs"])
                errors += [k for k in keys if k in r["erreurs"]]
            return errors
        except Exception as e:  # noqa: BLE001 - the server keeps answering from the last saved data
            log.exception("market data: refresh failed, the last saved data stay in use")
            if not (DATAPACK_DIR / "meta.json").exists():
                _write_json(LIVE_DIR / "status.json", {"construction": {"erreur": str(e)[:200]}})
            return list(SOURCES)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
