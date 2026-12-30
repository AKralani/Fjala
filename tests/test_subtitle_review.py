import json

import pytest

from backend import jobs, store
from backend.schema import Settings, Mapping
from backend.files import Document
from backend.providers import Compatible
from backend.subtitle_review import verify_block


def settings():
    return Settings(provider="llama.cpp",url="http://127.0.0.1:8089/v1",model="Hy-MT3-7B",
                    verifier="Qwen3.5-9B", mode="Balanced")


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"test.db"))
    store.setup()


def test_verifier_layout(monkeypatch):
    src = "{\\an8}<i>-Hi!</i>\r\n-Bye!"
    rows = [(0,json.dumps({"primary":{"text":src,"language":"English"}}),"")]
    def answer(self,model,prompt,schema):
        assert model == "Qwen3.5-9B"
        assert schema["required"] == ["1.1","1.2"]
        return json.dumps({"1.1":"Tung!","1.2":"-Paçim!"})
    monkeypatch.setattr(Compatible,"generate",answer)
    out = verify_block(settings(),rows)
    assert out[0]["translation"] == "{\\an8}<i>-Tung!</i>\r\n-Paçim!"
    monkeypatch.setattr(Compatible,"generate",lambda *a:'{"1.1":"Hello"}')
    with pytest.raises(ValueError,match="wrong subtitle IDs"):
        verify_block(settings(),rows)


def test_grouped_calls_and_copy(monkeypatch):
    raw=b"1\r\n00:00:01,000 --> 00:00:02,000\r\nHello!\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nBye!\r\n"
    config=Mapping(primary=dict(language="English",field="text",key="id"),settings=settings())
    job=jobs.create([Document("mini.srt",raw)],raw,config)
    sent=[]
    def generate(self,model,prompt,schema):
        sent.append(model)
        if model=="Qwen3.5-9B":
            assert "Tung!" in prompt
            return json.dumps({"1.1":"Tung!","2.1":"Paçim!"})
        return "Tung!"
    monkeypatch.setattr(Compatible,"generate",generate)
    monkeypatch.setattr(jobs.workers,"submit",lambda f,j:f(j))
    jobs.control(job,"resume")
    assert sent == ["Hy-MT3-7B","Hy-MT3-7B","Qwen3.5-9B"]
    clone=jobs.verify_copy(job,settings())
    jobs.control(clone,"resume")
    assert sent[-2:]==["Qwen3.5-9B","Qwen3.5-9B"]
    with store.db() as c:
        assert c.execute("SELECT count(result) FROM entries").fetchone()[0]==4
