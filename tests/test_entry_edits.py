import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.store import db


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"batch.db"))
    with TestClient(app) as client:
        mapping=dict(primary=dict(field="text",key="id",language="English"),secondary=[],
                     settings=dict(provider="llama.cpp",url="http://127.0.0.1:8089/v1",mode="Google GTX"))
        options=[dict(language="English",translation="<i>-Mirë</i>\r\n-Po!",eligible=True),
                 dict(language="Italian",translation="<i>-Mirëdita</i>\r\n-Po!",eligible=True)]
        result=dict(translation=options[1]["translation"],candidates=options,selected=1,
                    review=[dict(type="conflicts",text="Please check")],flagged=True)
        inputs=dict(primary=dict(language="English",text="<i>-Hello</i>\r\n-Yes!"),cue="88")
        raw=b"88\r\n00:00:01,100 --> 00:00:03,200\r\n<i>-Hello</i>\r\n-Yes!\r\n\r\n89\r\n00:00:04,200 --> 00:00:05,900\r\n<i>-Hello</i>\r\n-Yes!\r\n"
        with db() as c:
            c.execute("INSERT INTO jobs VALUES(1,'example.srt',?,?,'Finished')",(raw,json.dumps(mapping)))
            for idx in (0,1):
                c.execute("INSERT INTO entries VALUES(1,?,?,?,NULL)",
                          (idx,json.dumps(dict(inputs,cue=str(88+idx))),json.dumps(result)))
        yield client


URL="/api/jobs/1/entries"
ORIGINAL="<i>-Mirëdita</i>\r\n-Po!"
NEW="<i>-Përshëndetje!</i>\n-Po!"


def edit(text=NEW,index=0,expected=ORIGINAL):
    return dict(index=index,text=text,expected=expected)


def test_edit_restore_export_and_decision(client):
    initial=client.get(URL+"?limit=2000").json()
    assert initial[0]["cue"]=="88"
    assert client.get(URL+"?limit=1&offset=1").json()==[initial[1]]
    updated=client.post(URL+"/edit",json=[edit()]).json()["0"]
    assert updated["selected"]==1 and updated["flagged"]
    assert updated["candidates"]==initial[0]["result"]["candidates"]
    assert updated["beforeEdit"]["translation"]==ORIGINAL
    assert client.get(URL).json()[0]["result"]==updated
    data=client.get("/api/jobs/1/export").content.decode("utf8")
    assert "00:00:01,100 --> 00:00:03,200\r\n<i>-Përshëndetje!</i>\r\n-Po!" in data
    assert data.count(ORIGINAL)==1
    assert client.post(URL+"/edit",json=[edit("stale")]).status_code==400
    restore=edit(None,expected=updated["translation"])
    assert client.post(URL+"/edit",json=[restore]).json()["0"]==initial[0]["result"]


@pytest.mark.parametrize("invalid",["","   ","<i>-Hi</i>","Hi\n-Yes","<i>Hello</i>\n-Yes","<i>-Hi</i>\n-"])
def test_multi_save_atomic_and_layout_safe(client,invalid):
    initial=client.get(URL).json()
    failure=client.post(URL+"/edit",json=[edit(),edit(invalid,1)])
    assert failure.status_code==400 and "89" in failure.json()["detail"]
    assert initial==client.get(URL).json()


def test_override_then_edit_preserves_model_pick(client):
    first=client.post(URL+"/0/select/0").json()
    assert first["override"]==0 and first["selected"]==1 and first["flagged"]
    result=client.post(URL+"/edit",json=[edit(expected=first["translation"]),edit(index=1)]).json()
    assert len(result)==2
    assert result["0"]["beforeEdit"]["translation"]==first["translation"]
    restored=client.post(URL+"/0/select/1").json()
    assert restored["selected"]==1 and "override" not in restored and "beforeEdit" not in restored
    assert restored["translation"]==ORIGINAL


def test_diagnosis_and_review_follow_saved_text(client,monkeypatch):
    from backend.providers import Compatible
    with db() as c:
        mapping=json.loads(c.execute("select mapping from jobs").fetchone()[0])
        mapping["settings"]["model"]="Local judge"
        c.execute("update jobs set mapping=?",(json.dumps(mapping),))
    def local(self,model,prompt,schema):
        assert model=="Local judge" and "after" in prompt and "Mirëdita" in prompt
        return json.dumps({"1":dict(verdict="fix",category="Meaning",reason="Check the greeting.",suggestion=NEW),
                           "2":dict(verdict="fix",category="Grammar",reason="Check the form.",suggestion="Broken")})
    monkeypatch.setattr(Compatible,"generate",local)
    def review(action,expected=ORIGINAL):
        return client.post(URL+"/review",json=dict(action=action,entries=[
            dict(index=0,expected=expected),dict(index=1,expected=ORIGINAL)]))
    initial=client.get("/api/jobs/1/export").content
    saved=review("analyze").raise_for_status().json()
    assert saved["0"]["diagnosis"]["suggestion"]==NEW.replace("\n","\r\n")
    assert not saved["1"]["diagnosis"]["suggestion"]
    assert review("reviewed").json()["0"]["reviewed"]
    assert client.get(URL).json()[0]["result"]["reviewed"]
    assert client.get("/api/jobs/1/export").content==initial
    assert "reviewed" not in review("reopen").json()["1"]
    review("reviewed").raise_for_status()
    changed=client.post(URL+"/edit",json=[edit()]).json()["0"]
    assert "diagnosis" not in changed and "reviewed" not in changed and changed["flagged"]
    assert review("reviewed").status_code==400
    chosen=client.post(URL+"/1/select/0").json()
    assert "diagnosis" not in chosen and "reviewed" not in chosen


def test_local_review_retries_invalid_group_and_accepts_empty_ok(monkeypatch):
    from backend.diagnosis import analyze
    from backend.providers import Compatible
    from backend.schema import Settings
    def local(self,model,prompt,schema):
        keys=schema["required"]
        if len(keys)>1:
            return "{}"
        return json.dumps({keys[0]:dict(verdict="ok",category="None",reason="",suggestion="")})
    monkeypatch.setattr(Compatible,"generate",local)
    settings=Settings(provider="llama.cpp",url="http://127.0.0.1:8089/v1",model="Local judge")
    answers=analyze(settings,{"1":{},"2":{}})
    assert answers.keys()=={"1","2"}
    assert all(a["reason"] and a["verdict"]=="ok" for a in answers.values())
