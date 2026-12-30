import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.engine import translate
from backend.providers import Compatible, Ollama, endpoint, priority
from backend.schema import Request, Source, Settings
from backend.store import setup, db
from backend.verification import mask, restore, checks


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("FJALA_DB", str(tmp_path / "test.db"))
    setup()


@pytest.fixture
def req():
    return Request(primary=Source(language="English", text="The doctor is here."),
                   secondary=[Source(language="Italian", text="La dottoressa è qui."),
                              Source(language="Spanish", text="La doctora está aquí."),
                              Source(language="French", text="EXCLUDED", enabled=False)],
                   settings=Settings(provider="LM Studio", model="hy-mt3-7b", url="http://localhost:1234/v1",
                                     verifier="verifier"))


@pytest.mark.parametrize("mode,calls", [("Fast", 1), ("Balanced", 2), ("High quality", 3)])
def test_modes_and_gender(req, mode, calls, monkeypatch):
    sent = []

    def generate(self, model, prompt, structured):
        sent.append((model, prompt))
        assert "EXCLUDED" not in prompt
        assert prompt.index("La dottoressa") < prompt.index("La doctora")
        assert "Grammatical gender alone never proves" in prompt
        assert "mjekja" in prompt
        if structured:
            return json.dumps(dict(translation="Mjekja është këtu.", alternatives=["Këtu është mjekja."]))
        return "Mjekja është këtu."

    monkeypatch.setattr(Compatible, "generate", generate)
    req.settings.mode = mode
    out = translate(req)
    assert len(sent) == calls
    assert sent[-1][0] == ("verifier" if calls > 1 else "hy-mt3-7b")
    assert out["translation"] == "Mjekja është këtu."
    assert "ambiguities" in {n["type"] for n in out["review"]}


def test_primary_only_ambiguity_agreement(req):
    req.secondary = []
    req.primary.text = "You saw her duck near the bank."
    notes = checks(req, "Ajo është i lumtur.", [])
    assert any("duck" in n["text"] for n in notes)
    assert any("bank" in n["text"] for n in notes)
    assert any("ju" in n["text"] for n in notes)
    assert any(n["type"] == "grammar" for n in notes)
    assert not any(n["type"] == "grammar" for n in checks(req, "Ajo është e lumtur.", []))


def test_conflicting_sources(req, monkeypatch):
    req.primary.text = "He is the doctor. He has 2 dogs."
    req.secondary[0].text = "Lei è la dottoressa. Ha 3 cani."
    req.secondary[1].text = "Él es el doctor. Tiene 2 perros."
    req.settings.mode = "Fast"

    def fake(self, model, prompt, structured):
        assert "Only the primary determines meaning" in prompt
        assert "refers to a woman" not in prompt
        return "Ai është mjeku. Ka 2 qen."
    monkeypatch.setattr(Compatible, "generate", fake)
    out = translate(req)
    assert sum(n["type"] == "conflicts" for n in out["review"]) == 2
    assert "2" in out["translation"]


def test_markers_and_names():
    text = '<a href="x">Fjala</a> {name} %s\r\n  {{n}} &amp; ' + '$' + '{total}'
    draft, parts = mask(text, [dict(kind="Name", source="Fjala")])
    assert "Fjala" not in draft and restore(draft, parts) == text
    with pytest.raises(ValueError):
        restore(draft.replace("<x1/>", ""), parts)
    with pytest.raises(ValueError):
        restore(draft + "<script>", parts)


@pytest.mark.parametrize("url", ["https://example.org/v1", "http://localhost@remote.com", "http://127.0.0.1.evil/",
                                 "http://user@localhost:1234", "ftp://localhost", "http://192.168.0.1"])
def test_loopback_only(req, url):
    req.settings.url = url
    with pytest.raises(ValueError):
        endpoint(req.settings)


def test_providers(req, monkeypatch):
    s = req.settings
    s.provider = "Ollama"
    adapter = Ollama(s)
    def generate(path, body):
        assert path == "/api/chat" and body["options"]["num_ctx"] == 4096 and body["format"] == "json"
        return {"message": {"content": "{}"}}
    monkeypatch.setattr(adapter, "call", generate)
    assert adapter.generate("demo", "test", True) == "{}"
    monkeypatch.setattr(adapter, "call", lambda path: {"models": [{"name": "hy-mt3-7b"}]})
    assert adapter.discover() == ["hy-mt3-7b"]
    assert priority("Tencent/Hy-MT3-7B-Q4_K_M") < priority("generic")


def test_api_history_memory_and_regenerate(req, monkeypatch):
    calls = []
    def fake(self, model, prompt, structured):
        calls.append(prompt)
        return "Mjekja është këtu."
    monkeypatch.setattr(Compatible, "generate", fake)
    req.settings.mode = "Fast"
    data = req.model_dump()
    with TestClient(app) as client:
        r = client.post("/api/translate", json=data)
        assert r.status_code == 200, r.text
        assert client.get("/api/history").json()[0]["translation"] == r.json()["translation"]
        approved = {"request": data, "translation": "Këtu është mjekja."}
        assert client.post("/api/memory", json=approved).status_code == 200
        assert client.post("/api/translate", json=data).json()["memory"]
        assert len(calls) == 1
        assert not client.post("/api/translate", json=dict(data, regenerate=True)).json()["memory"]
        assert len(calls) == 2
        client.post("/api/terms", json=dict(kind="Preferred", source="doctor", target="mjekja"))
        assert not client.post("/api/translate", json=data).json()["memory"]
        assert len(calls) == 3
        assert client.post("/api/translate", json=data, headers={"origin":"http://example.org"}).status_code == 403
        assert client.post("/api/translate", json={}).status_code == 422
