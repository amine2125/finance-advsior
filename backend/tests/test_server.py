"""The local server keeps answering while a request waits for an outside service."""
import asyncio
import threading
import time

import pytest

httpx = pytest.importorskip("httpx")
pytest.importorskip("fastapi")

from ulysse import demo, nouvelles
from ulysse.api import server
from ulysse.store import LocalStore, get_store, set_store

pytestmark = pytest.mark.datapack


@pytest.fixture()
def lent(tmp_path, monkeypatch):
    """News sites that answer only when released."""
    st = LocalStore(tmp_path / "state")
    set_store(st)
    demo.reset(st)
    libere, demandes = threading.Event(), []

    def _json(url, *_):
        demandes.append(url)
        libere.wait(20)
        raise nouvelles.Indisponible("test")
    monkeypatch.setattr(nouvelles, "actif", lambda: True)
    monkeypatch.setattr(nouvelles, "_json", _json)
    yield libere, demandes
    libere.set()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test")


def test_slow_news_hold_nobody_up(lent):
    libere, demandes = lent

    async def scenario():
        async with _client() as c:
            news = asyncio.create_task(c.get("/api/marche/NVDA/nouvelles"))
            while not demandes:
                await asyncio.sleep(0.01)
            r = await asyncio.wait_for(c.get("/api/sante"), 5)
            w = await asyncio.wait_for(c.post("/api/profils/robert/surveillance", json={"ticker": "AAPL"}), 5)
            assert r.status_code == w.status_code == 200 and not news.done()
            libere.set()
            assert (await news).status_code == 200
    asyncio.run(scenario())


def test_demo_reset_does_not_wait_for_the_news(lent):
    _, demandes = lent

    async def scenario():
        async with _client() as c:
            r = await asyncio.wait_for(c.post("/api/demo/reinitialiser", json={}), 15)
            assert r.status_code == 200 and "robert" in r.json()["profils"]
    asyncio.run(scenario())
    limite = time.monotonic() + 5
    while not demandes and time.monotonic() < limite:
        time.sleep(0.01)
    assert demandes                                     # the news are still read, behind the answer


def test_requests_that_change_a_record_take_turns(lent, monkeypatch):
    en_cours, max_vu = 0, 0

    def handle(*_):
        nonlocal en_cours, max_vu
        en_cours += 1
        max_vu = max(max_vu, en_cours)
        time.sleep(0.02)
        en_cours -= 1
        return 200, {}
    monkeypatch.setattr(server, "handle", handle)

    async def scenario():
        async with _client() as c:
            await asyncio.gather(*[c.post("/api/ordres/decision", json={}) for _ in range(5)])
    asyncio.run(scenario())
    assert max_vu == 1


def test_a_page_asking_several_times_computes_once(lent):
    async def scenario():
        async with _client() as c:
            return await asyncio.gather(*[c.get("/api/marche", params={"profil": "robert", "as_of": "2026-11-14"}) for _ in range(4)])
    reps = asyncio.run(scenario())
    assert all(r.status_code == 200 and r.json()["actifs"][0]["signal"] for r in reps)
    assert len(get_store().get("vigie_executions", "historique", [])) == 1
