"""Bedrock asked for but refused, unreachable or without credentials: the person gets the full analysis and is told."""
import json

import pytest

from ulysse import demo, orchestrator
from ulysse.api.routes import handle
from ulysse.llm import BedrockLLM, LLMError, MockLLM, _usage
from ulysse.store import LocalStore, set_store


@pytest.fixture()
def store(tmp_path):
    st = LocalStore(tmp_path / "state")
    set_store(st)
    demo.reset(st)
    return st


def _refus(code):
    anthropic, httpx = pytest.importorskip("anthropic"), pytest.importorskip("httpx")
    cls = {403: anthropic.PermissionDeniedError, 404: anthropic.NotFoundError, 429: anthropic.RateLimitError}[code]
    return cls("no access", response=httpx.Response(code, request=httpx.Request("POST", "https://bedrock")), body=None)


def _bedrock(erreur):
    """The real adapter; only the SDK client is replaced, by one that fails."""
    class Messages:
        def parse(self, **_):
            raise erreur
    llm = BedrockLLM()
    llm.__dict__["client"] = type("Client", (), {"messages": Messages()})()
    return llm


@pytest.mark.parametrize("erreur,raison", [
    (lambda: _refus(403), "accès refusé par Amazon Bedrock"),
    (lambda: _refus(404), "modèle introuvable ou non activé dans Amazon Bedrock"),
    (lambda: _refus(429), "trop de demandes à Amazon Bedrock"),
    (lambda: RuntimeError("Could not resolve AWS credentials from session"), "aucun identifiant AWS valide"),
    (lambda: ConnectionError("no route"), "Amazon Bedrock injoignable"),
])
def test_every_failure_has_a_plain_reason(erreur, raison):
    with pytest.raises(LLMError) as e:
        _bedrock(erreur()).planifier({}, [])
    assert e.value.raison == raison


def _run(store, llm):
    return orchestrator.executer(store, orchestrator.creer(store, "robert", {"type": "ordre", "ticker": "TSLA", "montant_cad": 160000}, "2026-11-14"), llm)


@pytest.mark.datapack
def test_refused_access_gives_the_same_analysis_and_says_so(store):
    d, sans_ia = _run(store, _bedrock(_refus(403))), _run(store, MockLLM())
    assert d["etat"] == "termine" and d["ia_indisponible"] == {"raison": "accès refusé par Amazon Bedrock", "partout": True}
    assert d["usage_llm"] == [] and d["redaction"]["redige_par"] == "gabarit"
    outils = lambda x: [a["outil"] for a in next(e for e in x["etapes"] if e["etape"] == "outils")["details"]["appels"]]
    assert d["signal"]["niveau"] == sans_ia["signal"]["niveau"] and outils(d) == outils(sans_ia)


@pytest.mark.datapack
def test_templates_alone_count_no_ai_call(store):
    d = _run(store, MockLLM())
    assert d["usage_llm"] == [] and d["ia_indisponible"] is None


@pytest.mark.datapack
def test_real_calls_are_counted_and_a_partial_failure_is_reported(store):
    class PlanSeulement(MockLLM):
        name = "bedrock"

        def planifier(self, *a):
            return super().planifier(*a)[0], _usage(model="claude")

        def rediger(self, *a):
            raise LLMError("x", "trop de demandes à Amazon Bedrock")
    d = _run(store, PlanSeulement())
    assert [u["modele"] for u in d["usage_llm"]] == ["claude"]
    assert d["ia_indisponible"] == {"raison": "trop de demandes à Amazon Bedrock", "partout": False}


@pytest.mark.datapack
def test_assistant_answers_and_says_so(store, monkeypatch):
    monkeypatch.setattr("ulysse.api.routes.get_llm", lambda *_: _bedrock(_refus(403)))
    status, r = handle("POST", "/api/profils/robert/assistant", {"as_of": "2026-11-14"}, {"message": "2 000 $ de NVIDIA"})
    assert status == 200 and r["phrases"] and r["redige_par"] == "code" and r["ia_indisponible"] == "accès refusé par Amazon Bedrock"
    monkeypatch.setenv("ULYSSE_LLM_LIMITE_JOUR_USD", "1")
    import time
    store.put("llm_cout", time.strftime("%Y-%m-%d"), 2.0)
    _, r = handle("POST", "/api/profils/robert/assistant", {"as_of": "2026-11-14"}, {"message": "2 000 $ de NVIDIA"})
    assert r["ia_indisponible"] == "plafond de dépense du jour atteint"
    json.dumps(r)
