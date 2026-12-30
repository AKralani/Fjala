import json
import pytest
from fastapi.testclient import TestClient

from backend import gtx, jobs, sentence
from backend.files import Document
from backend.main import app
from backend.providers import Compatible
from backend.subtitles import times


def srt(texts):
    return "\r\n\r\n".join(
        f"{i}\r\n00:00:0{i},000 --> 00:00:0{i},940\r\n{text}"
        for i,text in enumerate(texts,1)).encode()


SOURCE=srt(["Hello.","We waited","for the train.","Goodbye."])
WINDOW="Hello.\nWe waited for the train.\nGoodbye."
TRANSLATIONS={"Hello.":"Tung.","We waited":"Ne pritëm","for the train.":"për trenin.",
              "Goodbye.":"Mirupafshim."}


@pytest.fixture
def session(tmp_path,monkeypatch):
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"test.db"))
    monkeypatch.setattr(jobs.workers,"submit",lambda fn,job:fn(job))
    sent=[]
    def google(client,lang,text,target):
        sent.append(text)
        if text==WINDOW:
            return "A.\nPritëm për trenin.\nB."
        return TRANSLATIONS[text]
    def local(self,model,prompt,schema):
        if "ENTIRE ID" in prompt:
            assert "Pritëm" in prompt and "Ne pritëm" in prompt
            return '{"2":"2!"}'
        return '{"1":"1"}'
    monkeypatch.setattr(gtx,"_fetch",google)
    monkeypatch.setattr(Compatible,"generate",local)
    with TestClient(app) as client:
        yield client,sent


def start(client,contextual=False):
    mapping=dict(primary=dict(field="text",language="English",key="id"),contextual=contextual,
                 settings=dict(mode="Google GTX",model="Gemma",provider="llama.cpp",
                               url="http://127.0.0.1:8089/v1",review_group_size=1))
    return client.post("/api/jobs",data={"mapping":json.dumps(mapping)},
                       files={"files":("test.srt",SOURCE)}).raise_for_status().json()


def test_context_across_batches_and_round_trip(session):
    client,sent=session
    job=start(client,True)
    assert sent==[*TRANSLATIONS,WINDOW]
    rows=client.get(f"/api/jobs/{job}/entries").json()
    a,b=[e["result"] for e in rows[1:3]]
    assert [a["translation"],b["translation"]]==["Pritëm","për trenin."]
    assert a["flagged"] and b["flagged"] and a["selected"]==b["selected"]==1
    assert a["candidates"][0]["translation"]=="Ne pritëm"
    assert a["contextGroup"]["cues"]==["2","3"]
    assert "contextGroup" not in rows[0]["result"]
    out=Document("test.srt",client.get(f"/api/jobs/{job}/export").content)
    assert times(out)==times(Document("test.srt",SOURCE))
    assert [r["text"] for r in out.rows]==["Tung.","Pritëm","për trenin.","Mirupafshim."]
    assert gtx.translate_window("en","We waited for the train.","Hello.","Goodbye.")=="Pritëm për trenin."
    assert sent.count(WINDOW)==1


def test_copy_keeps_manual_wording_and_original(session):
    client,sent=session
    job=start(client)
    assert sent==list(TRANSLATIONS)
    path=f"/api/jobs/{job}"
    client.post(path+"/entries/edit",json=[dict(index=1,expected="Ne pritëm",text="Pritëm pak")]).raise_for_status()
    original=client.get(path+"/entries").json()
    copy=client.post(path+"/contextual").raise_for_status().json()
    assert client.get(path+"/entries").json()==original
    rows=client.get(f"/api/jobs/{copy}/entries").json()
    assert rows[1]["result"]["translation"]=="Pritëm pak"
    assert rows[2]["result"]["contextGroup"]["manual"]
    assert client.post(f"/api/jobs/{copy}/contextual").status_code==400
    assert sent==[*TRANSLATIONS,WINDOW]


def test_context_pause_resume_and_bad_window(session,monkeypatch):
    client,sent=session
    job=start(client)
    def stop(*args):
        raise gtx.Unavailable("Test cooldown")
    monkeypatch.setattr(gtx,"_fetch",stop)
    copy=client.post(f"/api/jobs/{job}/contextual").json()
    status=client.get("/api/jobs").json()[0]
    assert status["state"]=="Paused" and status["sentenceError"]=="Test cooldown"
    assert status["pendingSentences"]==1 and status["done"]==4
    monkeypatch.setattr(gtx,"_fetch",lambda *a:"Lost boundaries")
    client.post(f"/api/jobs/{copy}/resume").raise_for_status()
    status=client.get("/api/jobs").json()[0]
    assert status["state"]=="Finished" and not status["pendingSentences"]
    assert client.get(f"/api/jobs/{copy}/entries").json()==client.get(f"/api/jobs/{job}/entries").json()


def test_sentence_safety_and_layout():
    def plan(raw):
        return list(sentence.plan(Document("test.srt",raw)))
    assert plan(SOURCE)==[(1,2)]
    assert plan(SOURCE.replace(b"03,000",b"03,900"))==[]
    assert plan(SOURCE.replace(b"\r\n3\r\n",b"\r\n8\r\n"))==[]
    assert plan(srt(["We waited","- for the train."]))==[]
    assert plan(srt(["We waited","for {name}."]))==[]
    assert plan(srt(["We waited","for the train","at the station."]))==[(0,3)]
    assert not sentence.plain("Meet Alice",[dict(kind="Name",source="Alice")])
    source=["<i>We waited</i>","for the\r\ntrain."]
    drafts=["Ne pritëm","për trenin."]
    assert sentence.redistribute("Pritëm për trenin.",source,drafts,[])==(
        ["<i>Pritëm</i>","për\r\ntrenin."],True)
    assert sentence.redistribute("Pritëm për 2 trena.",source,drafts,[]) is None
    assert sentence.redistribute("Pritëm.",source,drafts,[]) is None
    assert sentence.redistribute("<b>Pritëm</b> për trenin.",source,drafts,[]) is None
