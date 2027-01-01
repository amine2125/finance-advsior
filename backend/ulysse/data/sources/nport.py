"""Past and present ETF compositions from Form N-PORT, the holdings report every U.S. fund files with the SEC each quarter
(public domain, no key). Used where the issuer offers no automatable download (QQQ, ESGV) and for SPY's past.

A report dated D is public about two months later: a simulation may use it only after its FILING date, so the newest
composition is 2 to 5 months old. XML filings start in late 2019; before that, the composition stays unknown.

N-PORT gives neither ticker nor sector. Both come from public fund membership, matched by CUSIP and then by exact
company name: Select Sector SPDR (S&P 500), then Vanguard's U.S. sector funds (smaller companies), which report the same
way. A company found in none of them keeps no sector; it is never guessed."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pandas as pd

from ulysse.config import CACHE_DIR, SEC_USER_AGENT
from ulysse.data.sources import issuers
from ulysse.data.sources.http import MIN_INTERVAL_S, NotFound, fetch

OUT = CACHE_DIR / "etf" / "nport"
MIN_INTERVAL_S.update({"sec.gov": 0.2})             # the SEC allows 10 requests/s
SOURCE = "SEC Form N-PORT (rapport trimestriel du fonds)"
FUNDS = {"QQQ": "0001067839", "ESGV": "S000063075", "SPY": "0000884394"}     # ticker -> EDGAR registrant or series
SECTOR_FUNDS = {        # Vanguard U.S. sector fund (EDGAR series) -> GICS sector
    "S000004452": "Information Technology", "S000004443": "Communication Services", "S000004446": "Consumer Discretionary",
    "S000004447": "Consumer Staples", "S000004448": "Energy", "S000004449": "Financials", "S000004450": "Health Care",
    "S000004451": "Industrials", "S000004441": "Materials", "S000002924": "Real Estate", "S000004445": "Utilities",
}
TSX = {"82509L107": ("SHOP.TO", "Information Technology")}   # universe issuer listed on both markets: the U.S. fund holds its U.S. line
WEIGHT_RANGE = (0.95, 1.02)                         # equities of an equity fund, as a share of its net assets
NS = {"n": "http://www.sec.gov/edgar/nport"}
_SUFFIXES = re.compile(r"\b(INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|COS|PLC|LTD|LIMITED|LLC|LP|NV|SA|SE|AG|THE|GROUP|"
                       r"HOLDINGS?|CLASS [A-C]|CL [A-C])\b")


def filings(edgar_id: str, refresh: bool = False) -> list[dict]:
    """N-PORT filings of a fund, oldest first, each usable from the business day after it was filed."""
    url = (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={edgar_id}&type=NPORT-P&dateb=&owner=include"
           "&count=100&output=atom")
    feed = _get(url, f"liste_{edgar_id}.xml", refresh)
    out = []
    for e in feed.iter("{http://www.w3.org/2005/Atom}content"):
        v = {x.tag.split("}")[1]: (x.text or "").strip() for x in e}
        cik = re.search(r"/data/(\d+)/", v["filing-href"])[1]
        available = pd.Timestamp(v["filing-date"]) + pd.offsets.BDay(1)
        out.append({"id": v["accession-number"], "available_from": available.strftime("%Y-%m-%d"),
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{v['accession-number'].replace('-', '')}/primary_doc.xml"})
    if not out:
        raise RuntimeError(f"SEC: no N-PORT filing listed for {edgar_id}")
    return sorted(out, key=lambda f: (f["available_from"], f["id"]))


def holdings(filing: dict) -> tuple[str, pd.DataFrame]:
    """Report date and equity lines (cash, derivatives and securities lending collateral are left out)."""
    doc = _get(filing["url"], f"{filing['id']}.xml")        # a filing never changes: downloaded once
    rows = [(x.findtext("n:name", "", NS).strip(), x.findtext("n:cusip", "", NS).strip().upper(),
             float(x.findtext("n:pctVal", "0", NS)) / 100, x.findtext("n:invCountry", "", NS).strip())
            for x in doc.iterfind(".//n:invstOrSec", NS) if x.findtext("n:assetCat", "", NS) in ("EC", "EP")]
    return doc.findtext(".//n:repPdDate", "", NS), pd.DataFrame(rows, columns=["name", "cusip", "weight", "country"])


def reference(refresh: bool = False) -> dict[str, dict]:
    """{"cusip": {...}, "name": {...}} -> (ticker or None, GICS sector). The first source that knows a company wins."""
    by_cusip, by_name = dict(TSX), {}
    for r in issuers.ssga_sector_map(refresh).itertuples():
        by_cusip.setdefault(r.cusip, (r.holding_ticker, r.sector))
        by_name.setdefault(_key(r.name), (r.holding_ticker, r.sector))
    lists = {s: filings(s, refresh) for s in SECTOR_FUNDS}
    for pick in (-1, 0):                                    # today's members, then those of late 2019 (since delisted)
        for series, sector in SECTOR_FUNDS.items():
            try:
                _, h = holdings(lists[series][pick])
            except NotFound:
                continue
            for r in h.itertuples():
                if _is_cusip(r.cusip):
                    by_cusip.setdefault(r.cusip, (None, sector))
                by_name.setdefault(_key(r.name), (None, sector))
    return {"cusip": by_cusip, "name": by_name}


def snapshots(fund: str, universe: set[str], ref: dict[str, dict], refresh: bool = False, after: str = "", before: str = "9999") -> list[dict]:
    """Compositions published after `after` and before `before` (available_from, both excluded), in publication order.
    Universe securities are kept one by one; the others are summed by sector and country, which is all the app reads."""
    from ulysse.data.build import _snapshot, tag_universe
    out = []
    for f in filings(FUNDS[fund], refresh):
        if not after < f["available_from"] < before:
            continue
        try:
            as_of, h = holdings(f)
        except NotFound:                                    # the very first filings have no XML document
            continue
        total = float(h.weight.sum())
        if not WEIGHT_RANGE[0] <= total <= WEIGHT_RANGE[1]:
            raise RuntimeError(f"N-PORT {fund} {as_of}: equities sum to {total:.1%}")
        lines = []
        for r in h.itertuples():
            ticker, sector = ref["cusip"].get(r.cusip) or ref["name"].get(_key(r.name)) or (None, "Non classé")
            lines.append({"ticker": ticker, "name": r.name, "weight": r.weight, "sector": sector, "country": r.country or "?", "currency": "USD"})
        tag_universe({"funds": {fund: [{"holdings": lines}]}}, universe)
        out.append({**_snapshot(as_of, _compact(lines), SOURCE), "available_from": f["available_from"], "n_titres": len(lines)})
    return out


def _compact(lines: list[dict]) -> list[dict]:
    kept: dict[tuple, dict] = {}
    for x in lines:
        t = x["universe_ticker"]
        k = (t, x["sector"], x["country"])
        if k in kept:
            kept[k]["weight"] += x["weight"]
        else:
            kept[k] = {**x, "ticker": x["ticker"] if t else None, "name": x["name"] if t else f"Autres titres — {x['sector']} ({x['country']})"}
    return [{**x, "weight": round(x["weight"], 8)} for x in kept.values()]


def _is_cusip(c: str) -> bool:
    return len(c) == 9 and c != "000000000"                 # foreign issuers are filed with "N/A" or zeros


def _key(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", _SUFFIXES.sub("", re.sub(r"[.,/]", "", name.upper())))


def _get(url: str, name: str, refresh: bool = False) -> ET.Element:
    path = fetch(url, OUT / name, refresh=refresh, headers={"User-Agent": SEC_USER_AGENT})
    try:
        return ET.fromstring(path.read_bytes())
    except ET.ParseError as e:
        path.unlink(missing_ok=True)                        # an error page must not stay in the cache
        raise RuntimeError(f"SEC: unreadable answer for {url}") from e
