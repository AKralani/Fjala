"""Regression coverage for target selection, saved jobs and legacy data."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from lxml import etree
from pydantic import ValidationError

from backend import gtx, jobs
from backend.files import Document
from backend.languages import CODES
from backend.main import app
from backend.prompts import prompt
from backend.providers import Compatible
from backend.schema import Request, Settings, Source
from backend.store import context, db, dump
from backend.verification import checks


def request(language):
    return Request(settings=Settings(provider="llama.cpp", url="http://localhost:8089/v1",
                                     model="example", mode="Fast", target=language),
                   primary=Source(language="English", text="I saw her duck."))


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"test.db"))
    monkeypatch.setattr(jobs.workers,"submit",lambda run,job:run(job))
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("target",list(CODES))
def test_target_in_all_prompts(target):
    req = request(target)
    for stage in ("analyze","translate","verify"):
        message=prompt(req,req.primary.text,[],stage,"example","draft" if stage=="verify" else "")
        assert target in message
        if target!="Albanian":
            assert "Albanian" not in message and "ë and ç" not in message
    if target!="Albanian":
        assert all("Pashë" not in n["text"] for n in checks(req,"test",[]))


def test_invalid_target():
    with pytest.raises(ValidationError):
        request("unknown")


def test_legacy_memory_and_glossary(client):
    sq,fr=request("Albanian"),request("French")
    legacy=dump([sq.primary.model_dump(),[],"Standard",[]])
    with db() as c:
        c.execute("INSERT INTO memory VALUES (?,?,?)",(legacy,"E pashë.",sq.primary.text))
    assert context(sq)[0]==legacy and context(fr)[0]!=legacy
    assert client.post("/api/translate",json=sq.model_dump()).json()["memory"]
    assert client.get("/api/memory").json()[0]["language"]=="Albanian"
    client.post("/api/terms",json=dict(kind="Preferred",source="duck",target="canard",language="French")).raise_for_status()
    assert not context(sq)[1] and context(fr)[1][0]["target"]=="canard"
    assert len(client.get("/api/terms?language=French").json())==1


def test_gtx_cache_includes_target(client,monkeypatch):
    monkeypatch.setattr(gtx,"_next",0)
    monkeypatch.setattr(gtx.time,"sleep",lambda _:None)
    sent=[]
    def send(self,request,**kwargs):
        params=request.url.params
        sent.append(params["tl"])
        return httpx.Response(200,request=request,json=[[[params["tl"]+" text"]]])
    monkeypatch.setattr(httpx.Client,"send",send)
    for code in ("sq","fr","sq","fr"):
        assert gtx.translate_many([("en","Hi")],code)["en","Hi"]==code+" text"
        assert gtx.translate_window("en","Here.",target=code)==code+" text"
    assert sent==["sq","sq","fr","fr"]
    assert gtx.translate_many([("fr","Oui")],"fr")["fr","Oui"]=="Oui"


def test_french_export_and_retry(client,monkeypatch):
    config=request("French").settings
    monkeypatch.setattr(Compatible,"generate",lambda *_:"French: Bonjour")
    mapping=dict(settings=config.model_dump(),primary=dict(field="en",language="English"))
    job=client.post("/api/jobs",data={"mapping":json.dumps(mapping)},
                    files={"files":("text.csv",b"en\nHello\n")}).raise_for_status().json()
    assert client.get("/api/jobs").json()[0]["target"]=="French"
    out=client.get(f"/api/jobs/{job}/export")
    assert out.text.splitlines()==["en,fr","Hello,Bonjour"]
    assert "fr-text.csv" in out.headers["content-disposition"]
    assert client.post(f"/api/jobs/{job}/retry",json=request("Albanian").settings.model_dump()).status_code==400
    assert client.get("/api/jobs").json()[0]["state"]=="Finished"
    doc=Document("sample.xlf",b'<xliff version="2.0"><file><unit id="1"><segment><source>Hello</source></segment></unit></file></xliff>')
    assert etree.fromstring(doc.render("",{0:"Bonjour"},"fr")).get("trgLang")=="fr"
