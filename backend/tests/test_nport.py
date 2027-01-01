"""ETF compositions from the SEC's N-PORT reports: dates, sectors, grouping. Offline: EDGAR is replaced by small documents."""
import pytest

pd = pytest.importorskip("pandas")

from ulysse.data import build
from ulysse.data.sources import issuers, nport

UNIVERSE = {"AAPL", "GOOGL", "SHOP.TO"}


def _line(name, cusip, pct, country="US", cat="EC"):
    return (f"<invstOrSec><name>{name}</name><cusip>{cusip}</cusip><pctVal>{pct}</pctVal><assetCat>{cat}</assetCat>"
            f"<invCountry>{country}</invCountry></invstOrSec>")


def _report(day, *lines):
    return f'<edgarSubmission xmlns="http://www.sec.gov/edgar/nport"><repPdDate>{day}</repPdDate>{"".join(lines)}</edgarSubmission>'


QQQ = (_line("Apple Inc.", "037833100", 40), _line("Alphabet Inc.", "02079K305", 10), _line("Alphabet Inc.", "02079K107", 10),
       _line("Shopify Inc.", "82509L107", 5, "CA"), _line("Small Software Co", "111111111", 15), _line("Other Software Inc", "222222222", 10),
       _line("Foreign Bank PLC", "N/A", 5, "GB"), _line("Unknown SA", "000000000", 4, "FR"), _line("Money Market", "333333333", 3, cat="STIV"))


@pytest.fixture
def edgar(monkeypatch, tmp_path):
    """Filing lists and documents by URL; `filed` can be extended by a test. Counts the documents downloaded."""
    filed = {"1067839": {"2021-05-27": _report("2021-03-31", *QQQ), "2021-08-27": _report("2021-06-30", *QQQ)},
             "884394": {"2019-08-29": None, "2021-05-28": _report("2021-03-31", _line("Apple Inc.", "037833100", 99)),
                        "2021-08-27": _report("2021-06-30", _line("Apple Inc.", "037833100", 98))},
             "ESGV": {"2021-07-30": _report("2021-05-31", _line("Apple Inc.", "037833100", 99))},
             "S000004452": {"2021-07-30": _report("2021-05-31", _line("Small Software Co", "111111111", 50)),
                            "2020-01-29": _report("2019-11-30", _line("Other Software Inc", "222222222", 50))},
             "S000004449": {"2021-07-30": _report("2021-05-31", _line("Foreign Bank PLC", "G12345678", 50))}}
    calls = []

    def fetch(url, dest, refresh=False, headers=None):
        assert "@" in headers["User-Agent"]                         # the SEC wants a contact
        calls.append(url)
        out = tmp_path / dest.name
        if "browse-edgar" in url:
            edgar_id = url.split("CIK=")[1].split("&")[0]
            key = {"S000063075": "ESGV"}.get(edgar_id, edgar_id.lstrip("0"))
            entries = "".join(
                f"<entry><content><accession-number>{key}-{d}</accession-number><filing-date>{d}</filing-date>"
                f"<filing-href>https://www.sec.gov/Archives/edgar/data/1/{key}-{d}-index.htm</filing-href></content></entry>"
                for d in sorted(filed.get(key, {"2021-07-30": _report("2021-05-31")}), reverse=True))
            out.write_text(f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>')
            return out
        docs = {f"{k}-{d}".replace("-", ""): doc for k, by_day in filed.items() for d, doc in by_day.items()}
        doc = docs.get(url.split("/")[-2], _report("2021-05-31", _line("Nobody", "999999999", 1)))
        if doc is None:
            raise nport.NotFound(url)
        out.write_text(doc)
        return out
    monkeypatch.setattr(nport, "fetch", fetch)
    monkeypatch.setattr(issuers, "ssga_sector_map", lambda refresh=False: pd.DataFrame(
        [("AAPL", "037833100", "APPLE INC", "Information Technology"), ("GOOGL", "02079K305", "ALPHABET INC CL A", "Communication Services"),
         ("GOOG", "02079K107", "ALPHABET INC CL C", "Communication Services")], columns=["holding_ticker", "cusip", "name", "sector"]))
    return filed, calls


def test_report_is_usable_only_after_its_filing(edgar):
    funds = {}
    assert build.add_sec_filings(funds, UNIVERSE, False)
    assert [(s["as_of"], s["available_from"]) for s in funds["QQQ"]] == [("2021-03-31", "2021-05-28"), ("2021-06-30", "2021-08-30")]
    assert [s["as_of"] for s in funds["SPY"]] == ["2021-03-31", "2021-06-30"]       # the 2019 filing has no readable document


def test_sectors_come_from_fund_membership_and_are_never_guessed(edgar):
    s = nport.snapshots("QQQ", UNIVERSE, nport.reference())[0]
    w = {(h["universe_ticker"], h["sector"], h["country"]): h["weight"] for h in s["holdings"]}
    assert w == pytest.approx({
        ("AAPL", "Information Technology", "US"): .40, ("GOOGL", "Communication Services", "US"): .20,     # both share classes
        ("SHOP.TO", "Information Technology", "CA"): .05,                       # its U.S. line
        (None, "Information Technology", "US"): .25,                            # grouped; one left the sector fund since 2019
        (None, "Financials", "GB"): .05,                                        # no CUSIP: matched by name
        (None, "Non classé", "FR"): .04})
    assert s["weight_sum"] == pytest.approx(.99) and s["n_titres"] == 8         # the money-market line is not an equity


def test_issuer_composition_keeps_priority_and_only_new_reports_are_read(edgar):
    filed, calls = edgar
    daily = {"as_of": "2021-08-20", "available_from": "2021-08-23", "source": "SSGA daily holdings", "holdings": []}
    funds = {"SPY": [daily]}
    build.add_sec_filings(funds, UNIVERSE, False)
    assert [s["as_of"] for s in funds["SPY"]] == ["2021-03-31", "2021-08-20"]   # the report filed later describes an older day
    calls.clear()
    assert not build.add_sec_filings(funds, UNIVERSE, True)
    assert len(calls) == len(nport.FUNDS) and all("browse-edgar" in u for u in calls)
    filed["1067839"]["2021-11-23"] = _report("2021-09-30", *QQQ)
    assert build.add_sec_filings(funds, UNIVERSE, True) and [s["as_of"] for s in funds["QQQ"]][-1] == "2021-09-30"


def test_implausible_report_is_refused(edgar):
    filed, _ = edgar
    filed["1067839"]["2021-05-27"] = _report("2021-03-31", _line("Apple Inc.", "037833100", 40))
    with pytest.raises(RuntimeError, match="40.0%"):
        nport.snapshots("QQQ", UNIVERSE, nport.reference())
