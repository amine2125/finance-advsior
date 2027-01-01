"""Data refresh: joining new days, source failures, interruption. Offline: every source is replaced by a fake."""
import json
from datetime import date, datetime, timezone

import numpy as np
import pytest

pd = pytest.importorskip("pandas")

from tests import synthetic
from ulysse import config, positions
from ulysse.api.routes import handle
from ulysse.data import datapack, refresh
from ulysse.data.sources import boc_fred, wikipedia, yahoo_ext
from ulysse.store import LocalStore, set_store

TICKERS = ["AAA", "DDD", "BBB", "BBB2", "ETF1", "CRY"]


def _down(*_, **__):
    raise RuntimeError("source en panne")


@pytest.fixture
def base(tmp_path, monkeypatch):
    """A saved datapack ending on Friday 2022-09-09, with every source down unless a test replaces it."""
    d = synthetic.build(tmp_path / "datapack")
    macro = {s: {"date": ["2022-09-08"], "value": [1.0], "available_from": ["2022-09-09"]} for s in refresh.MACRO_CA + refresh.MACRO_US}
    (d / "macro.json").write_text(json.dumps(macro))
    monkeypatch.setattr(datapack, "DATAPACK_DIR", d)
    monkeypatch.setattr(refresh, "DATAPACK_DIR", d)
    for m in (datapack, refresh):
        monkeypatch.setattr(m, "LIVE_DIR", tmp_path / "live")
    monkeypatch.setattr(datapack, "_DP", None)
    for m, f in ((yahoo_ext, "fetch"), (boc_fred, "boc"), (boc_fred, "fred"), (wikipedia, "download_all")):
        monkeypatch.setattr(m, f, _down)
    monkeypatch.setattr("ulysse.data.build.etf_snapshots", _down)
    monkeypatch.setattr("ulysse.data.build.add_sec_filings", _down)
    set_store(LocalStore(tmp_path / "etat"))
    dp = datapack.get_datapack()
    assert str(dp.last_day) == "2022-09-09"
    yield dp
    set_store(None)


def _yahoo(dp, days, growth=1.01, restated=None, split=None, without=(), actions=()):
    """Yahoo's answer: the last saved day, then `days`, each `growth` higher. `restated`: Yahoo's new scale of adj_close per
    ticker; `split`: closes restated in new shares."""
    def fetch(tickers, start, end):
        rows = []
        for t in tickers:
            c0 = dp.asof().series(t, "close", "local")[-1] / (split or {}).get(t, 1)
            for k, d in enumerate([str(dp.last_day), *days]):
                if (t, d) not in without:
                    c = c0 * growth ** k
                    rows.append((pd.Timestamp(d), t, c, c, c, c, c * (restated or {}).get(t, 1), 1_000_000))
        return (pd.DataFrame(rows, columns=["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"]),
                pd.DataFrame([(pd.Timestamp(d), t, k, v) for d, t, k, v in actions], columns=["ex_date", "ticker", "action", "value"]))
    return fetch


def _serie(**values):
    return lambda sid, *_: pd.DataFrame({"date": pd.to_datetime(list(values)), "value": list(values.values())})


def _run(day):
    """A run on `day` at 10:00 UTC."""
    return refresh.run(datetime.fromisoformat(f"{day}T10:00:00+00:00"))


def test_a_day_is_saved_only_the_next_morning():
    at = lambda s: refresh.last_complete_day(datetime.fromisoformat(s))
    assert at("2026-12-30T18:00:00+00:00") == date(2026, 12, 29)       # New York open
    assert at("2026-12-30T21:30:00-05:00") == date(2026, 12, 29)       # evening: Yahoo still adds closes and dividends
    assert at("2026-12-31T10:00:00+00:00") == date(2026, 12, 30)       # the daily run


def test_new_days_chain_returns_without_touching_saved_history(base, monkeypatch):
    before = {n: np.load(base.path / f"{n}.npy") for n in ("adj_local", "close_local", "adj_cad")}
    past = base.asof("2021-06-15").series("BBB")
    # Yahoo restated AAA's whole adj_close by -10 % (dividend since); the bar of the 13th is still in progress
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12", "2022-09-13"], restated={"AAA": 0.9}))
    monkeypatch.setattr(boc_fred, "boc", _serie(**{"2022-09-12": 1.30}))
    assert _run("2022-09-13")["jusqu_au"] == "2022-09-12"
    dp = datapack.get_datapack()                                    # the running process switches by itself
    assert dp.tag != base.tag and str(dp.last_day) == "2022-09-12"
    for n, a in before.items():
        assert np.array_equal(np.load(dp.path / f"{n}.npy")[: len(a)], a), n
    for t in TICKERS:
        s = dp.asof().series(t, "adj", "local")
        assert s[-1] / s[-2] == pytest.approx(1.01), t
    assert dp.asof().series("BBB")[-1] == pytest.approx(dp.asof().series("BBB", currency="local")[-1] * 1.30)
    assert np.array_equal(dp.asof("2021-06-15").series("BBB"), past)
    assert str(dp.asof("2022-09-11").dates[-1]) == "2022-09-09"     # the past still sees nothing later


def test_second_run_finds_nothing_new(base, monkeypatch):
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12"]))
    _run("2022-09-13")
    first = datapack.current_dir()
    monkeypatch.setattr(yahoo_ext, "fetch", _down)                  # up to date: Yahoo is not even called
    r = _run("2022-09-13")
    assert r["ajouts"] == [] and "prix" not in r["erreurs"] and datapack.current_dir() == first


def test_missing_close_and_late_fx_are_filled_later(base, monkeypatch):
    """Yahoo publishes New York's last close hours late, and a source may come back the day after."""
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12"], without={("BBB", "2022-09-12")}))
    _run("2022-09-13")
    dp = datapack.get_datapack()
    s = dp.asof().series("BBB", "close", "local")
    assert s[-1] == s[-2] and not dp.asof().traded("BBB")[-1]
    f = refresh.fraicheur(dp)
    assert f["sources"][0]["jusqu_au"] == "2022-09-12" and f["cours_au_moins_au"] == "2022-09-09"
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12", "2022-09-13"]))
    monkeypatch.setattr(boc_fred, "boc", _serie(**{"2022-09-12": 1.30, "2022-09-13": 1.40}))
    _run("2022-09-14")
    v = datapack.get_datapack().asof()
    s = v.series("BBB", "close", "local")
    assert v.traded("BBB")[-3:].all() and s[-1] / s[-2] == pytest.approx(1.01) and s[-2] / s[-3] == pytest.approx(1.01)
    assert v.fx_usdcad()[-3:].tolist() == [1.25, 1.30, 1.40]
    assert np.allclose(v.series("BBB", "close", "CAD"), s * v.fx_usdcad())


def test_split_makes_no_false_jump_and_keeps_holdings_value(base, monkeypatch):
    rec = {"profil_id": "p", "lots": [{"id": "1", "ticker": "AAA", "quantite": 10.0, "date": "2022-09-01", "prix_cad": 100.0}],
           "mouvements": [], "appliques": []}
    positions._sauver(rec)
    volume, value = base.asof().volume("AAA")[-1], 10 * base.asof().series("AAA", "close")[-1]
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12"], growth=1.0, split={"AAA": 10}, restated={"AAA": 1.0},
                                                   actions=[("2022-09-12", "AAA", "split", 10.0)]))
    _run("2022-09-13")
    v = datapack.get_datapack().asof()
    close, adj = v.series("AAA", "close"), v.series("AAA")
    assert close[-1] == pytest.approx(close[-2]) and close[-1] == pytest.approx(base.asof().series("AAA", "close")[-1] / 10)
    assert np.array_equal(adj[:-1], base.asof().series("AAA")) and adj[-1] == pytest.approx(adj[-2])
    assert v.volume("AAA")[-2] == volume * 10
    assert next(x for x in v.dp.actions if x["action"] == "dividend")["value"] == pytest.approx(0.2)
    for _ in range(2):                                              # rescaled once, not at every read
        assert positions.record("p")["lots"][0]["quantite"] * close[-1] == pytest.approx(value)


def test_incoherent_ticker_keeps_its_last_price(base, monkeypatch):
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12"], split={"AAA": 10}))      # price ÷ 10, no split announced
    r = _run("2022-09-13")
    v = datapack.get_datapack().asof()
    assert "AAA" in r["erreurs"]["prix"] and not v.traded("AAA")[-1] and v.traded("DDD")[-1]
    assert v.series("AAA")[-1] == base.asof().series("AAA")[-1]


def test_macro_appends_only_later_observations(base, monkeypatch):
    # FRED answers with the whole series when nothing is newer
    monkeypatch.setattr(boc_fred, "fred", _serie(**{"1962-01-02": 9.0, "2022-09-08": 5.0, "2022-09-09": 2.0}))
    _run("2022-09-12")
    m = datapack.get_datapack().macro["DGS10"]
    assert m == {"date": ["2022-09-08", "2022-09-09"], "value": [1.0, 2.0], "available_from": ["2022-09-09", "2022-09-12"]}


def test_up_to_date_series_is_not_asked_again(base, monkeypatch):
    """The Bank of Canada answers HTTP 400 to a window that ends before it starts: it looked like a failed refresh."""
    r = refresh.run(datetime.fromisoformat("2022-09-09T10:00:00+00:00"), only=["macro_ca", "macro_us"])      # saved up to the 8th
    assert r["erreurs"] == {}


def test_sec_compositions_are_refreshed_apart_from_the_issuers(base, monkeypatch):
    def add(funds, universe, asked):
        funds["QQQ"] = [{"as_of": "2022-06-30", "available_from": "2022-08-30", "source": "SEC", "holdings": []}]
        return True
    monkeypatch.setattr("ulysse.data.build.add_sec_filings", add)
    assert refresh.run(datetime.fromisoformat("2022-09-13T10:00:00+00:00"), only=["fnb_sec"])["ajouts"] == ["fnb_sec"]
    dp = datapack.get_datapack()
    ends = {s["cle"]: s["jusqu_au"] for s in refresh.fraicheur(dp)["sources"]}
    assert ends["fnb_sec"] == "2022-06-30" and ends["fnb"] == str(dp.calendar[0])
    assert dp.asof("2022-08-29").etf_snapshot("QQQ") is None and dp.asof("2022-08-30").etf_snapshot("QQQ")


def test_all_sources_down_keeps_serving_and_says_so(base):
    r = _run("2022-09-13")
    assert r["ajouts"] == [] and set(r["erreurs"]) == set(refresh.SOURCES) - {"change"}      # no new day to convert: no call
    assert datapack.get_datapack() is base
    status, c = handle("GET", "/api/config")
    assert status == 200 and c["donnees_jusqu_au"] == "2022-09-09"
    assert c["fraicheur"]["sources"][0]["erreur"] == "source en panne"


def test_interrupted_save_leaves_the_last_version(base, monkeypatch):
    monkeypatch.setattr(yahoo_ext, "fetch", _yahoo(base, ["2022-09-12"]))
    save, calls = np.save, []

    def dies(path, a):
        calls.append(path)
        if len(calls) > 3:
            raise KeyboardInterrupt
        save(path, a)
    monkeypatch.setattr(np, "save", dies)
    with pytest.raises(KeyboardInterrupt):
        _run("2022-09-13")
    assert calls and datapack.current_dir() == base.path and datapack.get_datapack() is base


def test_signals_saved_before_a_refresh_are_recomputed(base, monkeypatch):
    from ulysse import vigie
    from ulysse.api import routes
    from ulysse.store import get_store
    get_store().put("signal_packs", "p@2022-09-12", {"titres": {"AAA": "ancien"}, "datapack": "dp-ancien"})

    def compute(as_of, profils, recherche=True):
        assert not recherche                    # a page view must not wait for the news sources
        get_store().put("signal_packs", f"{profils[0]}@{as_of}", {"titres": {"AAA": "nouveau"}})
    monkeypatch.setattr(vigie, "executer", compute)
    assert routes._pack("p", "2022-09-12") == {"AAA": "nouveau"}


def test_without_a_datapack_the_api_answers_503(base, monkeypatch, tmp_path):
    monkeypatch.setattr(datapack, "DATAPACK_DIR", tmp_path / "vide")
    status, r = handle("GET", "/api/marche")
    assert status == 503 and r["code"] == "donnees_absentes"


def test_today_is_the_current_date_unless_pinned(monkeypatch):
    assert config.default_asof() == "2026-11-14"                    # pinned by conftest
    monkeypatch.delenv("ULYSSE_ASOF")
    assert abs((date.fromisoformat(config.default_asof()) - datetime.now(timezone.utc).date()).days) <= 1
